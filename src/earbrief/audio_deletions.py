"""Remove a deleted account's audio, from the queue the web app fills (EAR-60b).

The web container mounts the audio read-only, so ``account.delete_account`` only queues the
episode ids in ``audio_deletions``. :func:`drain` runs in the worker's containers: at the start of
each ``jobs run-next`` tick and as its own step at the end of every morning run, whether or not
``AUDIO_CLEANUP`` is set (``docs/specs/account-deletion.md``, decision 0013).

It touches only ``episodes/<id>.mp3`` and ``segments/<id>/`` for an id in the queue, never
``cache/`` and never another name (EI-4). A missing file counts as removed; a path that cannot be
removed leaves its row for the next run. Best effort: nothing here raises, and an empty queue
changes nothing (EI-11). This is the only removal that does not need an ``episodes`` row.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from sqlalchemy import Engine, text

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


def drain(engine: Engine, audio_dir: Path) -> int:
    """Remove the queued episodes' files and their rows; returns how many were cleared.

    Never raises: any failure is one logged line and the rows stay queued.
    """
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
