"""EAR-B32b tester probes: the quiet window, the window slack, flag off, and the primary's safety.

Written by the tester, against ``docs/specs/time-zone-delivery.md`` Part B and its "As built"
notes. Each test is meant to fail if the behaviour it names were wrong:

- **Quiet window** -- ticks for other zones (Auckland, London, July London) never write
  ``morning_runs``, and the jobs' quiet window still holds while the primary's own 05:00 ET tick
  is building, and lets a queued job wait.
- **``WINDOW_SLACK``** -- an item fetched during the tick (no ``published_at``) is usable; an item
  published more than 30 minutes after the tick never is; and every window a real tick computes
  (normalize, cluster, script) ends at ``now + WINDOW_SLACK``.
- **Flag off** -- ``worker``, ``worker --tick``, ``check-published``, ``check-published --tick``
  and ``jobs run-next`` compared with today's behaviour on the same rows, not only exit codes.
- **The primary** -- an error choosing another listener, a bad ``time_zone`` value of any kind,
  or another listener's failure in the concurrent phase never costs the primary's episode.
"""

from __future__ import annotations

import datetime as dt
import logging
import threading

import anyio
import httpx
import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError

from earbrief import cluster as cluster_module
from earbrief import delivery, guards, jobs
from earbrief import run as run_command
from earbrief import script as script_module
from earbrief.cluster import cluster
from earbrief.delivery import WINDOW_SLACK, DeliveryConfig
from earbrief.guards import AlertConfig, check_published
from earbrief.listeners import PRIMARY
from earbrief.script import load_candidates
from earbrief.worker import PipelineConfig, PipelineError, PipelineResult
from earbrief.worker import pipeline as pipeline_module
from test_delivery_tick import add_zoned, at, count, tick, tick_calls
from test_delivery_tick import flag_env as flag_env
from test_delivery_tick import tick_db as tick_db
from test_jobs import NOW as JOB_NOW
from test_jobs import job_row, morning_with_stories, run_next, start_listener
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_run_concurrency import clean_env as clean_env
from test_run_concurrency import committed as committed
from test_run_concurrency import episode_rows, start_morning
from test_script import DAY
from test_script import Items as Items
from test_script import items as items

pytestmark = pytest.mark.anyio

UTC = dt.UTC
FEED_DAY = dt.date(2026, 12, 2)


def morning_runs_dates(engine: Engine) -> list[dt.date]:
    with engine.connect() as conn:
        return list(conn.execute(text("SELECT episode_date FROM morning_runs")).scalars())


# ── 1. The quiet window ────────────────────────────────────────────────────


async def test_other_zones_ticks_never_write_morning_runs_and_the_primarys_tick_stays_quiet(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    akl = add_zoned(engine, "akl", "Pacific/Auckland")
    ldn = add_zoned(engine, "ldn", "Europe/London")
    start_morning(monkeypatch, config, day=FEED_DAY)
    day = dt.date(2026, 12, 3)

    # Auckland's 05:00 on the 3rd is 16:00 UTC on the 2nd (11:00 ET on the 2nd); London's is
    # 05:00 UTC (00:00 ET). Both carry the ET date of the primary's coming run.
    assert await tick(at("2026-12-02T16:00")) == 0
    assert await tick(at("2026-12-03T05:00")) == 0
    rows = episode_rows(engine, day)
    assert rows[akl][0] == "published" and rows[ldn][0] == "published"
    assert morning_runs_dates(engine) == []

    with engine.connect() as conn:
        for minute in ("09:45", "10:00", "10:30", "11:59"):
            assert jobs.in_quiet_window(conn, at(f"2026-12-03T{minute}")) is True, minute

    # Inside the primary's own tick, between its start and its end, the window holds.
    seen: list[bool] = []
    inner = run_command.run_pipeline

    async def probing(*args: object, **kwargs: object) -> PipelineResult:
        if kwargs["listener_id"] == PRIMARY:
            with engine.connect() as conn:
                seen.append(jobs.in_quiet_window(conn, at("2026-12-03T10:05")))
        return await inner(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "run_pipeline", probing)
    assert await tick(at("2026-12-03T10:00")) == 0

    assert seen == [True]
    assert morning_runs_dates(engine) == [day]
    with engine.connect() as conn:
        assert jobs.in_quiet_window(conn, at("2026-12-03T10:05")) is False
        assert jobs.latest_built_date(conn) == day


async def test_a_july_london_tick_leaves_the_primarys_0500_edt_window_closed_to_jobs(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    ldn = add_zoned(engine, "ldn", "Europe/London")
    start_morning(monkeypatch, config, day=dt.date(2026, 7, 2))

    assert await tick(at("2026-07-03T04:00")) == 0  # 05:00 BST, 00:00 EDT

    assert episode_rows(engine, dt.date(2026, 7, 3))[ldn][0] == "published"
    assert morning_runs_dates(engine) == []
    with engine.connect() as conn:
        assert jobs.in_quiet_window(conn, at("2026-07-03T09:00")) is True  # 05:00 EDT


async def test_a_queued_job_waits_during_the_primarys_hour_after_another_zones_tick(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)  # a finished morning on DAY
    add_zoned(engine, "ldn", "Europe/London")
    listener, _ = start_listener(engine)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE listeners SET time_zone = 'Europe/London' WHERE id = :l"),
            {"l": listener},
        )
    next_day = DAY + dt.timedelta(days=1)
    london_0500 = dt.datetime.combine(next_day, dt.time(5), UTC)  # 00:00 ET on next_day

    assert await tick(london_0500) == 0
    assert next_day not in morning_runs_dates(engine)

    # 05:05 ET on next_day: the primary's tick may be building; the job keeps out.
    primary_hour = dt.datetime.combine(next_day, dt.time(10, 5), UTC)
    assert (
        await run_next(engine, config, now=primary_hour, delivery_config=DeliveryConfig(True)) == 0
    )
    assert job_row(engine, listener)[0] == "queued"


# ── 2. WINDOW_SLACK ────────────────────────────────────────────────────────


async def test_the_slack_admits_an_item_fetched_in_the_tick_but_not_one_published_later(
    conn, items: Items
) -> None:
    now = at("2026-12-03T13:00")
    day = dt.date(2026, 12, 3)

    def fetched_only(at_: dt.datetime) -> int:
        item = items.add(published_at=None)
        conn.execute(
            text(
                "UPDATE raw_items SET fetched_at = :f "
                "WHERE id = (SELECT raw_item_id FROM items WHERE id = :i)"
            ),
            {"f": at_, "i": item},
        )
        return item

    fetched_in_tick = fetched_only(now + dt.timedelta(minutes=5))
    published_in_slack = items.add(published_at=now + dt.timedelta(minutes=29))
    published_late = items.add(published_at=now + dt.timedelta(minutes=31))
    fetched_late = fetched_only(now + dt.timedelta(minutes=31))
    published_hour_late = items.add(published_at=now + dt.timedelta(hours=1))

    cluster(conn, episode_date=day, window_end=now + WINDOW_SLACK)
    ids = {p.item_id for p in load_candidates(conn, day, window_end=now + WINDOW_SLACK)}

    assert dt.timedelta(minutes=30) == WINDOW_SLACK
    assert fetched_in_tick in ids and published_in_slack in ids
    assert not ids & {published_late, fetched_late, published_hour_late}


async def test_every_window_a_real_tick_computes_ends_at_now_plus_the_slack(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_zoned(engine, "also-et", "America/New_York")
    start_morning(monkeypatch, config, day=FEED_DAY)
    ends: list[tuple[str, dt.datetime]] = []
    real = script_module.window

    def spy(where: str):
        def window(day: dt.date, end: dt.datetime | None = None):
            start, stop = real(day, end)
            ends.append((where, stop))
            return start, stop

        return window

    monkeypatch.setattr(pipeline_module, "window", spy("normalize"))
    monkeypatch.setattr(cluster_module, "window", spy("cluster"))
    monkeypatch.setattr(script_module, "window", spy("script"))
    now = at("2026-12-03T10:00")

    assert await run_command._tick_main(now, DeliveryConfig(True), window_slack=WINDOW_SLACK) == 0

    assert {where for where, _ in ends} == {"normalize", "cluster", "script"}
    assert {stop for _, stop in ends} == {now + WINDOW_SLACK}


# ── 3. Flag off: today's behaviour ─────────────────────────────────────────


def test_flag_off_worker_builds_every_zone_for_the_utc_date_with_todays_window(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    today = dt.datetime.now(UTC).date()
    others = [
        add_zoned(engine, name, zone)
        for name, zone in (
            ("akl", "Pacific/Auckland"),
            ("la", "America/Los_Angeles"),
            ("kir", "Pacific/Kiritimati"),
        )
    ]
    start_morning(monkeypatch, config, day=today)
    calls = tick_calls(monkeypatch)
    monkeypatch.setattr(delivery, "due_listeners", lambda *_: pytest.fail("a tick ran"))

    assert run_command.main([]) == 0

    # Today's run: every started listener, in id order, the UTC date, the day's own window.
    assert [c["listener_id"] for c in calls] == [PRIMARY, *others]
    assert {c["episode_date"] for c in calls} == {today}
    assert {c.get("window_end") for c in calls} == {None}
    assert {s for s, _ in episode_rows(engine, today).values()} == {"published"}
    assert set(episode_rows(engine, today)) == {PRIMARY, *others}
    assert morning_runs_dates(engine) == [today]
    assert count(engine, "shared_stage_runs") == 0


def test_flag_off_worker_tick_touches_neither_the_database_nor_a_provider(
    engine: Engine, tick_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object, **__: object) -> None:
        pytest.fail("worker --tick with the flag off reached the database or a provider")

    monkeypatch.setattr(run_command, "create_engine", refuse)
    monkeypatch.setattr(run_command, "preflight", refuse)
    monkeypatch.setattr(run_command, "_main", refuse)

    assert run_command.main(["--tick"]) == 0
    assert count(engine, "episodes") == 0 and count(engine, "pipeline_runs") == 0


def _ntfy(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    pushes: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        pushes.append(request)
        return httpx.Response(200)

    monkeypatch.setattr(
        guards, "new_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handle))
    )
    monkeypatch.setenv("NTFY_TOPIC", "probe-topic")
    return pushes


async def test_flag_off_check_published_sends_todays_message_regardless_of_zones(
    engine: Engine, tick_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_zoned(engine, "la", "America/Los_Angeles")  # before 06:00 local for much of the day
    add_zoned(engine, "akl", "Pacific/Auckland")
    today = dt.datetime.now(UTC).date()
    pushes = _ntfy(monkeypatch)
    expected: list[httpx.Request] = []

    def keep(request: httpx.Request) -> httpx.Response:
        expected.append(request)
        return httpx.Response(200)

    with engine.connect() as conn:
        async with httpx.AsyncClient(transport=httpx.MockTransport(keep)) as client:
            assert await check_published(
                conn, client, episode_date=today, alerts=AlertConfig(topic="probe-topic")
            )
    monkeypatch.setattr(delivery, "missed_listeners", lambda *_: pytest.fail("a tick check"))

    assert await guards._check_command(today, AlertConfig.from_env()) == 0  # type: ignore[arg-type]

    (push,) = pushes
    assert push.content == expected[0].content
    assert push.headers["Title"] == expected[0].headers["Title"]
    assert "la: no episode" in push.content.decode() and "akl: no episode" in push.content.decode()


def test_flag_off_check_published_command_picks_todays_dated_check(
    tick_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    pushes = _ntfy(monkeypatch)
    seen: list[dt.date] = []
    real = guards.check_published

    async def recording(conn, client, *, episode_date, alerts):
        seen.append(episode_date)
        return await real(conn, client, episode_date=episode_date, alerts=alerts)

    monkeypatch.setattr(guards, "check_published", recording)
    monkeypatch.setattr(guards, "check_tick", lambda *_, **__: pytest.fail("a tick check"))

    assert guards.main(["check-published"]) == 0

    assert seen == [dt.datetime.now(UTC).date()]
    (push,) = pushes  # the primary has nothing published today
    assert push.content.decode().startswith(f"No episode published for {seen[0]}")


def test_flag_off_check_published_tick_sends_nothing_and_reads_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pushes = _ntfy(monkeypatch)
    monkeypatch.setattr(guards, "create_engine", lambda *_, **__: pytest.fail("read the db"))

    assert guards.main(["check-published", "--tick"]) == 0
    assert pushes == []


async def test_flag_off_job_keeps_the_latest_built_date_and_the_days_window_for_any_zone(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE listeners SET time_zone = 'Pacific/Auckland' WHERE id = :l"),
            {"l": listener},
        )
    seen: list[object] = []
    inner = run_command._run_listener

    async def recording(*args: object, **kwargs: object):
        seen.append(kwargs.get("window_end"))
        return await inner(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "_run_listener", recording)

    # The command's own setting, read from an environment without the flag.
    assert (
        await run_next(engine, config, now=JOB_NOW, delivery_config=DeliveryConfig.from_env()) == 0
    )

    # Flag on, the same listener and instant would get DAY + 2 (Auckland's local date).
    assert job_row(engine, listener)[0] == "published"
    assert job_row(engine, listener)[2] == DAY
    assert seen == [None]
    assert count(engine, "shared_stage_runs") == 0


def test_flag_off_jobs_command_passes_a_disabled_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    got: list[DeliveryConfig] = []

    async def recording(*_: object, **kwargs: object) -> int:
        got.append(kwargs["delivery_config"])  # type: ignore[arg-type]
        return 0

    monkeypatch.setattr(jobs, "run_next", recording)
    monkeypatch.setattr(PipelineConfig, "from_env", classmethod(lambda cls: None))

    assert jobs.main(["run-next"]) == 0
    assert got == [DeliveryConfig(enabled=False)]


# ── 4. The primary survives the others ─────────────────────────────────────


async def test_an_error_choosing_another_listener_never_costs_the_primarys_episode(
    engine: Engine,
    tick_db: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    broken = add_zoned(engine, "broken", "America/New_York")
    fine = add_zoned(engine, "fine", "America/New_York")
    start_morning(monkeypatch, config, day=FEED_DAY)
    real = delivery._status

    def status(conn, listener_id, day):
        if listener_id == broken:
            raise ValueError("a row this code cannot read")
        return real(conn, listener_id, day)

    monkeypatch.setattr(delivery, "_status", status)

    with caplog.at_level(logging.ERROR):
        await tick(at("2026-12-03T10:00"))

    rows = episode_rows(engine, dt.date(2026, 12, 3))
    assert rows[PRIMARY][0] == "published" and rows[fine][0] == "published"
    assert broken not in rows
    assert f"listener {broken} skipped" in caplog.text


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


async def test_a_bad_zone_on_the_primarys_own_row_still_builds_him_at_0500_et(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    with engine.begin() as conn:
        conn.execute(text("UPDATE listeners SET time_zone = 'Nowhere/Land' WHERE id = :l"),
                     {"l": PRIMARY})  # fmt: skip
    start_morning(monkeypatch, config, day=FEED_DAY)
    try:
        assert await tick(at("2026-12-03T10:00")) == 0
        assert episode_rows(engine, dt.date(2026, 12, 3))[PRIMARY][0] == "published"
    finally:
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE listeners SET time_zone = 'America/New_York' WHERE id = :l"),
                {"l": PRIMARY},
            )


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
