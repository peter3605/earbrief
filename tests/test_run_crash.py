"""One listener's crash is contained to them (EAR-B38, decision 0027).

Covers "When a listener's run crashes" in ``docs/specs/run-concurrency.md``:

- the other listeners still publish, and the crashed one gets an ``error`` run row;
- the row and ``daily_spend`` hold what the run really used, a rolled-back stage included;
- only the exception's type is logged (EI-8);
- a lost connection costs one listener, an unreachable database ends the run;
- a failure while recording a crash stops nobody.

The day's shared stories and reruns are in ``test_run_crash_more``. Real pipeline runs on
committed rows, as in ``test_run_concurrency``.
"""

from __future__ import annotations

import datetime as dt
import logging

import anyio
import psycopg
import pytest
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import OperationalError

from earbrief import run as run_command
from earbrief.tts import FakeTTSClient, Speech, SpeechRequest
from earbrief.worker import PipelineConfig, pipeline
from run_crash_support import (
    MARKER,
    before_run,
    last_line,
    published,
)
from test_delivery_tick import flag_env as flag_env
from test_delivery_tick import tick_db as tick_db
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_run_concurrency import (
    add_listeners,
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


def terminate(engine: Engine, conn: object) -> None:
    pid = conn.execute(text("SELECT pg_backend_pid()")).scalar_one()  # type: ignore[attr-defined]
    with engine.begin() as other:
        other.execute(text("SELECT pg_terminate_backend(:p, 5000)"), {"p": pid})


@pytest.mark.parametrize("concurrency", ["1", "2"])
async def test_one_listeners_crash_costs_only_them_and_logs_only_its_type(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    concurrency: str,
) -> None:
    crash, sibling, last = add_listeners(engine, 3)
    monkeypatch.setenv("LISTENER_CONCURRENCY", concurrency)
    morning = start_morning(monkeypatch, config)
    sibling_started, crashed = anyio.Event(), anyio.Event()
    overlapped: list[bool] = []

    async def hook(_args: tuple[object, ...], kwargs: dict[str, object]) -> None:
        listener = kwargs["listener_id"]
        if listener == crash:
            if concurrency == "2":
                with anyio.fail_after(30):
                    await sibling_started.wait()
            overlapped.append(sibling_started.is_set())
            crashed.set()
            raise RuntimeError(MARKER)
        if listener == sibling and concurrency == "2":
            sibling_started.set()
            with anyio.fail_after(30):
                await crashed.wait()  # still building when the other crashes
            await anyio.sleep(0)

    before_run(monkeypatch, hook)

    with caplog.at_level(logging.DEBUG):
        assert await run_command._main(DAY) == 1

    assert overlapped == [concurrency == "2"]
    assert published(engine) == [1, sibling, last]
    assert sorted(run_rows(engine)) == [
        (1, "published"),
        (crash, "error"),
        (sibling, "published"),
        (last, "published"),
    ]
    seen = capsys.readouterr()
    assert seen.err.strip().splitlines()[-1] == "status=failed stage=error listener=guest1"
    assert f"listener {crash} failed: RuntimeError" in caplog.text
    assert MARKER not in caplog.text + seen.out + seen.err
    assert morning.in_flight == 0


class RaisingTTS(FakeTTSClient):
    """Synthesizes twice, then raises. ``charged`` counts the calls that returned."""

    def __init__(self) -> None:
        super().__init__()
        self.calls = 0
        self.charged = 0

    async def synthesize(self, request: SpeechRequest) -> Speech:
        self.calls += 1
        if self.calls > 2:
            raise RuntimeError("voice")
        speech = await super().synthesize(request)
        self.charged += speech.characters or len(request.text)
        return speech


@pytest.mark.parametrize("stage", ["script", "tts"])
async def test_a_crash_counts_everything_the_run_used_once_on_top_of_earlier_spend(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    stage: str,
) -> None:
    with engine.begin() as conn:
        spend(conn, 1, DAY, 7, 3)  # an earlier run that day
    start_morning(monkeypatch, config)
    voice = RaisingTTS()
    budgets: list[tuple[object, object]] = []

    async def hook(_args: tuple[object, ...], kwargs: dict[str, object]) -> None:
        budgets.append((kwargs["tokens"], kwargs["characters"]))
        if stage == "tts":
            kwargs["tts_client"] = voice

    before_run(monkeypatch, hook)
    if stage == "script":
        real = pipeline.script

        async def then_crash(*args: object, **kwargs: object) -> None:
            await real(*args, **kwargs)  # type: ignore[arg-type]
            raise RuntimeError("after the model was paid")

        monkeypatch.setattr(pipeline, "script", then_crash)

    assert await run_command._main(DAY) == 1

    tokens, chars = budgets[0]
    used = (tokens.used, chars.used)  # type: ignore[attr-defined]
    assert used[0] > 0
    assert used[1] == voice.charged
    if stage == "tts":
        assert used[1] > 0
    assert spend_by_listener(engine)[1] == (7 + used[0], 3 + used[1])
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT outcome, tokens, tts_characters, cost_cents, started_from, stage_ms,"
                " started_at < finished_at FROM pipeline_runs WHERE listener_id = 1"
            )
        ).one()
    assert (row[0], row[1], row[2], row[4]) == ("error", *used, None)
    assert float(row[3]) == pytest.approx(config.spend.cents(*used), abs=1e-4)
    assert {"ingest", "normalize", "cluster", stage} <= set(row[5])
    assert row[6]


@pytest.mark.parametrize("concurrency", ["1", "2"])
@pytest.mark.parametrize("kind", ["raised", "terminated"])
async def test_an_operational_error_with_the_database_answering_costs_one_listener(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    concurrency: str,
    kind: str,
) -> None:
    crash, sibling = add_listeners(engine, 2)
    monkeypatch.setenv("LISTENER_CONCURRENCY", concurrency)
    start_morning(monkeypatch, config)

    async def hook(args: tuple[object, ...], kwargs: dict[str, object]) -> None:
        if kwargs["listener_id"] != crash:
            return
        if kind == "raised":
            raise OperationalError("SELECT 1", {}, Exception("deadlock detected"))
        terminate(engine, args[0])  # the pipeline's next statement finds the connection gone

    before_run(monkeypatch, hook)

    assert await run_command._main(DAY) == 1

    assert published(engine) == [1, sibling]
    assert (crash, "error") in run_rows(engine)
    assert last_line(capsys) == "status=failed stage=error listener=guest1"


@pytest.mark.parametrize("concurrency", ["1", "2"])
async def test_an_unreachable_database_ends_the_run(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    concurrency: str,
) -> None:
    crash, sibling = add_listeners(engine, 2)
    monkeypatch.setenv("LISTENER_CONCURRENCY", concurrency)
    morning = start_morning(monkeypatch, config)
    sibling_started, down = anyio.Event(), anyio.Event()
    refusing: list[Engine] = []

    def refuse(*_: object) -> None:
        raise psycopg.OperationalError("connection refused")

    async def hook(args: tuple[object, ...], kwargs: dict[str, object]) -> None:
        listener = kwargs["listener_id"]
        if listener == crash:
            if concurrency == "2":
                with anyio.fail_after(30):
                    await sibling_started.wait()
            run_engine = args[0].engine  # type: ignore[attr-defined]
            terminate(engine, args[0])
            event.listen(run_engine, "do_connect", refuse)
            refusing.append(run_engine)
            down.set()
        elif listener == sibling and concurrency == "2":
            sibling_started.set()
            with anyio.fail_after(30):
                await down.wait()

    before_run(monkeypatch, hook)

    assert await run_command._main(DAY) == 1

    assert len(refusing) == 1
    assert last_line(capsys) == "status=failed stage=database"
    assert (crash, "error") not in run_rows(engine)
    if concurrency == "2":  # the run already going finished first
        assert published(engine) == [1, sibling]
    else:
        assert published(engine) == [1]
        assert sibling not in morning.starts()


@pytest.mark.parametrize("broken", ["spend", "row", "record"])
async def test_a_failure_recording_a_crash_stops_nobody(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    broken: str,
) -> None:
    crash, sibling = add_listeners(engine, 2)
    start_morning(monkeypatch, config)

    async def hook(_args: tuple[object, ...], kwargs: dict[str, object]) -> None:
        if kwargs["listener_id"] == crash:
            raise RuntimeError("boom")

    before_run(monkeypatch, hook)

    def fail(*_: object, **__: object) -> None:
        raise ValueError(MARKER)

    if broken == "spend":
        monkeypatch.setattr(run_command, "set_spend", fail)
    else:
        name = "write" if broken == "row" else "record"
        real = getattr(run_command.runs, name)

        def only_for_the_crash(*args: object, **kwargs: object) -> object:
            run = args[1] if broken == "row" else None
            if kwargs.get("failed_stage") == "error" or (run and run.outcome == "error"):  # type: ignore[attr-defined]
                fail()
            return real(*args, **kwargs)

        monkeypatch.setattr(run_command.runs, name, only_for_the_crash)

    with caplog.at_level(logging.DEBUG):
        assert await run_command._main(DAY) == 1

    assert published(engine) == [1, sibling]
    assert last_line(capsys) == "status=failed stage=error listener=guest1"
    assert "ValueError" in caplog.text and MARKER not in caplog.text
    assert f"listener {crash} failed: RuntimeError" in caplog.text


async def test_a_failure_reading_earlier_spend_is_a_contained_crash(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    crash, sibling = add_listeners(engine, 2)
    with engine.begin() as conn:
        spend(conn, crash, DAY, 7, 3)
    start_morning(monkeypatch, config)
    real = run_command.spend_so_far

    def read(conn: object, *, listener_id: int, episode_date: dt.date) -> tuple[int, int]:
        if listener_id == crash:
            raise RuntimeError("unreadable")
        return real(conn, listener_id=listener_id, episode_date=episode_date)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "spend_so_far", read)

    assert await run_command._main(DAY) == 1

    assert published(engine) == [1, sibling]
    assert (crash, "error") in run_rows(engine)
    assert spend_by_listener(engine)[crash] == (7, 3)  # nothing used, nothing lowered
