"""EAR-B32b: the hourly tick, local episode dates and the per-listener check.

Covers ``docs/specs/time-zone-delivery.md`` Part B:

- **Settings** -- ``DELIVERY_BY_TIME_ZONE`` and ``SHARED_REFRESH_MINUTES`` (unset means off).
- **Who is due** -- with an injected ``now``, in December and July: Los Angeles, London,
  Auckland, and Kiritimati and Honolulu in one tick each with their own date.
- **The tick end to end** -- a rerun changes nothing and a failed episode resumes (EI-6); the
  shared stages run for the primary, are reused within ``SHARED_REFRESH_MINUTES`` and run again
  after it; the story window ends at the tick; ``morning_runs`` stays the primary's alone, so the
  jobs' quiet window still protects the primary's 05:00 ET tick; another listener's failure or bad
  zone never costs the primary's episode.
- **The commands** -- flag off: ``worker`` is today's run, ``--tick`` and ``check-published
  --tick`` do nothing; flag on: the plain commands are ticks and ``--date`` is still a dated run.
- **The tick check**, **first-episode jobs' date**, migration 0029 and the box compose services.

The end-to-end tests commit real rows on the runs' own connections, and wipe them before and
after (as ``test_run_concurrency`` does).
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import logging
import zoneinfo
from pathlib import Path

import httpx
import pytest
import yaml
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, Engine, text

from earbrief import delivery, guards, jobs
from earbrief import run as run_command
from earbrief.cluster import cluster
from earbrief.delivery import DeliveryConfig
from earbrief.guards import AlertConfig, check_tick
from earbrief.listeners import PRIMARY, create
from earbrief.script import load_candidates, window
from earbrief.worker import PipelineConfig, PipelineError, PipelineResult
from jobs_support import NOW as JOB_NOW
from jobs_support import morning_with_stories, run_next, set_marker, start_listener
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_run_concurrency import clean_env as clean_env
from test_run_concurrency import committed as committed
from test_run_concurrency import episode_rows, start_morning
from test_script import DAY
from test_script import Items as Items
from test_script import items as items

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent
ON = DeliveryConfig(enabled=True)
UTC = dt.UTC
#: The feed's stories are noon on this day; every tick below falls within 48 hours after it.
FEED_DAY = dt.date(2026, 12, 2)
STARTED = dt.datetime(2026, 1, 1, tzinfo=UTC)


def at(text_: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text_).replace(tzinfo=UTC)


def zoned(conn: Connection, name: str, zone: str, *, started: dt.datetime | None = STARTED) -> int:
    listener = create(conn, name).id
    conn.execute(
        text("UPDATE listeners SET started_at = :s, time_zone = :z WHERE id = :l"),
        {"s": started, "z": zone, "l": listener},
    )
    return listener


def due(conn: Connection, now: dt.datetime) -> dict[str, dt.date]:
    return {d.listener.name: d.episode_date for d in delivery.due_listeners(conn, now)}


@pytest.fixture(autouse=True)
def flag_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DELIVERY_BY_TIME_ZONE", "SHARED_REFRESH_MINUTES", "NTFY_TOPIC"):
        monkeypatch.delenv(name, raising=False)


# ── The settings ───────────────────────────────────────────────────────────


def test_unset_means_off(monkeypatch: pytest.MonkeyPatch) -> None:
    assert DeliveryConfig.from_env() == DeliveryConfig(enabled=False)
    for raw in ("", "0", "no", "yes please"):
        monkeypatch.setenv("DELIVERY_BY_TIME_ZONE", raw)
        assert DeliveryConfig.from_env().enabled is False


@pytest.mark.parametrize("raw", ["1", "true", "TRUE", " 1 "])
def test_one_or_true_turns_it_on_with_a_three_hour_refresh(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv("DELIVERY_BY_TIME_ZONE", raw)
    assert DeliveryConfig.from_env() == DeliveryConfig(True, dt.timedelta(minutes=180))


@pytest.mark.parametrize(
    ("raw", "minutes"),
    [("45", 45), ("5", 30), ("0", 30), ("-9", 30), ("100000", 1440), ("x", 180), ("", 180)],
)
def test_the_refresh_is_clamped_to_30_to_1440(
    monkeypatch: pytest.MonkeyPatch, raw: str, minutes: int
) -> None:
    monkeypatch.setenv("DELIVERY_BY_TIME_ZONE", "1")
    monkeypatch.setenv("SHARED_REFRESH_MINUTES", raw)
    assert DeliveryConfig.from_env().shared_refresh == dt.timedelta(minutes=minutes)


def test_the_refresh_is_not_read_while_off(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("SHARED_REFRESH_MINUTES", "junk")
    with caplog.at_level(logging.WARNING):
        assert DeliveryConfig.from_env().enabled is False
    assert caplog.records == []


# ── Who is due, with an injected now ───────────────────────────────────────


def test_los_angeles_is_due_at_1300_utc_in_december_and_not_at_0500(conn: Connection) -> None:
    zoned(conn, "la", "America/Los_Angeles")
    assert due(conn, at("2026-12-03T13:00")) == {"la": dt.date(2026, 12, 3)}
    assert due(conn, at("2026-12-03T13:59")) == {"la": dt.date(2026, 12, 3)}
    assert "la" not in due(conn, at("2026-12-03T05:00"))
    assert "la" not in due(conn, at("2026-12-03T14:00"))
    assert "la" not in due(conn, at("2026-12-03T12:59"))
    # In July the same wall clock is an hour earlier in UTC (PDT).
    assert due(conn, at("2026-07-03T12:00")) == {"la": dt.date(2026, 7, 3)}
    assert "la" not in due(conn, at("2026-07-03T13:00"))


def test_london_is_due_at_0500_utc_in_december_and_0400_in_july(conn: Connection) -> None:
    zoned(conn, "ldn", "Europe/London")
    assert due(conn, at("2026-12-03T05:00")) == {"ldn": dt.date(2026, 12, 3)}
    assert "ldn" not in due(conn, at("2026-12-03T04:00"))
    assert due(conn, at("2026-07-03T04:00")) == {"ldn": dt.date(2026, 7, 3)}
    assert "ldn" not in due(conn, at("2026-07-03T05:00"))


def test_auckland_is_a_day_ahead_of_the_utc_date(conn: Connection) -> None:
    zoned(conn, "akl", "Pacific/Auckland")
    now = at("2026-12-02T16:00")  # 05:00 on the 3rd in NZDT
    assert due(conn, now) == {"akl": dt.date(2026, 12, 3)}
    assert now.date() == dt.date(2026, 12, 2)


def test_kiritimati_and_honolulu_in_one_tick_each_get_their_own_date(conn: Connection) -> None:
    zoned(conn, "kir", "Pacific/Kiritimati")
    zoned(conn, "hon", "Pacific/Honolulu")
    found = due(conn, at("2026-12-03T15:00"))
    assert found == {"kir": dt.date(2026, 12, 4), "hon": dt.date(2026, 12, 3)}


def test_the_primary_is_due_at_0500_et_with_the_et_date_in_both_seasons(conn: Connection) -> None:
    assert due(conn, at("2026-12-03T10:00")) == {"primary": dt.date(2026, 12, 3)}
    assert due(conn, at("2026-07-03T09:00")) == {"primary": dt.date(2026, 7, 3)}
    assert due(conn, at("2026-12-03T09:00")) == {}


def test_a_published_or_unstarted_listener_is_not_due(conn: Connection) -> None:
    done = zoned(conn, "done", "Europe/London")
    zoned(conn, "late", "Europe/London", started=None)
    conn.execute(
        text("INSERT INTO episodes (listener_id, episode_date, status) VALUES (:l, :d, :s)"),
        {"l": done, "d": dt.date(2026, 12, 3), "s": "published"},
    )
    assert due(conn, at("2026-12-03T05:00")) == {}
    # A failed or scripted episode is due again (it resumes).
    conn.execute(
        text("UPDATE episodes SET status = 'scripted' WHERE listener_id = :l"), {"l": done}
    )
    assert due(conn, at("2026-12-03T05:00")) == {"done": dt.date(2026, 12, 3)}


def test_an_invalid_zone_counts_as_et_and_is_logged_once_by_id(
    conn: Connection, caplog: pytest.LogCaptureFixture
) -> None:
    bad = zoned(conn, "odd", "America/New_York")
    other = zoned(conn, "odd2", "America/New_York")
    conn.execute(
        text("UPDATE listeners SET time_zone = 'Mars/Base' WHERE id IN (:a, :b)"),
        {"a": bad, "b": other},
    )
    with caplog.at_level(logging.WARNING, logger="earbrief.delivery"):
        found = due(conn, at("2026-12-03T10:00"))
    assert found == {"primary": dt.date(2026, 12, 3), "odd": dt.date(2026, 12, 3),
                     "odd2": dt.date(2026, 12, 3)}  # fmt: skip
    assert len(caplog.records) == 1
    assert f"{bad}" in caplog.text and "Mars" not in caplog.text and "odd" not in caplog.text


# ── The story window ───────────────────────────────────────────────────────


def test_the_window_keeps_its_48_hours_and_ends_where_told() -> None:
    end = at("2026-12-03T13:00")
    assert window(DAY, end) == (end - dt.timedelta(days=2), end)
    assert window(DAY) == (at("2026-11-07T00:00"), at("2026-11-09T00:00"))


async def test_a_story_published_after_now_is_never_a_candidate(
    conn: Connection, items: Items
) -> None:
    now = at("2026-12-03T13:00")
    inside = items.add(published_at=now - dt.timedelta(hours=47))
    just_before = items.add(published_at=now - dt.timedelta(minutes=1))
    after = items.add(published_at=now + dt.timedelta(minutes=1))
    older = items.add(published_at=now - dt.timedelta(hours=49))

    cluster(conn, episode_date=dt.date(2026, 12, 3), window_end=now)
    picks = load_candidates(conn, dt.date(2026, 12, 3), window_end=now)

    ids = {p.item_id for p in picks}
    assert {inside, just_before} <= ids
    assert after not in ids and older not in ids
    # Without the cutoff, the day's own window (to midnight UTC) would have admitted it.
    cluster(conn, episode_date=dt.date(2026, 12, 3))
    assert after in {p.item_id for p in load_candidates(conn, dt.date(2026, 12, 3))}


# ── Ticks end to end ───────────────────────────────────────────────────────


@pytest.fixture
def tick_db(engine: Engine, committed: None) -> None:
    def wipe() -> None:
        with engine.begin() as c:
            c.execute(text("TRUNCATE shared_stage_runs"))

    wipe()
    yield
    wipe()


def tick_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """Wrap ``run_pipeline`` (after ``start_morning``) to record each call's arguments."""
    calls: list[dict[str, object]] = []
    inner = run_command.run_pipeline

    async def recording(*args: object, **kwargs: object) -> PipelineResult:
        calls.append(kwargs)
        return await inner(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "run_pipeline", recording)
    return calls


def add_zoned(engine: Engine, name: str, zone: str) -> int:
    with engine.begin() as conn:
        return zoned(conn, name, zone)


def count(engine: Engine, table: str) -> int:
    with engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


async def tick(now: dt.datetime, refresh_minutes: int = 180) -> int:
    settings = DeliveryConfig(True, dt.timedelta(minutes=refresh_minutes))
    return await run_command._tick_main(now, settings)


async def test_the_primary_tick_builds_his_episode_and_marks_the_morning(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    start_morning(monkeypatch, config, day=FEED_DAY)
    calls = tick_calls(monkeypatch)
    now = at("2026-12-03T10:00")

    assert await tick(now) == 0

    day = dt.date(2026, 12, 3)
    assert episode_rows(engine, day)[PRIMARY][0] == "published"
    (call,) = calls
    assert call["episode_date"] == day and call["shared"] is True
    assert call["window_end"] == now
    with engine.connect() as conn:
        marker = conn.execute(
            text("SELECT stories_built_at, finished_at FROM morning_runs WHERE episode_date = :d"),
            {"d": day},
        ).one()
        assert marker[0] is not None and marker[1] is not None
        assert jobs.latest_built_date(conn) == day
        assert conn.execute(text("SELECT finished_at FROM shared_stage_runs")).scalar() == now


async def test_a_rerun_changes_nothing_and_a_failed_episode_resumes(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = at("2026-12-03T10:00")
    day = dt.date(2026, 12, 3)
    real = run_command.run_pipeline
    start_morning(monkeypatch, config, day=FEED_DAY, fail_primary_before_cluster=True)

    assert await tick(now) == 1  # the primary's ingest failed
    assert episode_rows(engine, day).get(PRIMARY, ("none",))[0] != "published"

    monkeypatch.setattr(run_command, "run_pipeline", real)
    start_morning(monkeypatch, config, day=FEED_DAY)
    calls = tick_calls(monkeypatch)
    assert await tick(now) == 0  # the same tick, rerun: resumes
    assert len(calls) == 1 and episode_rows(engine, day)[PRIMARY][0] == "published"
    audio = episode_rows(engine, day)[PRIMARY][1]
    runs_before = count(engine, "pipeline_runs")

    assert await tick(now) == 0  # published: nobody is due
    assert len(calls) == 1
    assert count(engine, "pipeline_runs") == runs_before
    assert episode_rows(engine, day) == {PRIMARY: ("published", audio)}
    assert count(engine, "episodes") == 1


async def test_shared_stages_run_for_the_primary_are_reused_and_run_again_after_the_refresh(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    la = add_zoned(engine, "la", "America/Los_Angeles")
    hon = add_zoned(engine, "hon", "Pacific/Honolulu")
    start_morning(monkeypatch, config, day=FEED_DAY)
    calls = tick_calls(monkeypatch)

    assert await tick(at("2026-12-03T10:00"), refresh_minutes=240) == 0
    assert [(c["listener_id"], c["shared"]) for c in calls] == [(PRIMARY, True)]
    calls.clear()

    # Three hours on, within the four-hour refresh: the LA listener reuses the stories.
    assert await tick(at("2026-12-03T13:00"), refresh_minutes=240) == 0
    assert [(c["listener_id"], c["shared"], c["episode_date"]) for c in calls] == [
        (la, False, dt.date(2026, 12, 3))
    ]
    calls.clear()

    # Five hours after the stories were built: past the refresh, so the next tick builds them.
    assert await tick(at("2026-12-03T15:00"), refresh_minutes=240) == 0
    assert [(c["listener_id"], c["shared"]) for c in calls] == [(hon, True)]
    assert count(engine, "shared_stage_runs") == 2
    assert {s for s, _ in episode_rows(engine, dt.date(2026, 12, 3)).values()} == {"published"}


async def test_a_tick_without_the_primary_never_ends_the_primarys_quiet_window(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    ldn = add_zoned(engine, "ldn", "Europe/London")
    start_morning(monkeypatch, config, day=dt.date(2026, 12, 2))
    day = dt.date(2026, 12, 3)

    # London's 05:00 is 00:00 ET: the tick carries the ET date of the primary's coming run.
    assert await tick(at("2026-12-03T05:00")) == 0

    assert episode_rows(engine, day)[ldn][0] == "published"
    assert count(engine, "morning_runs") == 0
    with engine.connect() as conn:
        # 04:50 ET: the primary's run has not started, and the jobs still keep out of its way.
        assert jobs.in_quiet_window(conn, at("2026-12-03T09:50")) is True
        assert delivery.shared_is_fresh(conn, at("2026-12-03T06:00"), dt.timedelta(hours=3))

    # The primary's own tick closes it, and latest_built_date names a date with stories.
    assert await tick(at("2026-12-03T10:00")) == 0
    with engine.connect() as conn:
        assert jobs.in_quiet_window(conn, at("2026-12-03T10:50")) is False
        assert jobs.latest_built_date(conn) == day
    # The primary reused London's stories: they were fresh, but his tick runs them anyway.
    assert episode_rows(engine, day)[PRIMARY][0] == "published"


async def test_the_story_window_follows_each_ticks_now(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_zoned(engine, "la", "America/Los_Angeles")
    start_morning(monkeypatch, config, day=FEED_DAY)
    calls = tick_calls(monkeypatch)

    await tick(at("2026-12-03T10:00"))
    await tick(at("2026-12-03T13:00"))

    assert [c["window_end"] for c in calls] == [at("2026-12-03T10:00"), at("2026-12-03T13:00")]


async def test_the_real_command_gives_ingest_a_little_slack(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    start_morning(monkeypatch, config, day=FEED_DAY)
    calls = tick_calls(monkeypatch)
    now = at("2026-12-03T10:00")

    assert await run_command._tick_main(now, ON, window_slack=delivery.WINDOW_SLACK) == 0

    assert calls[0]["window_end"] == now + delivery.WINDOW_SLACK


async def test_kiritimati_and_honolulu_in_one_tick_publish_for_their_own_dates(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    kir = add_zoned(engine, "kir", "Pacific/Kiritimati")
    hon = add_zoned(engine, "hon", "Pacific/Honolulu")
    start_morning(monkeypatch, config, day=FEED_DAY)

    assert await tick(at("2026-12-03T15:00")) == 0

    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT listener_id, episode_date, status FROM episodes ORDER BY listener_id")
        ).all()
    assert rows == [
        (kir, dt.date(2026, 12, 4), "published"),
        (hon, dt.date(2026, 12, 3), "published"),
    ]
    assert count(engine, "morning_runs") == 0


async def test_nobody_due_records_nothing_and_needs_no_providers(
    engine: Engine, tick_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_command, "preflight", lambda: pytest.fail("no listener is due"))

    assert await tick(at("2026-12-03T03:00")) == 0

    assert count(engine, "morning_runs") == 0 and count(engine, "shared_stage_runs") == 0
    assert count(engine, "episodes") == 0 and count(engine, "pipeline_runs") == 0


async def test_the_primary_publishes_when_another_listeners_build_fails(
    engine: Engine,
    tick_db: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    other = add_zoned(engine, "also-et", "America/New_York")
    after = add_zoned(engine, "after", "America/New_York")
    start_morning(monkeypatch, config, day=FEED_DAY)
    inner = run_command.run_pipeline

    async def breaking(*args: object, **kwargs: object) -> PipelineResult:
        if kwargs["listener_id"] == other:
            raise RuntimeError("a bug that is not a PipelineError")
        return await inner(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "run_pipeline", breaking)

    with caplog.at_level(logging.ERROR):
        assert (
            await tick(at("2026-12-03T10:00")) == 1
        )  # counted as a failure; the rest still publish

    rows = episode_rows(engine, dt.date(2026, 12, 3))
    assert rows[PRIMARY][0] == "published" and rows[after][0] == "published"
    assert other not in rows
    assert f"listener {other} failed" in caplog.text


async def test_the_primary_publishes_when_another_listener_has_an_invalid_zone(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    odd = add_zoned(engine, "odd", "America/New_York")
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE listeners SET time_zone = 'Nowhere/Land' WHERE id = :l"), {"l": odd}
        )
    start_morning(monkeypatch, config, day=FEED_DAY)

    assert await tick(at("2026-12-03T10:00")) == 0

    rows = episode_rows(engine, dt.date(2026, 12, 3))
    assert rows[PRIMARY][0] == "published" and rows[odd][0] == "published"  # treated as ET


async def test_a_failing_non_primary_listener_ends_the_tick_with_status_one(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = add_zoned(engine, "also-et", "America/New_York")
    start_morning(monkeypatch, config, day=FEED_DAY)
    inner = run_command.run_pipeline

    async def failing(*args: object, **kwargs: object) -> PipelineResult:
        if kwargs["listener_id"] == other:
            raise PipelineError("tts", PipelineResult(FEED_DAY, other), RuntimeError("x"))
        return await inner(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "run_pipeline", failing)

    assert await tick(at("2026-12-03T10:00")) == 1
    assert episode_rows(engine, dt.date(2026, 12, 3))[PRIMARY][0] == "published"


def finished_at(engine: Engine, day: dt.date) -> dt.datetime | None:
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT finished_at FROM morning_runs WHERE episode_date = :d"), {"d": day}
        ).scalar_one()


async def test_a_tick_that_waited_on_the_lock_builds_nobody_the_first_one_already_tried(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = add_zoned(engine, "also-et", "America/New_York")
    start_morning(monkeypatch, config, day=FEED_DAY)
    inner = run_command.run_pipeline
    attempts: list[int] = []

    async def failing(*args: object, **kwargs: object) -> PipelineResult:
        listener = kwargs["listener_id"]
        assert isinstance(listener, int)
        attempts.append(listener)
        if listener == other:
            result = PipelineResult(dt.date(2026, 12, 3), other)
            raise PipelineError("tts", result, RuntimeError("x"))
        return await inner(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "run_pipeline", failing)
    now = at("2026-12-03T10:00")
    day = dt.date(2026, 12, 3)
    real_due = delivery.due_listeners
    with engine.connect() as conn:
        stale = real_due(conn, now)  # what the second tick saw before it waited
    assert {d.listener.id for d in stale} == {PRIMARY, other}

    assert await tick(now) == 1  # the first tick: the primary published, the other failed
    first_finished = finished_at(engine, day)
    assert first_finished is not None

    seen: list[int] = []

    def due_then_stale(conn: Connection, at_: dt.datetime) -> list[delivery.Due]:
        seen.append(1)
        return stale if len(seen) == 1 else real_due(conn, at_)

    real_acquire = jobs.acquire_waiting

    def acquire_after_the_wait(eng: Engine) -> Connection | None:
        # The first tick's runs finished while the second waited on the lock.
        with eng.begin() as conn:
            conn.execute(text("UPDATE pipeline_runs SET finished_at = now() + interval '1 second'"))
        return real_acquire(eng)

    monkeypatch.setattr(delivery, "due_listeners", due_then_stale)
    monkeypatch.setattr(jobs, "acquire_waiting", acquire_after_the_wait)

    assert await tick(now) == 0  # the second tick: nothing is left for it to build

    assert len(seen) == 2  # the early check, then the check after the lock
    assert sorted(attempts) == [PRIMARY, other]  # one attempt each, none by the second tick
    assert episode_rows(engine, day)[PRIMARY][0] == "published"
    assert finished_at(engine, day) == first_finished  # not cleared by a second mark_started
    assert count(engine, "pipeline_runs") == 2


# ── The commands ───────────────────────────────────────────────────────────


def record_runs(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, object]]:
    seen: list[tuple[str, object]] = []

    async def dated(day: dt.date) -> int:
        seen.append(("dated", day))
        return 0

    async def ticked(now: dt.datetime, settings: DeliveryConfig, **_: object) -> int:
        seen.append(("tick", settings.enabled))
        return 0

    monkeypatch.setattr(run_command, "_main", dated)
    monkeypatch.setattr(run_command, "_tick_main", ticked)
    return seen


def test_flag_off_worker_is_todays_utc_run_and_tick_does_nothing(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    seen = record_runs(monkeypatch)

    assert run_command.main([]) == 0
    assert seen == [("dated", dt.datetime.now(UTC).date())]
    seen.clear()

    with caplog.at_level(logging.INFO):
        assert run_command.main(["--tick"]) == 0
    assert seen == []
    assert "delivery by time zone is off" in caplog.text
    assert run_command.main(["--date", "2026-12-03"]) == 0
    assert seen == [("dated", dt.date(2026, 12, 3))]


def test_flag_on_worker_is_a_tick_and_an_explicit_date_is_still_a_dated_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DELIVERY_BY_TIME_ZONE", "1")
    seen = record_runs(monkeypatch)

    assert run_command.main([]) == 0
    assert run_command.main(["--tick"]) == 0
    assert run_command.main(["--date", "2026-12-03"]) == 0

    assert seen == [("tick", True), ("tick", True), ("dated", dt.date(2026, 12, 3))]
    with pytest.raises(SystemExit):
        run_command.main(["--tick", "--date", "2026-12-03"])


def record_checks(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []

    async def dated(day: dt.date, alerts: AlertConfig) -> int:
        seen.append(f"dated {day}")
        return 0

    async def ticked(now: dt.datetime, alerts: AlertConfig) -> int:
        seen.append("tick")
        return 0

    monkeypatch.setattr(guards, "_check_command", dated)
    monkeypatch.setattr(guards, "_check_tick_command", ticked)
    return seen


def test_flag_off_check_published_is_todays_and_tick_checks_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = record_checks(monkeypatch)
    # Without NTFY_TOPIC --tick still exits 0: it does not even look for the alert target.
    assert guards.main(["check-published", "--tick"]) == 0
    assert seen == []
    monkeypatch.setenv("NTFY_TOPIC", "t")
    assert guards.main(["check-published", "--tick"]) == 0
    assert guards.main(["check-published"]) == 0
    assert seen == [f"dated {dt.datetime.now(UTC).date()}"]


def test_flag_on_check_published_is_a_tick_check_and_a_date_is_still_the_dated_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DELIVERY_BY_TIME_ZONE", "1")
    monkeypatch.setenv("NTFY_TOPIC", "t")
    seen = record_checks(monkeypatch)

    assert guards.main(["check-published"]) == 0
    assert guards.main(["check-published", "--tick"]) == 0
    assert guards.main(["check-published", "--date", "2026-12-03"]) == 0

    assert seen == ["tick", "tick", "dated 2026-12-03"]


# ── The tick check ─────────────────────────────────────────────────────────

ALERTS = AlertConfig(topic="secret-topic-b32b", server="https://ntfy.invalid")


async def check(conn: Connection, now: dt.datetime) -> list[httpx.Request]:
    pushes: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        pushes.append(request)
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        sent = await check_tick(conn, client, now=now, alerts=ALERTS)
    assert sent == bool(pushes)
    return pushes


async def test_an_la_listener_with_nothing_published_is_named_at_1430_not_1330(
    conn: Connection,
) -> None:
    zoned(conn, "la", "America/Los_Angeles")

    assert await check(conn, at("2026-12-03T13:30")) == []
    (push,) = await check(conn, at("2026-12-03T14:30"))

    body = push.content.decode()
    assert body == "No episode published for 2026-12-03 (la: no episode)."
    assert push.headers["Title"] == "earbrief: missed publish"
    assert await check(conn, at("2026-12-03T15:30")) == []  # 07:30 local: not this hour's


async def test_one_push_names_every_missed_listener_with_their_own_dates(conn: Connection) -> None:
    zoned(conn, "kir", "Pacific/Kiritimati")  # 06:30 on the 4th
    hon = zoned(conn, "hon", "Pacific/Honolulu")  # 06:30 on the 3rd, but published
    conn.execute(
        text(
            "INSERT INTO episodes (listener_id, episode_date, status) VALUES (:l, :d, 'published')"
        ),
        {"l": hon, "d": dt.date(2026, 12, 3)},
    )
    zoned(conn, "ldn", "Pacific/Honolulu")  # also Honolulu: missed

    (push,) = await check(conn, at("2026-12-03T16:30"))

    body = push.content.decode()
    assert "kir: no episode" in body and "ldn: no episode" in body and "hon" not in body
    assert "2026-12-03" in body and "2026-12-04" in body
    assert "secret-topic" not in body and "@" not in body


async def test_a_failed_episode_is_named_with_its_status(conn: Connection) -> None:
    la = zoned(conn, "la", "America/Los_Angeles")
    conn.execute(
        text("INSERT INTO episodes (listener_id, episode_date, status) VALUES (:l, :d, 'failed')"),
        {"l": la, "d": dt.date(2026, 12, 3)},
    )
    (push,) = await check(conn, at("2026-12-03T14:30"))
    assert "la: failed" in push.content.decode()


async def test_a_listener_who_started_after_0500_local_today_is_not_named(
    conn: Connection,
) -> None:
    # Started 05:30 PST on the 3rd, after the tick: their episode is the job's.
    zoned(conn, "joined", "America/Los_Angeles", started=at("2026-12-03T13:30"))
    assert await check(conn, at("2026-12-03T14:30")) == []
    # Started at 04:59 local: the tick should have built them, so they are named.
    zoned(conn, "early", "America/Los_Angeles", started=at("2026-12-03T12:59"))
    (push,) = await check(conn, at("2026-12-03T14:30"))
    assert "early" in push.content.decode() and "joined" not in push.content.decode()


async def test_a_single_primary_is_reported_in_todays_short_form(conn: Connection) -> None:
    # The primary's started_at defaults to the real now() when the database is made, so pin it.
    conn.execute(
        text("UPDATE listeners SET started_at = :s WHERE id = :p"), {"s": STARTED, "p": PRIMARY}
    )
    (push,) = await check(conn, at("2026-12-03T11:30"))  # 06:30 ET
    assert push.content.decode() == "No episode published for 2026-12-03 (status: no episode)."


async def test_an_unreachable_database_alerts_as_today(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pushes: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        pushes.append(request)
        return httpx.Response(200)

    monkeypatch.setenv("NTFY_TOPIC", "t")
    monkeypatch.setattr(guards, "database_url", lambda: "postgresql+psycopg://u:p@127.0.0.1:1/x")
    monkeypatch.setattr(
        guards, "new_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handle))
    )

    assert await guards._check_tick_command(at("2026-12-03T11:30"), ALERTS) == 1

    (push,) = pushes
    assert "database is unreachable" in push.content.decode()
    assert "p@" not in capsys.readouterr().err


# ── First-episode jobs ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("zone", "now", "want"),
    [
        ("America/Los_Angeles", "2026-12-03T12:59", dt.date(2026, 12, 2)),  # 04:59
        ("America/Los_Angeles", "2026-12-03T13:00", dt.date(2026, 12, 3)),  # 05:00
        ("America/Los_Angeles", "2026-12-03T07:59", dt.date(2026, 12, 2)),  # 23:59 on the 2nd
        ("Europe/London", "2026-07-03T03:59", dt.date(2026, 7, 2)),  # 04:59 BST
        ("Europe/London", "2026-07-03T04:00", dt.date(2026, 7, 3)),
        ("Pacific/Auckland", "2026-12-02T16:00", dt.date(2026, 12, 3)),  # a day ahead of UTC
        ("Pacific/Auckland", "2026-12-02T15:59", dt.date(2026, 12, 2)),
    ],
)
def test_a_job_is_dated_yesterday_before_0500_local_and_today_from_0500(
    zone: str, now: str, want: dt.date
) -> None:
    assert delivery.job_episode_date(at(now), zoneinfo.ZoneInfo(zone)) == want


async def test_a_job_with_the_flag_on_builds_the_listeners_local_date(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE listeners SET time_zone = 'Pacific/Auckland' WHERE id = :l"),
            {"l": listener},
        )
    # 18:00 UTC on DAY+1 is 07:00 on DAY+2 in Auckland (NZDT); the stories are DAY's.
    assert await run_next(engine, config, now=JOB_NOW, delivery_config=ON) == 0

    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT status, episode_date FROM jobs WHERE listener_id = :l"), {"l": listener}
        ).one()
    assert row == ("published", DAY + dt.timedelta(days=2))
    assert episode_rows(engine, DAY + dt.timedelta(days=2))[listener][0] == "published"


async def test_a_job_with_the_flag_on_before_0500_local_builds_yesterdays_date(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine)
    # 08:00 UTC on DAY+1 is 03:00 ET: before the quiet window, and before 05:00 local.
    now = dt.datetime.combine(DAY + dt.timedelta(days=1), dt.time(8), UTC)

    assert await run_next(engine, config, now=now, delivery_config=ON) == 0

    with engine.connect() as conn:
        day = conn.execute(
            text("SELECT episode_date FROM jobs WHERE listener_id = :l"), {"l": listener}
        ).scalar_one()
    assert day == DAY


async def test_a_job_with_the_flag_off_keeps_the_latest_built_date(
    engine: Engine, tick_db: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    set_marker(engine, DAY + dt.timedelta(days=1), built=False, finished=True)
    listener, _ = start_listener(engine)

    assert await run_next(engine, config, now=JOB_NOW) == 0

    assert episode_rows(engine, DAY)[listener][0] == "published"


# ── Migration 0029 and the box ─────────────────────────────────────────────


def test_migration_0029_adds_the_table_and_downgrades(conn: Connection) -> None:
    spec = importlib.util.spec_from_file_location(
        "migration_0029", ROOT / "migrations/versions/0029_shared_stage_runs.py"
    )
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert conn.execute(text("SELECT to_regclass('shared_stage_runs')")).scalar() is None
        migration.upgrade()
    assert conn.execute(text("SELECT count(*) FROM shared_stage_runs")).scalar() == 0
    assert migration.revision == "0029" and migration.down_revision == "0028"


def test_the_box_compose_has_the_two_hourly_services_and_sets_no_flag() -> None:
    path = ROOT / "box/docker-compose.box.yml"
    services = yaml.safe_load(path.read_text())["services"]

    assert services["tick"]["command"] == ["worker", "--tick"]
    assert services["check-tick"]["command"] == [
        "python",
        "-m",
        "earbrief.guards",
        "check-published",
        "--tick",
    ]
    for new, old in (("tick", "worker"), ("check-tick", "check")):
        assert services[new]["profiles"] == ["jobs"] == services[old]["profiles"]
        assert services[new]["mem_limit"] == services[old]["mem_limit"]
        assert services[new]["restart"] == "no"
    assert services["tick"]["environment"] == services["worker"]["environment"]
    assert services["tick"]["volumes"] == services["worker"]["volumes"]
    code = [ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("#")]
    assert not any("DELIVERY_BY_TIME_ZONE" in ln for ln in code)
