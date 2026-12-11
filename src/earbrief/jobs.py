"""First-episode jobs and the lock and marker that keep them off the morning run (EAR-59).

Finishing onboarding queues one ``first_episode`` job for the listener (design 18.6,
``docs/specs/first-episode-jobs.md``, decision 0011). ``python -m earbrief.jobs run-next``, run
once a minute by a systemd timer on the box, builds at most one job's episode from the latest
shared stories (no ingest, normalize or cluster) and exits.

**The lock.** :data:`EPISODE_BUILD_LOCK` is a session-level Postgres advisory lock held on a
dedicated connection. The morning run waits for it (up to :data:`LOCK_WAIT`, then runs anyway
with an alert: the primary's episode matters more than an overlap, and the episodes table's
``(listener_id, episode_date)`` key still prevents two, EI-6). A job only ever tries it.

**The marker.** ``morning_runs`` records when the morning run started, when the day's stories were
built and when it finished. The runner reads it to pick the date and to keep out of the run's way
from 04:45 ET until it finishes (or 08:00). Every marker write is best effort: a failure is
logged and the run goes on (EI-11).

A failed, skipped or stale job is never retried: the listener's episode comes from the next
morning run.
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
import time
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

import anyio
import httpx
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from earbrief import audio_deletions, delivery, llm, runs, tts
from earbrief.db import database_url, display_database_url
from earbrief.guards import global_cap_reached
from earbrief.ingest import new_client
from earbrief.listeners import Listener
from earbrief.local import TIMEZONE
from earbrief.worker.pipeline import PipelineConfig, episode_status

if TYPE_CHECKING:  # run imports this module, so the runtime imports are inside the functions
    from earbrief.run import Preflight, RunLimits

log = logging.getLogger(__name__)

#: The one lock between the morning run and a job. Distinct from accounts' ``_INVITE_LOCK``.
EPISODE_BUILD_LOCK = 5510_0002
#: How long the morning run waits for the lock (Postgres interval syntax). A job holds it for at
#: most :data:`JOB_BUDGET_S`, and no job starts from 04:45 ET.
LOCK_WAIT = "20min"
#: How long a marker write may wait on a lock.
MARKER_LOCK_TIMEOUT = "5s"
LOCK_ALERT_TITLE = "earbrief: morning run did not get the build lock"

#: A job's run is stopped this long after it starts.
JOB_BUDGET_S = 15 * 60.0
#: A ``running`` job older than this lost its process (the unit's backstop is 17 minutes).
STALE_AFTER = dt.timedelta(minutes=20)
#: Jobs keep out of the morning run's way between these local times, unless it has finished.
QUIET_FROM = dt.time(4, 45)
QUIET_UNTIL = dt.time(8, 0)

#: What the subscribe page shows for each job state (docs/specs/first-episode-jobs.md).
MESSAGES = {
    "none": "Your first episode arrives tomorrow morning.",
    "queued": "Your first episode is queued. It's usually in your feed within five minutes.",
    "running": "Your first episode is being made now.",
    "published": "Your first episode is in your feed.",
    "later": "Your first episode will arrive tomorrow morning.",
}
#: The states the page keeps polling in.
LIVE_STATES = ("queued", "running")


class JobTimeout(Exception):  # noqa: N818 - it is an event, not an error
    """A checkpoint came after the job's deadline: the stage in flight is rolled back."""


# ── Queueing and progress ──────────────────────────────────────────────────


def enqueue_first_episode(conn: Connection, listener_id: int, *, now: dt.datetime) -> None:
    """Queue the listener's first-episode job; a second call adds nothing (one per account)."""
    conn.execute(
        text("""
            INSERT INTO jobs (listener_id, kind, created_at)
            VALUES (:l, 'first_episode', :now)
            ON CONFLICT (listener_id, kind) DO NOTHING
        """),
        {"l": listener_id, "now": now},
    )


def first_episode_state(conn: Connection, listener_id: int) -> str:
    """``none``, ``queued``, ``running``, ``published`` or ``later`` for this listener's own job."""
    status = conn.execute(
        text("SELECT status FROM jobs WHERE listener_id = :l AND kind = 'first_episode'"),
        {"l": listener_id},
    ).scalar()
    if status is None:
        return "none"
    return status if status in ("queued", "running", "published") else "later"


# ── The lock ───────────────────────────────────────────────────────────────


def _lock_connection(engine: Engine) -> Connection:
    # Autocommit: a session lock must not sit in an open transaction, and the connection does
    # nothing else.
    return engine.execution_options(isolation_level="AUTOCOMMIT").connect()


def acquire_waiting(engine: Engine) -> Connection | None:
    """The morning run's take on the lock: wait up to :data:`LOCK_WAIT`.

    Returns the connection holding it, or None when it could not be taken (logged; the caller
    alerts and runs anyway). Never raises.
    """
    conn: Connection | None = None
    try:
        conn = _lock_connection(engine)
        conn.execute(text(f"SET lock_timeout = '{LOCK_WAIT}'"))
        conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": EPISODE_BUILD_LOCK})
        conn.execute(text("SET lock_timeout = 0"))
        return conn
    except Exception as exc:  # the primary's episode never waits on this
        log.warning("morning run did not get the episode-build lock: %s", type(exc).__name__)
        if conn is not None:
            _close(conn)
        return None


def try_acquire(engine: Engine) -> Connection | None:
    """A job's take on the lock: never waits. None when someone else holds it."""
    conn = _lock_connection(engine)
    try:
        got = conn.execute(
            text("SELECT pg_try_advisory_lock(:k)"), {"k": EPISODE_BUILD_LOCK}
        ).scalar()
    except Exception:
        _close(conn)
        raise
    if not got:
        _close(conn)
        return None
    return conn


def release(conn: Connection | None) -> None:
    """Drop the lock and close its connection (closing alone would also release it)."""
    if conn is None:
        return
    try:
        conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": EPISODE_BUILD_LOCK})
    except Exception as exc:  # the connection closing releases it anyway
        log.warning("episode-build lock release failed: %s", type(exc).__name__)
    _close(conn)


def _close(conn: Connection) -> None:
    try:
        conn.close()
    except Exception as exc:  # nothing to do about a connection that is already gone
        log.warning("lock connection close failed: %s", type(exc).__name__)


# ── The morning run's marker ───────────────────────────────────────────────

_MARK_START = text("""
    INSERT INTO morning_runs (episode_date, started_at) VALUES (:d, :now)
    ON CONFLICT (episode_date) DO UPDATE SET started_at = EXCLUDED.started_at, finished_at = NULL
""")
_MARK_BUILT = text("""
    UPDATE morning_runs SET stories_built_at = :now
    WHERE episode_date = :d AND stories_built_at IS NULL
""")
# An upsert, so a run whose start was not recorded still tells the jobs it is over.
_MARK_FINISHED = text("""
    INSERT INTO morning_runs (episode_date, started_at, finished_at) VALUES (:d, :now, :now)
    ON CONFLICT (episode_date) DO UPDATE SET finished_at = EXCLUDED.finished_at
""")


def _mark(engine: Engine, statement: object, episode_date: dt.date) -> None:
    """One marker write in a transaction of its own; a failure is logged, never raised."""
    try:
        with engine.begin() as conn:
            conn.execute(text(f"SET LOCAL lock_timeout = '{MARKER_LOCK_TIMEOUT}'"))
            conn.execute(
                statement,  # type: ignore[arg-type]
                {"d": episode_date, "now": dt.datetime.now(dt.UTC)},
            )
    except Exception as exc:  # no bookkeeping failure is worth the morning's episode
        log.warning("morning_runs marker not written: %s", type(exc).__name__)


def mark_started(engine: Engine, episode_date: dt.date) -> None:
    _mark(engine, _MARK_START, episode_date)


def mark_stories_built(engine: Engine, episode_date: dt.date) -> None:
    _mark(engine, _MARK_BUILT, episode_date)


def mark_finished(engine: Engine, episode_date: dt.date) -> None:
    _mark(engine, _MARK_FINISHED, episode_date)


# ── The runner ─────────────────────────────────────────────────────────────


def in_quiet_window(conn: Connection, now: dt.datetime) -> bool:
    """Whether the morning run may be (or be about to be) building: jobs keep out.

    From 04:45 ET until today's marker has a ``finished_at``, and never from 08:00 on, so a
    morning run that never started or never finished cannot hold jobs all day.
    """
    local = now.astimezone(TIMEZONE)
    if not QUIET_FROM <= local.time() < QUIET_UNTIL:
        return False
    finished = conn.execute(
        text("SELECT finished_at FROM morning_runs WHERE episode_date = :d"), {"d": local.date()}
    ).scalar()
    return finished is None


def latest_built_date(conn: Connection) -> dt.date | None:
    """The newest episode date whose shared stories exist (spec step 5)."""
    found = conn.execute(
        text("SELECT max(episode_date) FROM morning_runs WHERE stories_built_at IS NOT NULL")
    ).scalar()
    if found is not None:
        return found
    # The first days after deploy have no marker: a run that reached the cluster stage did it.
    return conn.execute(
        text("SELECT max(episode_date) FROM pipeline_runs WHERE stage_ms ->> 'cluster' IS NOT NULL")
    ).scalar()


def _finish(engine: Engine, job_id: int, status: str, outcome: str | None) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("""
                UPDATE jobs SET status = :s, outcome = :o, finished_at = :now WHERE id = :id
            """),
            {"s": status, "o": outcome, "now": dt.datetime.now(dt.UTC), "id": job_id},
        )


def sweep_stale(engine: Engine, *, now: dt.datetime) -> None:
    """A ``running`` job older than :data:`STALE_AFTER` lost its process: it fails, ``stale``."""
    with engine.begin() as conn:
        conn.execute(
            text("""
                UPDATE jobs SET status = 'failed', outcome = 'stale', finished_at = :now
                WHERE status = 'running' AND started_at < :cutoff
            """),
            {"now": now, "cutoff": now - STALE_AFTER},
        )


async def run_next(
    engine: Engine,
    *,
    now: dt.datetime,
    preflight: Callable[[], Preflight | str],
    config: PipelineConfig,
    limits: RunLimits,
    http: httpx.AsyncClient,
    deadline_s: float = JOB_BUDGET_S,
    monotonic: Callable[[], float] = time.monotonic,
    delivery_config: delivery.DeliveryConfig | None = None,
) -> int:
    """Handle at most one queued job. Exit status: 0 for any job outcome, 1 for a runner error."""
    # A deleted account's audio leaves the box on every tick, even in the morning run's window
    # (best effort, EAR-60b).
    audio_deletions.drain(engine, config.publish.audio_dir)
    sweep_stale(engine, now=now)
    with engine.connect() as conn:
        if in_quiet_window(conn, now):
            print("jobs: the morning run's window; nothing done")
            return 0
        job = conn.execute(
            text("""
                SELECT j.id, j.listener_id, l.name
                FROM jobs j JOIN listeners l ON l.id = j.listener_id
                WHERE j.status = 'queued' AND j.kind = 'first_episode'
                ORDER BY j.created_at, j.id LIMIT 1 FOR UPDATE OF j SKIP LOCKED
            """)
        ).first()
        if job is None:
            conn.rollback()
            print("jobs: nothing queued")
            return 0
        lock = try_acquire(engine)
        if lock is None:
            conn.rollback()
            print("jobs: another episode build holds the lock; the job stays queued")
            return 0
        try:
            return await _run_job(
                engine,
                conn,
                job_id=job.id,
                listener=Listener(job.listener_id, job.name),
                now=now,
                preflight=preflight,
                config=config,
                limits=limits,
                http=http,
                deadline_s=deadline_s,
                monotonic=monotonic,
                by_time_zone=delivery_config is not None and delivery_config.enabled,
            )
        finally:
            release(lock)


async def _run_job(
    engine: Engine,
    conn: Connection,
    *,
    job_id: int,
    listener: Listener,
    now: dt.datetime,
    preflight: Callable[[], Preflight | str],
    config: PipelineConfig,
    limits: RunLimits,
    http: httpx.AsyncClient,
    deadline_s: float,
    monotonic: Callable[[], float],
    by_time_zone: bool = False,
) -> int:
    from earbrief import run as morning

    day = latest_built_date(conn)
    if day is None:
        conn.rollback()
        print("jobs: no day's stories are built yet; the job stays queued")
        return 0
    window_end = None
    if by_time_zone:
        # The listener's own local date (spec "First-episode jobs"); the stories built so far
        # end now, so the script's window does too.
        day = delivery.job_episode_date(now, delivery.listener_zone(conn, listener.id))
        window_end = now
    if episode_status(conn, day, listener_id=listener.id) == "published":
        _settle(conn, job_id, "published", "already_published", day)
        print(f"jobs: job {job_id} already has its {day} episode")
        return 0
    if global_cap_reached(
        conn, episode_date=day, config=config.spend, cap_cents=limits.global_cap_cents
    ):
        _settle(conn, job_id, "skipped", "global_spend_cap", day)
        await morning.alert_global_cap_once(
            engine,
            http,
            episode_date=day,
            spend=config.spend,
            cap_cents=limits.global_cap_cents,
            skipped=1,
        )
        print(f"jobs: job {job_id} skipped, the global spend cap is reached")
        return 0
    ready = preflight()
    if isinstance(ready, str):
        conn.rollback()
        print(ready, file=sys.stderr)
        return 1
    conn.execute(
        text(
            "UPDATE jobs SET status = 'running', started_at = :now, episode_date = :d "
            "WHERE id = :id"
        ),
        {"now": now, "d": day, "id": job_id},
    )
    conn.commit()

    started = monotonic()
    started_at = dt.datetime.now(dt.UTC)
    earlier = _earlier_spend(conn, listener.id, day)
    tokens = llm.TokenBudget.from_env()
    chars = tts.CharacterBudget.from_env()

    def checkpoint() -> None:
        # Before the commit: a stage past the deadline is rolled back, so nothing past the last
        # commit is published.
        if monotonic() - started > deadline_s:
            raise JobTimeout
        conn.commit()

    try:
        with anyio.fail_after(deadline_s):  # for a call that hangs
            _, stage = await morning._run_listener(
                conn,
                engine,
                http,
                ready,
                config,
                listener=listener,
                episode_date=day,
                shared=False,
                labelled=True,
                before_ms={},
                checkpoint=checkpoint,
                tokens=tokens,
                chars=chars,
                window_end=window_end,
            )
    except (JobTimeout, TimeoutError):
        conn.rollback()
        try:
            _account_for_failed_run(
                engine,
                morning,
                config=config,
                listener=listener,
                day=day,
                started_at=started_at,
                earlier=earlier,
                tokens=tokens.used,
                characters=chars.used,
                outcome="timeout",
            )
        except Exception as acc:  # the job must still be settled at once, not left to the sweep
            log.warning("job spend not recorded: %s", type(acc).__name__)
        _finish(engine, job_id, "failed", "timeout")
        print(f"jobs: job {job_id} timed out; nothing published", file=sys.stderr)
        return 0
    except Exception as exc:  # a bug in the run: the job fails, and so does the runner
        conn.rollback()
        # The stage in flight was paid for too (EI-9, spec step 11); best effort, as for a timeout.
        try:
            _account_for_failed_run(
                engine,
                morning,
                config=config,
                listener=listener,
                day=day,
                started_at=started_at,
                earlier=earlier,
                tokens=tokens.used,
                characters=chars.used,
                outcome="error",
            )
        except Exception as acc:  # the job must still be settled and the runner still exit 1
            log.warning("job spend not recorded: %s", type(acc).__name__)
        _finish(engine, job_id, "failed", "error")
        log.error("job %d failed unexpectedly: %s", job_id, type(exc).__name__)
        return 1
    _finish(engine, job_id, "published" if stage is None else "failed", stage)
    print(f"jobs: job {job_id} {'published' if stage is None else f'failed at {stage}'}")
    return 0


def _earlier_spend(conn: Connection, listener_id: int, day: dt.date) -> tuple[int, int]:
    row = conn.execute(
        text(
            "SELECT tokens, tts_characters FROM daily_spend "
            "WHERE listener_id = :l AND episode_date = :d"
        ),
        {"l": listener_id, "d": day},
    ).one_or_none()
    return (int(row[0]), int(row[1])) if row is not None else (0, 0)


def _account_for_failed_run(
    engine: Engine,
    morning: Any,
    *,
    config: PipelineConfig,
    listener: Listener,
    day: dt.date,
    started_at: dt.datetime,
    earlier: tuple[int, int],
    tokens: int,
    characters: int,
    outcome: str,
) -> None:
    """After a timeout or an error rolled the stage in flight back, make the spend whole.

    The rollback took that stage's ``daily_spend`` write with it, but the provider was paid. The
    row is set to what it held before the job plus the whole run's usage, so nothing is lost and
    nothing is counted twice, whatever the earlier checkpoints committed. Best effort: the job is
    already settled as failed.
    """
    try:
        with engine.begin() as other:
            other.execute(text("SET LOCAL lock_timeout = '5s'"))
            other.execute(
                text("""
                    INSERT INTO daily_spend (listener_id, episode_date, tokens, tts_characters)
                    VALUES (:l, :d, :t, :c)
                    ON CONFLICT (listener_id, episode_date) DO UPDATE SET
                      tokens = EXCLUDED.tokens, tts_characters = EXCLUDED.tts_characters
                """),
                {
                    "l": listener.id,
                    "d": day,
                    "t": earlier[0] + tokens,
                    "c": earlier[1] + characters,
                },
            )
    except Exception as exc:  # the job's outcome matters more than its bookkeeping
        log.warning("job spend not recorded: %s", type(exc).__name__)
    morning.write_run_best_effort(
        engine,
        runs.RunRecord(
            episode_date=day,
            started_at=started_at,
            finished_at=dt.datetime.now(dt.UTC),
            started_from=None,
            outcome=outcome,
            stage_ms={},
            tokens=tokens,
            tts_characters=characters,
            cost_cents=config.spend.cents(tokens, characters),
            grounding_checked=None,
            grounding_rejected=None,
            listener_id=listener.id,
        ),
    )


def _settle(conn: Connection, job_id: int, status: str, outcome: str, day: dt.date) -> None:
    conn.execute(
        text("""
            UPDATE jobs SET status = :s, outcome = :o, episode_date = :d, finished_at = :now
            WHERE id = :id
        """),
        {"s": status, "o": outcome, "d": day, "now": dt.datetime.now(dt.UTC), "id": job_id},
    )
    conn.commit()


# ── The command ────────────────────────────────────────────────────────────


async def _run_next_command() -> int:
    from earbrief import run as morning

    engine = create_engine(database_url(), poolclass=NullPool, hide_parameters=True)
    try:
        config = PipelineConfig.from_env()
        limits = morning.RunLimits.from_env()
        async with new_client() as http:
            return await run_next(
                engine,
                now=dt.datetime.now(dt.UTC),
                preflight=morning.preflight,
                config=config,
                limits=limits,
                http=http,
                delivery_config=delivery.DeliveryConfig.from_env(),
            )
    except OperationalError:
        print(f"cannot reach {display_database_url()}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m earbrief.jobs", description="The first-episode job runner."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "run-next",
        help="run the oldest queued first-episode job, if any and if it may run now, then exit",
    )
    parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    return anyio.run(_run_next_command)


if __name__ == "__main__":
    sys.exit(main())
