"""A crash and the day's shared stories (EAR-B38), the second half of ``test_run_crash``.

- the day's stories count as built only once ``cluster`` has committed;
- the primary's crash, in the morning run and the tick;
- a rerun resumes the crashed listener (EI-6);
- a concurrent listener's spend, a rolled-back stage included, is theirs alone (EI-9).
"""

from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import Engine, text

from earbrief import run as run_command
from earbrief.worker import PipelineConfig, pipeline
from run_crash_support import (
    before_run,
    count_calls,
    crash_first_call,
    last_line,
    published,
    running_listener,
    stories_built_at,
)
from test_delivery_tick import add_zoned, at, tick
from test_delivery_tick import flag_env as flag_env
from test_delivery_tick import tick_db as tick_db
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_run_concurrency import (
    add_listeners,
    audio_hashes,
    episode_rows,
    run_rows,
    spend,
    spend_by_listener,
    start_morning,
)
from test_run_concurrency import clean_env as clean_env
from test_run_concurrency import committed as committed
from test_script import DAY

pytestmark = pytest.mark.anyio

TICK_DAY = dt.date(2026, 12, 3)


@pytest.mark.parametrize("concurrency", ["1", "2"])
@pytest.mark.parametrize("where", ["ingest", "cluster"])
async def test_the_next_listener_builds_the_stories_when_the_primary_crashes_before_them(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    concurrency: str,
    where: str,
) -> None:
    others = add_listeners(engine, 3)
    monkeypatch.setenv("LISTENER_CONCURRENCY", concurrency)
    morning = start_morning(monkeypatch, config)
    crash_first_call(monkeypatch, where, after=where == "cluster")

    assert await run_command._main(DAY) == 1

    starts = [(i, shared) for what, i, shared in morning.events if what == "start"]
    assert starts[:2] == [(1, True), (others[0], True)]
    assert published(engine) == others
    assert stories_built_at(engine) is not None
    assert last_line(capsys) == "status=failed stage=error"


async def test_a_crash_in_cluster_before_its_commit_does_not_count_as_built(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    others = add_listeners(engine, 2)
    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    morning = start_morning(monkeypatch, config)

    def broken(*_: object, **__: object) -> None:
        raise RuntimeError("cluster")

    monkeypatch.setattr(pipeline, "cluster", broken)

    assert await run_command._main(DAY) == 1

    starts = [(i, shared) for what, i, shared in morning.events if what == "start"]
    assert starts == [(1, True), *[(i, True) for i in others]]
    assert stories_built_at(engine) is None


async def test_a_failed_commit_of_cluster_does_not_count_as_built(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``cluster`` returned but its checkpoint did not commit: the next listener builds."""
    others = add_listeners(engine, 2)
    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    morning = start_morning(monkeypatch, config)
    real_cluster = pipeline.cluster
    clustered: list[int] = []
    failed: list[int] = []

    def cluster(*args: object, **kwargs: object) -> object:
        report = real_cluster(*args, **kwargs)  # type: ignore[arg-type]
        clustered.append(1)
        return report

    async def hook(_args: tuple[object, ...], kwargs: dict[str, object]) -> None:
        commit = kwargs["checkpoint"]

        def checkpoint() -> None:
            if clustered and not failed:
                failed.append(1)
                raise RuntimeError("commit failed")
            commit()  # type: ignore[operator]

        kwargs["checkpoint"] = checkpoint

    monkeypatch.setattr(pipeline, "cluster", cluster)
    before_run(monkeypatch, hook)

    assert await run_command._main(DAY) == 1

    assert failed == [1]
    assert len(clustered) == 2
    starts = [(i, shared) for what, i, shared in morning.events if what == "start"]
    assert starts == [(1, True), (others[0], True), (others[1], False)]
    assert run_rows(engine)[0] == (1, "error")
    assert published(engine) == others
    assert stories_built_at(engine) is not None


async def test_a_concurrent_crash_records_that_listeners_spend_only(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    crash, sibling = add_listeners(engine, 2)
    with engine.begin() as conn:
        spend(conn, crash, DAY, 7, 3)
    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    start_morning(monkeypatch, config)
    budgets: dict[object, tuple[object, object]] = {}

    async def hook(_args: tuple[object, ...], kwargs: dict[str, object]) -> None:
        budgets[kwargs["listener_id"]] = (kwargs["tokens"], kwargs["characters"])

    before_run(monkeypatch, hook)
    real = pipeline.script

    async def script(*args: object, **kwargs: object) -> None:
        await real(*args, **kwargs)  # type: ignore[arg-type]
        if kwargs["listener_id"] == crash:
            raise RuntimeError("after the model was paid")

    monkeypatch.setattr(pipeline, "script", script)

    assert await run_command._main(DAY) == 1

    used = {i: (t.used, c.used) for i, (t, c) in budgets.items()}  # type: ignore[attr-defined]
    assert used[crash][0] > 0
    assert spend_by_listener(engine) == {
        1: used[1],
        crash: (7 + used[crash][0], 3 + used[crash][1]),
        sibling: used[sibling],
    }
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT listener_id, outcome, tokens, tts_characters FROM pipeline_runs")
        ).all()
    assert {row[0]: tuple(row[1:]) for row in rows} == {
        1: ("published", *used[1]),
        crash: ("error", *used[crash]),
        sibling: ("published", *used[sibling]),
    }


@pytest.mark.parametrize("where", ["ingest", "cluster", "publish"])
async def test_a_tick_survives_the_primarys_crash(
    engine: Engine,
    tick_db: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    where: str,
) -> None:
    others = [add_zoned(engine, f"et{n}", "America/New_York") for n in range(2)]
    start_morning(monkeypatch, config, day=dt.date(2026, 12, 2))
    calls = count_calls(monkeypatch, "normalize", "cluster")
    if where == "publish":
        current = running_listener(monkeypatch)
        real = pipeline.publish

        async def publish(*args: object, **kwargs: object) -> None:
            if current == [1]:
                raise RuntimeError("ffmpeg")
            await real(*args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(pipeline, "publish", publish)
    else:
        crash_first_call(monkeypatch, where, after=where == "cluster")

    assert await tick(at("2026-12-03T10:00")) == 1

    assert published(engine, TICK_DAY) == others
    assert (1, "error") in run_rows(engine, TICK_DAY)
    assert last_line(capsys) == "status=failed stage=error"
    # The next listener built what the primary had not; past cluster, nothing is built twice.
    assert calls["cluster"] == {"ingest": 1, "cluster": 2, "publish": 1}[where]
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM shared_stage_runs")).scalar_one() == 1
    # morning_runs is the primary's alone in a tick, as after a PipelineError.
    assert (stories_built_at(engine, TICK_DAY) is not None) == (where == "publish")
    if where == "publish":
        assert calls == {"normalize": 1, "cluster": 1}


@pytest.mark.parametrize("concurrency", ["1", "2"])
async def test_stories_are_not_rebuilt_after_a_crash_past_cluster_and_a_rerun_resumes(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    concurrency: str,
) -> None:
    others = add_listeners(engine, 3)
    monkeypatch.setenv("LISTENER_CONCURRENCY", concurrency)
    morning = start_morning(monkeypatch, config)
    calls = count_calls(monkeypatch, "normalize", "cluster")
    real_publish = pipeline.publish

    async def publish(*args: object, **kwargs: object) -> None:
        if kwargs["listener_id"] == 1:
            raise RuntimeError("ffmpeg failed")
        await real_publish(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(pipeline, "publish", publish)

    assert await run_command._main(DAY) == 1

    assert calls == {"normalize": 1, "cluster": 1}
    assert stories_built_at(engine) is not None
    assert [shared for what, _, shared in morning.events if what == "start"][1:] == [False] * 3
    assert published(engine) == others
    assert episode_rows(engine)[1][0] == "rendered"
    assert last_line(capsys) == "status=failed stage=error"
    episodes, audio = episode_rows(engine), audio_hashes(engine, config)

    monkeypatch.setattr(pipeline, "publish", real_publish)
    start_morning(monkeypatch, config)
    assert await run_command._main(DAY) == 0

    assert published(engine) == [1, *others]
    assert {i: row for i, row in episode_rows(engine).items() if i != 1} == {
        i: episodes[i] for i in others
    }
    assert {i: h for i, h in audio_hashes(engine, config).items() if i != 1} == audio
    with engine.connect() as conn:
        resumed = conn.execute(
            text(
                "SELECT started_from, tokens, tts_characters FROM pipeline_runs"
                " WHERE listener_id = 1 AND outcome = 'published'"
            )
        ).one()
    assert tuple(resumed) == ("rendered", 0, 0)
