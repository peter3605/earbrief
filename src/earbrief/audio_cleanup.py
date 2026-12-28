"""Remove audio no feed or resume needs, so the box's disk stops growing (EAR-65).

Every listener adds an episode file a day and a directory of segment audio, and
nothing removed either; the voice cache grew by one file per spoken text. Three
things are removed from ``AUDIO_DIR``, nothing else
(``docs/specs/audio-cleanup.md``):

- ``episodes/<id>.mp3`` of a published episode outside its listener's latest
  ``FEED_LIMIT``, chosen with the feed's own query so an episode the feed lists
  is never touched;
- ``segments/<id>/`` of an episode dated before the run's date minus
  ``SEGMENT_KEEP_DAYS``, unless it is ``rendered``: a resume from ``scripted``
  rebuilds them from ``cache/`` with no TTS call, but a ``rendered`` episode
  resumes at publish, which skips TTS and needs its segment files (EI-6);
- ``cache/<key>.mp3``, and the ``.partial`` a killed write leaves, unused for more
  than ``CACHE_KEEP_DAYS``, unless a ``scripted`` or ``rendered`` episode needs
  the key (EAR-B40, decision 0029). ``cleanup_cache`` is its own step, so neither
  it nor the two above can stop the other.

Selection (``select``) only returns paths; ``remove`` deletes them. For episodes
and segments both work from database ids, so a name that is not an episode id with a row is never
selected (EI-4: no listener's file is inferred from a name). A removed path is
no longer there to select, so a second run removes nothing (EI-6). Off unless
``AUDIO_CLEANUP`` is set (EI-11).
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import re
import shutil
import stat
from dataclasses import astuple, dataclass, field
from pathlib import Path

from sqlalchemy import Connection, text

from earbrief.listeners import all_listeners
from earbrief.tts import CACHE_KEY, TTSConfig
from earbrief.web.app import _PUBLISHED, FEED_LIMIT

log = logging.getLogger(__name__)

#: Segment audio older than this many days before the run's date is removed.
SEGMENT_KEEP_DAYS = 7
#: A voiced text unused for longer than this is removed (decision 0029). The privacy page says
#: "within 8 days", this plus the day between two runs.
CACHE_KEEP_DAYS = 7

_CACHE_NAME = re.compile(rf"({CACHE_KEY.pattern})\.mp3|\.({CACHE_KEY.pattern})\.mp3\.partial")

#: Every listener's: the cache is shared, and nothing read here is shown to anyone.
_UNFINISHED_SEGMENTS = text("""
    SELECT s.kind, s.script_text, e.episode_date FROM segments s
    JOIN episodes e ON e.id = s.episode_id
    WHERE e.status IN ('scripted', 'rendered')
""")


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
    cache_files: int = 0

    def __add__(self, other: Removed) -> Removed:
        return Removed(*(a + b for a, b in zip(astuple(self), astuple(other), strict=True)))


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


def _unused_size(path: Path, before: float) -> int | None:
    """The size of a regular file (never a symlink) last used before ``before``, else None."""
    info = path.lstat()
    return info.st_size if stat.S_ISREG(info.st_mode) and info.st_mtime < before else None


def cleanup_cache(conn: Connection, audio_dir: Path, now: dt.datetime) -> Removed:
    """Remove the voiced texts nothing has used for ``CACHE_KEEP_DAYS`` before ``now``.

    Raises, having removed nothing, when the keys to keep cannot be worked out. The age is read
    again just before each unlink, so a file used since it was selected stays.
    """
    cache = audio_dir / "cache"
    if cache.is_symlink() or not cache.is_dir():
        return Removed()
    before = (now - dt.timedelta(days=CACHE_KEEP_DAYS)).timestamp()
    old: list[tuple[str, Path]] = []
    failed = 0
    for path in sorted(cache.iterdir()):
        match = _CACHE_NAME.fullmatch(path.name)
        if match is None:
            continue
        try:
            if _unused_size(path, before) is not None:
                old.append((match[1] or match[2], path))
        except FileNotFoundError:
            continue
        except OSError as exc:
            failed += 1
            log.warning("audio cleanup: cannot read a cache file: %s", type(exc).__name__)
    if not old:
        return Removed(failed=failed)

    needed = TTSConfig.from_env().segment_cache_keys(conn.execute(_UNFINISHED_SEGMENTS))
    freed = files = 0
    for key, path in old:
        if key in needed:
            continue
        try:
            size = _unused_size(path, before)
            if size is None:
                continue
            path.unlink()
        except FileNotFoundError:
            continue
        except OSError as exc:
            failed += 1
            log.warning("audio cleanup: cannot remove a cache file: %s", type(exc).__name__)
            continue
        files += 1
        freed += size
    return Removed(bytes_freed=freed, failed=failed, cache_files=files)


def log_summary(removed: Removed) -> None:
    log.info(
        "audio cleanup: removed %d episode files, %d segment directories and %d cache files, "
        "freed %d bytes, %d failed",
        removed.episode_files,
        removed.segment_dirs,
        removed.cache_files,
        removed.bytes_freed,
        removed.failed,
    )
