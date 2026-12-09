"""Who the episodes are for (EAR-B11).

Each listener has their own feed token, profile, preference rules, exploration
arms, spend and episodes; every listener's episode is picked from the same
day's shared stories. Listener 1, ``primary``, is the one every row belonged
to before there were listeners, and the default everywhere a ``listener_id``
is taken.
"""

from __future__ import annotations

import re
import zoneinfo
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
    """Every started listener, primary first: the order the daily run makes episodes in.

    A listener made by activation is unstarted (``started_at`` NULL) until onboarding finishes
    (EAR-55, decision 0007), and the run builds nothing for them.
    """
    return [
        Listener(*row)
        for row in conn.execute(
            text("SELECT id, name FROM listeners WHERE started_at IS NOT NULL ORDER BY id")
        ).all()
    ]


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
