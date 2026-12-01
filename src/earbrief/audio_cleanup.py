"""Remove audio no feed or resume needs, so the box's disk stops growing (EAR-65).

Every listener adds an episode file a day and a directory of segment audio, and
nothing removed either. Two things are removed from ``AUDIO_DIR``, nothing else
(``docs/specs/audio-cleanup.md``):

- ``episodes/<id>.mp3`` of a published episode outside its listener's latest
  ``FEED_LIMIT``, chosen with the feed's own query so an episode the feed lists
  is never touched;
- ``segments/<id>/`` of an episode dated before the run's date minus
  ``SEGMENT_KEEP_DAYS``, unless it is ``rendered``: a resume from ``scripted``
  rebuilds them from ``cache/`` with no TTS call, but a ``rendered`` episode
  resumes at publish, which skips TTS and needs its segment files (EI-6).

Selection (``select``) only returns paths; ``remove`` deletes them. Both work
from database ids, so a name that is not an episode id with a row is never
selected (EI-4: no listener's file is inferred from a name). A removed path is
no longer there to select, so a second run removes nothing (EI-6). Off unless
``AUDIO_CLEANUP`` is set (EI-11).
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import Connection, text

from earbrief.listeners import all_listeners
from earbrief.web.app import _PUBLISHED, FEED_LIMIT

log = logging.getLogger(__name__)

#: Segment audio older than this many days before the run's date is removed.
SEGMENT_KEEP_DAYS = 7


def enabled() -> bool:
    return (os.environ.get("AUDIO_CLEANUP") or "").strip().lower() in {"1", "true"}


@dataclass
class Selection:
    episode_files: list[Path] = field(default_factory=list)
    segment_dirs: list[Path] = field(default_factory=list)


@dataclass(frozen=True)
class Removed:
    episode_files: int = 0
    segment_dirs: int = 0
    bytes_freed: int = 0
    failed: int = 0


def _size(path: Path) -> int:
    if path.is_dir():
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return path.stat().st_size


def select(conn: Connection, audio_dir: Path, day: dt.date) -> Selection:
    """The files to remove for the run of ``day``; deletes nothing."""
    selection = Selection()
    for listener in all_listeners(conn):
        kept = {
            row.id
            for row in conn.execute(_PUBLISHED, {"listener": listener.id, "limit": FEED_LIMIT})
        }
        published = conn.execute(
            text("""
                SELECT id FROM episodes
                WHERE listener_id = :listener AND status = 'published'
                ORDER BY id
            """),
            {"listener": listener.id},
        ).scalars()
        for episode_id in published:
            path = audio_dir / "episodes" / f"{episode_id}.mp3"
            if episode_id not in kept and path.is_file() and not path.is_symlink():
                selection.episode_files.append(path)

    cutoff = day - dt.timedelta(days=SEGMENT_KEEP_DAYS)
    old = conn.execute(
        text(
            "SELECT id FROM episodes"
            " WHERE episode_date < :cutoff AND status <> 'rendered' ORDER BY id"
        ),
        {"cutoff": cutoff},
    ).scalars()
    for episode_id in old:
        path = audio_dir / "segments" / str(episode_id)
        if path.is_dir() and not path.is_symlink():
            selection.segment_dirs.append(path)
    return selection


def remove(selection: Selection) -> Removed:
    """Delete what ``select`` returned, skipping (and counting) a path that cannot go."""
    freed = files = dirs = failed = 0
    for path in selection.episode_files:
        try:
            size = _size(path)
            path.unlink()
        except OSError as exc:
            failed += 1
            log.warning("audio cleanup: cannot remove %s: %s", path.name, exc)
            continue
        files += 1
        freed += size
    for path in selection.segment_dirs:
        try:
            size = _size(path)
            shutil.rmtree(path)
        except OSError as exc:
            failed += 1
            log.warning("audio cleanup: cannot remove %s: %s", path.name, exc)
            continue
        dirs += 1
        freed += size
    return Removed(files, dirs, freed, failed)


def cleanup(conn: Connection, audio_dir: Path, day: dt.date) -> Removed:
    return remove(select(conn, audio_dir, day))


def log_summary(removed: Removed) -> None:
    log.info(
        "audio cleanup: removed %d episode files and %d segment directories, "
        "freed %d bytes, %d failed",
        removed.episode_files,
        removed.segment_dirs,
        removed.bytes_freed,
        removed.failed,
    )
