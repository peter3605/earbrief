"""Delivery by time zone: who is due now, who missed, and which date a job builds (EAR-B32b).

With ``DELIVERY_BY_TIME_ZONE`` on, an hourly tick builds each started listener whose local time
is in ``[05:00, 06:00)`` and who has no published episode for their local date, and an hourly
check names those still without one in ``[06:00, 07:00)`` (``docs/specs/time-zone-delivery.md``
Part B, decision 0015). Everything here takes ``now`` as an argument, so tests fix the clock, and
every query is scoped to one listener (EI-4). Flag unset means today's behaviour (EI-11): this
module is then never reached.

**Shared stages and ``morning_runs``.** ``morning_runs`` stays "the primary's morning run": only a
tick that includes the primary writes it, so the jobs' quiet window protects the primary's 05:00
ET tick and ``latest_built_date`` still returns a date whose stories exist. When the shared stages
(ingest, normalize, cluster) last finished is kept apart, in ``shared_stage_runs`` (migration
0029): a tick for another zone reuses the stories while that is newer than
``SHARED_REFRESH_MINUTES``.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import zoneinfo
from dataclasses import dataclass

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import OperationalError

from earbrief.listeners import DEFAULT_TIME_ZONE, PRIMARY, Listener, valid_time_zone

log = logging.getLogger(__name__)

#: A listener is due from this local time for an hour.
BUILD_FROM = dt.time(5, 0)
#: New York time at which the one daily run starts while the flag is off. The timer that starts it
#: (``earbrief-run``) lives in apps-infra: this is only what ``delivery_words`` says, and changing
#: it moves no run.
RUN_STARTS_NEW_YORK = dt.time(5, 0)
#: The check names the missing from this local time for an hour.
CHECK_FROM = dt.time(6, 0)
#: The check's hour ends here; from then an unmade episode is missed.
CHECK_TO = dt.time(7, 0)
DEFAULT_SHARED_REFRESH_MINUTES = 180
MIN_SHARED_REFRESH_MINUTES = 30
MAX_SHARED_REFRESH_MINUTES = 1440
#: A tick's story window ends this long after the tick starts: stories with no publication time
#: are dated by when ingest fetched them, which is after the tick began (a real run only).
WINDOW_SLACK = dt.timedelta(minutes=30)
#: What the lock timeout of a record write waits (best effort, like the ``morning_runs`` markers).
_RECORD_LOCK_TIMEOUT = "5s"


@dataclass(frozen=True)
class DeliveryConfig:
    """The two settings of delivery by time zone, read once (EAR-B32b)."""

    enabled: bool = False
    shared_refresh: dt.timedelta = dt.timedelta(minutes=DEFAULT_SHARED_REFRESH_MINUTES)

    @classmethod
    def from_env(cls) -> DeliveryConfig:
        enabled = os.environ.get("DELIVERY_BY_TIME_ZONE", "").strip().lower() in {"1", "true"}
        if not enabled:
            return cls()
        minutes = DEFAULT_SHARED_REFRESH_MINUTES
        raw = os.environ.get("SHARED_REFRESH_MINUTES", "")
        if raw.strip():
            try:
                minutes = int(raw)
            except ValueError:
                log.warning(
                    "SHARED_REFRESH_MINUTES=%r is not an integer; using %d",
                    raw,
                    DEFAULT_SHARED_REFRESH_MINUTES,
                )
        minutes = max(MIN_SHARED_REFRESH_MINUTES, min(MAX_SHARED_REFRESH_MINUTES, minutes))
        return cls(enabled=True, shared_refresh=dt.timedelta(minutes=minutes))


@dataclass(frozen=True)
class Due:
    """A listener to build now, and the local date their episode carries."""

    listener: Listener
    episode_date: dt.date


@dataclass(frozen=True)
class Missed:
    """A listener whose local-date episode is not published at the check."""

    listener: Listener
    episode_date: dt.date
    status: str | None


@dataclass(frozen=True)
class _Started:
    listener: Listener
    zone: zoneinfo.ZoneInfo
    started_at: dt.datetime


def _zone(name: str | None, *, bad: set[str]) -> zoneinfo.ZoneInfo:
    """The zone a row names; ET (and a note in ``bad``) when it is not in the list."""
    if name is not None and valid_time_zone(name):
        try:
            return zoneinfo.ZoneInfo(name)
        except (zoneinfo.ZoneInfoNotFoundError, ValueError):
            pass
    bad.add(str(name))
    return zoneinfo.ZoneInfo(DEFAULT_TIME_ZONE)


def started_listeners(conn: Connection) -> list[_Started]:
    """Every started listener with their zone, in id order (primary first).

    A row whose ``time_zone`` is not in ``TIME_ZONES`` counts as ET; that is logged once per
    call, by listener id (EI-8).
    """
    rows = conn.execute(
        text("""
            SELECT id, name, time_zone, started_at FROM listeners
            WHERE started_at IS NOT NULL ORDER BY id
        """)
    ).all()
    found: list[_Started] = []
    invalid: list[int] = []
    for row in rows:
        bad: set[str] = set()
        zone = _zone(row.time_zone, bad=bad)
        if bad:
            invalid.append(row.id)
        found.append(_Started(Listener(row.id, row.name), zone, row.started_at))
    if invalid:
        log.warning(
            "listeners %s have a time zone that is not in the list; treated as %s",
            ", ".join(str(i) for i in invalid),
            DEFAULT_TIME_ZONE,
        )
    return found


def listener_zone(conn: Connection, listener_id: int) -> zoneinfo.ZoneInfo:
    """One listener's zone, ET when the row's is not valid (for the jobs)."""
    name = conn.execute(
        text("SELECT time_zone FROM listeners WHERE id = :id"), {"id": listener_id}
    ).scalar_one_or_none()
    return _zone(name, bad=set())


def _status(conn: Connection, listener_id: int, day: dt.date) -> str | None:
    return conn.execute(
        text("SELECT status FROM episodes WHERE listener_id = :l AND episode_date = :d"),
        {"l": listener_id, "d": day},
    ).scalar()


def due_listeners(conn: Connection, now: dt.datetime) -> list[Due]:
    """Spec tick step 1: local time in ``[05:00, 06:00)`` and nothing published for the local date.

    A listener whose check fails is logged and left out: choosing one never stops another's
    episode, the primary's above all.
    """
    due: list[Due] = []
    for started in started_listeners(conn):
        try:
            local = now.astimezone(started.zone)
            if not BUILD_FROM <= local.time() < CHECK_FROM:
                continue
            day = local.date()
            if _status(conn, started.listener.id, day) != "published":
                due.append(Due(started.listener, day))
        except OperationalError:
            raise
        except Exception as exc:  # one listener's row must not stop the tick
            log.error("tick: listener %d skipped: %s", started.listener.id, type(exc).__name__)
            with_rollback(conn)
    return due


def with_rollback(conn: Connection) -> None:
    try:
        conn.rollback()
    except Exception as exc:  # nothing more to do for a connection that cannot roll back
        log.warning("rollback failed: %s", type(exc).__name__)


def missed_listeners(conn: Connection, now: dt.datetime) -> list[Missed]:
    """The tick check: local time in ``[06:00, 07:00)``, started before 05:00 local, unpublished.

    A listener who started after 05:00 local on their date is left out: their episode is the
    first-episode job's (EAR-59).
    """
    missed: list[Missed] = []
    for started in started_listeners(conn):
        try:
            local = now.astimezone(started.zone)
            if not CHECK_FROM <= local.time() < CHECK_TO:
                continue
            day = local.date()
            five = dt.datetime.combine(day, BUILD_FROM, started.zone)
            if started.started_at >= five:
                continue
            status = _status(conn, started.listener.id, day)
            if status != "published":
                missed.append(Missed(started.listener, day, status))
        except OperationalError:
            raise
        except Exception as exc:  # the check must still name the others
            log.error(
                "tick check: listener %d skipped: %s", started.listener.id, type(exc).__name__
            )
            with_rollback(conn)
    return missed


def missed_date(
    conn: Connection, listener_id: int, now: dt.datetime, *, by_time_zone: bool
) -> dt.date | None:
    """The listener's local date, when that day's episode was due and not made, else None.

    For ``GET /api/v1/episodes`` (``docs/specs/api.md``, decision 0039). Reads only this
    listener's rows (EI-4). Never raises: a query that fails is logged by its type alone (EI-8) and
    gives None, and the savepoint leaves the caller's transaction usable (EI-11).
    """
    try:
        with conn.begin_nested():
            return _missed_date(conn, listener_id, now, by_time_zone=by_time_zone)
    except Exception as exc:  # the episode list must still go out
        log.warning("missed: not known: %s", type(exc).__name__)
        return None


def _missed_date(
    conn: Connection, listener_id: int, now: dt.datetime, *, by_time_zone: bool
) -> dt.date | None:
    row = conn.execute(
        text("SELECT time_zone, started_at FROM listeners WHERE id = :id"), {"id": listener_id}
    ).one_or_none()
    if row is None or row.started_at is None:
        return None
    zone = _zone(row.time_zone, bad=set())
    local = now.astimezone(zone)
    day = local.date()
    if _status(conn, listener_id, day) == "published":
        return None
    making = conn.execute(
        text("""
            SELECT 1 FROM jobs
            WHERE listener_id = :l AND kind = 'first_episode' AND status IN ('queued', 'running')
        """),
        {"l": listener_id},
    ).first()
    if making is not None:
        return None
    if by_time_zone:
        # The same rule as missed_listeners, but from 07:00 on: the tick has stopped trying.
        five = dt.datetime.combine(day, BUILD_FROM, zone)
        return day if local.time() >= CHECK_TO and row.started_at < five else None
    # One run a day, dated by New York.
    if now.astimezone(zoneinfo.ZoneInfo(DEFAULT_TIME_ZONE)).date() != day:
        return None
    run = conn.execute(
        text("SELECT started_at, finished_at FROM morning_runs WHERE episode_date = :d"),
        {"d": day},
    ).one_or_none()
    if run is None or run.finished_at is None or row.started_at >= run.started_at:
        return None
    return day


def job_episode_date(now: dt.datetime, zone: zoneinfo.ZoneInfo) -> dt.date:
    """The date a first-episode job builds: today's local from 05:00 local, else yesterday's."""
    local = now.astimezone(zone)
    return local.date() if local.time() >= BUILD_FROM else local.date() - dt.timedelta(days=1)


# ── When the shared stages last finished ───────────────────────────────────


def shared_is_fresh(conn: Connection, now: dt.datetime, refresh: dt.timedelta) -> bool:
    """Whether the shared stages finished within ``refresh`` before ``now``."""
    last = conn.execute(text("SELECT max(finished_at) FROM shared_stage_runs")).scalar()
    return last is not None and now - last <= refresh


def record_shared_run(engine: Engine, *, finished_at: dt.datetime, episode_date: dt.date) -> None:
    """Note that the shared stages ran; best effort, a failure is logged (EI-11)."""
    try:
        with engine.begin() as conn:
            conn.execute(text(f"SET LOCAL lock_timeout = '{_RECORD_LOCK_TIMEOUT}'"))
            conn.execute(
                text("INSERT INTO shared_stage_runs (finished_at, episode_date) VALUES (:t, :d)"),
                {"t": finished_at, "d": episode_date},
            )
    except Exception as exc:  # a lost note only makes the next tick run them again
        log.warning("shared_stage_runs not written: %s", type(exc).__name__)


def includes_primary(due: list[Due]) -> Due | None:
    return next((d for d in due if d.listener.id == PRIMARY), None)
