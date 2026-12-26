"""Remove a deleted account's audio, from the queue the web app fills (EAR-60b).

The web container mounts the audio read-only, so ``account.delete_account`` only queues the
episode ids in ``audio_deletions``. :func:`drain` runs in the worker's containers: at the start of
each ``jobs run-next`` tick and as its own step at the end of every morning run, whether or not
``AUDIO_CLEANUP`` is set (``docs/specs/account-deletion.md``, decision 0013).

It touches only ``episodes/<id>.mp3`` and ``segments/<id>/`` for an id in the queue, and
``cache/<key>.mp3`` for a key in ``cache_deletions`` that no remaining segment has, never another
name (EI-4; EAR-B40, decision 0029). The two queues are drained in turn, each in its own
transaction, so neither can stop the other. A missing file counts as removed; a path that cannot
be removed leaves its row for the next run. Best effort: nothing here raises, and an empty queue
changes nothing (EI-11). This is the only removal that does not need an ``episodes`` row.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from sqlalchemy import Engine, text

from earbrief.tts import CACHE_KEY, TTSConfig

log = logging.getLogger(__name__)

LOCK_TIMEOUT = "5s"


def _remove(audio_dir: Path, episode_id: int) -> bool:
    """Remove one episode's files; True when none is left."""
    try:
        (audio_dir / "episodes" / f"{episode_id}.mp3").unlink(missing_ok=True)
        segments = audio_dir / "segments" / str(episode_id)
        if segments.is_symlink() or segments.is_file():
            segments.unlink()
        elif segments.exists():
            shutil.rmtree(segments)
    except OSError as exc:
        log.warning("audio deletion: cannot remove files of episode %d: %s", episode_id, exc)
        return False
    return True


def _remove_clip(audio_dir: Path, key: str) -> bool:
    """Remove one voiced text; True when its row can go."""
    if not CACHE_KEY.fullmatch(key):  # never a path; keeping the row would only retry it for ever
        return True
    try:
        (audio_dir / "cache" / f"{key}.mp3").unlink(missing_ok=True)
    except OSError as exc:
        log.warning("audio deletion: cannot remove a cache file: %s", type(exc).__name__)
        return False
    return True


def _drain_cache(engine: Engine, audio_dir: Path) -> None:
    """Remove the queued cache files no remaining segment needs, and their rows. Never raises."""
    try:
        with engine.begin() as conn:
            conn.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"))
            keys = list(
                conn.execute(text("SELECT cache_key FROM cache_deletions ORDER BY 1")).scalars()
            )
            if not keys:
                return
            # Every listener's: a text someone else still has is theirs to keep. Streamed, and
            # only queued keys kept, because segments has no retention and the box is small.
            config = TTSConfig.from_env()
            queued = set(keys)
            rows = conn.execute(
                text("""
                    SELECT s.kind, s.script_text, e.episode_date FROM segments s
                    JOIN episodes e ON e.id = s.episode_id
                """),
                execution_options={"yield_per": 1000},
            )
            held = {
                key
                for kind, script, date in rows
                if (key := config.segment_cache_key(kind, script, date)) in queued
            }
            done = [k for k in keys if k in held or _remove_clip(audio_dir, k)]
            if done:
                conn.execute(
                    text("DELETE FROM cache_deletions WHERE cache_key = ANY(:keys)"), {"keys": done}
                )
    except Exception as exc:  # no failure here is worth a tick or the morning run
        log.warning("audio deletion skipped for the voice cache: %s", type(exc).__name__)
        return
    log.info("audio deletion: %d of %d queued cache keys cleared", len(done), len(keys))


def drain(engine: Engine, audio_dir: Path) -> int:
    """Remove the queued files and their rows; returns how many episodes were cleared.

    Never raises: any failure is one logged line and the rows stay queued.
    """
    cleared = _drain_episodes(engine, audio_dir)
    _drain_cache(engine, audio_dir)
    return cleared


def _drain_episodes(engine: Engine, audio_dir: Path) -> int:
    try:
        with engine.begin() as conn:
            conn.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"))
            ids = list(
                conn.execute(text("SELECT episode_id FROM audio_deletions ORDER BY 1")).scalars()
            )
            done = [i for i in ids if _remove(audio_dir, i)]
            if done:
                conn.execute(
                    text("DELETE FROM audio_deletions WHERE episode_id = ANY(:ids)"), {"ids": done}
                )
    except Exception as exc:  # no failure here is worth a tick or the morning run
        log.warning("audio deletion skipped: %s", type(exc).__name__)
        return 0
    if ids:
        log.info("audio deletion: %d of %d queued episodes removed", len(done), len(ids))
    return len(done)
