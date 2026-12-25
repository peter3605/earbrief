"""Who the episodes are for (EAR-B11).

Each listener has their own feed token, profile, preference rules, exploration
arms, spend and episodes; every listener's episode is picked from the same
day's shared stories. Listener 1, ``primary``, is the one every row belonged
to before there were listeners, and the default everywhere a ``listener_id``
is taken.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import zoneinfo
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Connection, text

#: The listener every pre-EAR-B11 row belongs to, and the default listener.
PRIMARY = 1

#: What ``listeners.name`` accepts (the table's CHECK says the same).
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")


@dataclass(frozen=True)
class Listener:
    id: int
    name: str


class ListenerError(ValueError):
    """A listener name that is malformed, taken or unknown."""


def check_name(name: str) -> str:
    if not NAME.fullmatch(name):
        raise ListenerError(
            f"listener name {name!r} must be 1-40 lowercase letters, digits, '-' or '_'"
        )
    return name


def create(conn: Connection, name: str) -> Listener:
    """Add a listener. Raises :class:`ListenerError` when the name is taken."""
    row = conn.execute(
        text("""
            INSERT INTO listeners (name) VALUES (:name)
            ON CONFLICT (name) DO NOTHING
            RETURNING id, name
        """),
        {"name": check_name(name)},
    ).one_or_none()
    if row is None:
        raise ListenerError(f"there is already a listener named {name!r}")
    return Listener(*row)


def all_listeners(conn: Connection) -> list[Listener]:
    """Every started listener, in id order (primary first). A run builds them in
    :func:`build_order`.

    A listener made by activation is unstarted (``started_at`` NULL) until onboarding finishes
    (EAR-55, decision 0007), and the run builds nothing for them.
    """
    return [
        Listener(*row)
        for row in conn.execute(
            text("SELECT id, name FROM listeners WHERE started_at IS NOT NULL ORDER BY id")
        ).all()
    ]


def build_order(conn: Connection, items: Sequence[tuple[Listener, dt.date]]) -> list[Listener]:
    """The order a run builds these listeners in, each with the date being built for them.

    The global spend cap can stop a morning part-way, so whoever has waited longest goes first
    (EAR-B39, decision 0028): after the primary, by the date of their last episode published
    before the date being built (else the UTC date they started), then by a hash of the date and
    their id, which rotates ties daily. Episodes from that date on are ignored, so a rerun keeps
    the order (EI-6). One query for everyone.
    """
    rows = conn.execute(
        text("""
            SELECT w.id, COALESCE(
                (SELECT max(e.episode_date) FROM episodes e
                 WHERE e.listener_id = w.id AND e.status = 'published'
                   AND e.episode_date < w.day),
                (l.started_at AT TIME ZONE 'UTC')::date
            ) AS since
            FROM unnest(CAST(:ids AS bigint[]), CAST(:days AS date[])) AS w(id, day)
            JOIN listeners l ON l.id = w.id
        """),
        {"ids": [who.id for who, _ in items], "days": [day for _, day in items]},
    ).all()
    since = {row.id: row.since for row in rows}

    def place(item: tuple[Listener, dt.date]) -> tuple[bool, dt.date, bytes, int]:
        who, day = item
        tie = hashlib.sha256(f"{day.isoformat()}:{who.id}".encode()).digest()
        # A row gone or unstarted since the list was read has waited for nothing.
        return who.id != PRIMARY, since.get(who.id) or day, tie, who.id

    return [who for who, _ in sorted(items, key=place)]


def by_name(conn: Connection, name: str) -> Listener:
    row = conn.execute(
        text("SELECT id, name FROM listeners WHERE name = :name"), {"name": name}
    ).one_or_none()
    if row is None:
        raise ListenerError(f"no listener named {name!r}")
    return Listener(*row)


# ── Time zones (EAR-B32a, docs/specs/time-zone-delivery.md) ─────────────────

#: A listener's zone until they choose one: the primary's, so no schedule changes.
DEFAULT_TIME_ZONE = "America/New_York"


_AREA_CITY = re.compile(r"[A-Z][A-Za-z_]+(/[A-Za-z0-9_+-]+)+")


def _zone_names() -> tuple[str, ...]:
    """``Area/City`` names from the image's tz database, plus ``UTC``; legacy aliases left out."""
    return tuple(
        sorted(
            name
            for name in zoneinfo.available_timezones()
            if name == "UTC"
            or (_AREA_CITY.fullmatch(name) and not name.startswith(("Etc/", "US/")))
        )
    )


#: Every zone a listener may choose, sorted.
TIME_ZONES: tuple[str, ...] = _zone_names()
_TIME_ZONE_SET = frozenset(TIME_ZONES)


def valid_time_zone(name: str) -> bool:
    return name in _TIME_ZONE_SET


def set_time_zone(conn: Connection, listener_id: int, name: str) -> None:
    """Save the listener's own zone (EI-4). Raises ``ValueError`` for a name not in the list."""
    if not valid_time_zone(name):
        raise ValueError(f"unknown time zone {name!r}")
    conn.execute(
        text("UPDATE listeners SET time_zone = :zone WHERE id = :id"),
        {"zone": name, "id": listener_id},
    )


def listener_time_zone(conn: Connection, listener_id: int) -> zoneinfo.ZoneInfo:
    name = conn.execute(
        text("SELECT time_zone FROM listeners WHERE id = :id"), {"id": listener_id}
    ).scalar_one_or_none()
    return zoneinfo.ZoneInfo(name or DEFAULT_TIME_ZONE)
