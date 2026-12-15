"""EAR-B32b tester probes, part 2: a tick that waited on the build lock (EAR-69b split).

The second half of ``tests/test_delivery_tick_probes.py``, moved unchanged so that no test file
fills a shard alone. Helpers both halves use are in ``tests/delivery_probes_support.py``.
"""

from __future__ import annotations

import datetime as dt
import logging
import threading

import anyio
import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError

from delivery_probes_support import FEED_DAY, morning_runs_dates
from earbrief import delivery, jobs
from earbrief import run as run_command
from earbrief.listeners import PRIMARY
from earbrief.worker import PipelineConfig, PipelineError, PipelineResult
from test_delivery_tick import add_zoned, at, count, tick
from test_delivery_tick import flag_env as flag_env
from test_delivery_tick import tick_db as tick_db
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_run_concurrency import clean_env as clean_env
from test_run_concurrency import committed as committed
from test_run_concurrency import episode_rows, start_morning
from test_script import Items as Items
from test_script import items as items

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("bad", ["", "Etc/GMT+5", "Mars/Base", "america/new_york", "UTC; --"])
async def test_any_bad_zone_on_another_row_still_publishes_the_primary(
    engine: Engine,
    tick_db: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    bad: str,
) -> None:
    odd = add_zoned(engine, "odd", "Europe/London")
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE listeners SET time_zone = :z WHERE id = :l"), {"z": bad, "l": odd}
        )
    start_morning(monkeypatch, config, day=FEED_DAY)

    assert await tick(at("2026-12-03T10:00")) == 0

    rows = episode_rows(engine, dt.date(2026, 12, 3))
    assert rows[PRIMARY][0] == "published"
    assert rows[odd][0] == "published"  # counted as ET


async def test_another_listeners_crash_in_the_concurrent_phase_never_costs_the_primary(
    engine: Engine,
    tick_db: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    crash = add_zoned(engine, "crash", "America/New_York")
    others = [add_zoned(engine, f"et{n}", "America/New_York") for n in range(2)]
    start_morning(monkeypatch, config, day=FEED_DAY)
    inner = run_command.run_pipeline

    async def breaking(*args: object, **kwargs: object) -> PipelineResult:
        if kwargs["listener_id"] == crash:
            raise KeyError("not a PipelineError")
        return await inner(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "run_pipeline", breaking)

    assert await tick(at("2026-12-03T10:00")) == 1

    rows = episode_rows(engine, dt.date(2026, 12, 3))
    assert rows[PRIMARY][0] == "published"
    assert all(rows[o][0] == "published" for o in others)
    assert crash not in rows
    assert morning_runs_dates(engine) == [dt.date(2026, 12, 3)]


# ── 5. A tick that waited on the build lock (fix round 1) ──────────────────
#
# The overlap the review describes: two ticks start at the same instant, both see the same
# listeners due, and one waits on the build lock while the other builds. Here the first tick
# really runs, on its own event loop in a thread, while the second is "waiting": inside the
# second tick's ``acquire_waiting``, after its early due check and after ``begun``. Nothing is
# backdated; the second tick's recheck reads the rows the first one really wrote.


def first_tick_while_waiting(monkeypatch: pytest.MonkeyPatch, now: dt.datetime) -> list[int]:
    """Make the next tick's lock wait run a whole first tick at ``now``; returns its status."""
    real_acquire = jobs.acquire_waiting
    first: list[int] = []

    def acquire(eng: Engine) -> object:
        if not first:
            first.append(-1)  # the first tick's own acquire_waiting goes to the real one
            done: list[int] = []
            thread = threading.Thread(target=lambda: done.append(anyio.run(tick, now)))
            thread.start()
            thread.join()
            first[0] = done[0]
        return real_acquire(eng)

    monkeypatch.setattr(jobs, "acquire_waiting", acquire)
    return first


def morning_row(engine: Engine, day: dt.date) -> tuple[object, ...] | None:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT started_at, finished_at, stories_built_at FROM morning_runs"
                " WHERE episode_date = :d"
            ),
            {"d": day},
        ).first()
    return None if row is None else tuple(row)


def attempts_by(monkeypatch: pytest.MonkeyPatch, fail: dict[int, BaseException]) -> list[int]:
    """Record each run_pipeline call's listener; raise ``fail[listener]`` for those listed."""
    inner = run_command.run_pipeline
    seen: list[int] = []

    async def wrapped(*args: object, **kwargs: object) -> PipelineResult:
        listener = kwargs["listener_id"]
        assert isinstance(listener, int)
        seen.append(listener)
        if listener in fail:
            raise fail[listener]
        return await inner(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "run_pipeline", wrapped)
    return seen


def tick_failure(listener: int) -> PipelineError:
    return PipelineError("tts", PipelineResult(dt.date(2026, 12, 3), listener), RuntimeError("x"))


async def test_a_waiting_tick_builds_nobody_the_first_published_or_failed(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = add_zoned(engine, "also-et", "America/New_York")
    start_morning(monkeypatch, config, day=FEED_DAY)
    seen = attempts_by(monkeypatch, {other: tick_failure(other)})
    now, day = at("2026-12-03T10:00"), dt.date(2026, 12, 3)
    first = first_tick_while_waiting(monkeypatch, now)
    marks: list[tuple[object, ...] | None] = []
    real_due_after = run_command._due_after_wait

    def due_after(*args: object, **kwargs: object) -> object:
        marks.append(morning_row(engine, day))  # what the first tick left
        return real_due_after(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "_due_after_wait", due_after)

    assert await tick(now) == 0  # the second tick: nothing left for it

    assert first == [1]  # the first published the primary and failed the other
    assert sorted(seen) == [PRIMARY, other]  # one attempt each, all by the first tick
    assert episode_rows(engine, day)[PRIMARY][0] == "published"
    assert len(marks) == 2  # the first tick's recheck, then the second's
    assert marks[-1] is not None and marks[-1][1] is not None
    assert morning_row(engine, day) == marks[-1]  # started, finished, built: all unchanged
    assert count(engine, "pipeline_runs") == 2
    assert count(engine, "shared_stage_runs") == 1


async def test_a_waiting_tick_does_not_retry_a_primary_the_first_tick_failed(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    start_morning(monkeypatch, config, day=FEED_DAY)
    seen = attempts_by(monkeypatch, {PRIMARY: tick_failure(PRIMARY)})
    now, day = at("2026-12-03T10:00"), dt.date(2026, 12, 3)
    first = first_tick_while_waiting(monkeypatch, now)
    before: list[tuple[object, ...] | None] = []
    real_release = jobs.release

    def release(lock: object) -> None:
        if not before:
            before.append(morning_row(engine, day))  # the first tick's release
        real_release(lock)  # type: ignore[arg-type]

    monkeypatch.setattr(jobs, "release", release)

    assert await tick(now) == 0

    assert first == [1]
    assert seen == [PRIMARY]  # one paid attempt, not two
    assert before[0] is not None and morning_row(engine, day) == before[0]
    assert count(engine, "pipeline_runs") == 1


async def test_a_waiting_tick_does_not_retry_a_listener_whose_build_crashed(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A non-PipelineError in another listener's build is logged and skipped by the first tick
    # (brief: "logged, that listener is skipped"). That listener was tried all the same.
    crash = add_zoned(engine, "crash", "America/New_York")
    start_morning(monkeypatch, config, day=FEED_DAY)
    seen = attempts_by(monkeypatch, {crash: RuntimeError("a bug, not a PipelineError")})
    now = at("2026-12-03T10:00")
    first = first_tick_while_waiting(monkeypatch, now)

    assert await tick(now) == 0

    assert first == [1]
    assert sorted(seen) == [PRIMARY, crash]  # the crashed listener is not tried a second time


async def test_a_later_real_rerun_still_resumes_the_failed_listener(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = add_zoned(engine, "also-et", "America/New_York")
    start_morning(monkeypatch, config, day=FEED_DAY)
    fail = {other: tick_failure(other)}
    seen = attempts_by(monkeypatch, fail)
    now, day = at("2026-12-03T10:00"), dt.date(2026, 12, 3)
    first_tick_while_waiting(monkeypatch, now)
    assert await tick(now) == 0  # the overlap: the waiting tick builds nobody
    assert sorted(seen) == [PRIMARY, other]
    published = morning_row(engine, day)

    fail.clear()  # whatever broke is fixed; Peter reruns the same tick later (EI-6)
    assert await tick(now) == 0

    assert sorted(seen) == [PRIMARY, other, other]  # the failed one resumed, once
    rows = episode_rows(engine, day)
    assert rows[PRIMARY][0] == "published" and rows[other][0] == "published"
    assert count(engine, "pipeline_runs") == 3
    # The rerun did not include the primary, so his morning stays as his tick left it.
    assert morning_row(engine, day) == published


@pytest.mark.parametrize("broken", ["due_listeners", "shared_is_fresh", "tried"])
async def test_a_database_error_in_the_recheck_still_builds_the_primary(
    engine: Engine,
    tick_db: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    broken: str,
) -> None:
    other = add_zoned(engine, "also-et", "America/New_York")
    start_morning(monkeypatch, config, day=FEED_DAY)
    seen = attempts_by(monkeypatch, {})
    real_acquire = jobs.acquire_waiting
    waited: list[int] = []

    def acquire(eng: Engine) -> object:
        waited.append(1)
        return real_acquire(eng)

    monkeypatch.setattr(jobs, "acquire_waiting", acquire)

    def unreachable() -> OperationalError:
        return OperationalError("SELECT 1", {}, Exception("connection refused"))

    if broken == "tried":
        # The recheck's own query on pipeline_runs (the only one with this text).
        real_text = run_command.text

        def query(sql: str) -> object:
            if "FROM pipeline_runs WHERE finished_at" in sql:
                raise unreachable()
            return real_text(sql)

        monkeypatch.setattr(run_command, "text", query)
    else:
        real = getattr(delivery, broken)

        def flaky(*args: object, **kwargs: object) -> object:
            if waited:
                raise unreachable()
            return real(*args, **kwargs)

        monkeypatch.setattr(delivery, broken, flaky)

    with caplog.at_level(logging.WARNING):
        assert await tick(at("2026-12-03T10:00")) == 0

    rows = episode_rows(engine, dt.date(2026, 12, 3))
    assert rows[PRIMARY][0] == "published" and rows[other][0] == "published"
    assert seen[0] == PRIMARY
    assert "not rechecked after the lock" in caplog.text
    assert morning_runs_dates(engine) == [dt.date(2026, 12, 3)]
