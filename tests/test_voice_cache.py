"""EAR-B40: the voice cache is pruned, and cleared on account deletion (decision 0029).

Covers: a clip unused for over seven days goes and one a TTS hit used stays; the keys of
``scripted`` and ``rendered`` episodes are kept at any age, a dated ``local`` segment's included;
the age read again before the unlink; odd names, symlinks and other directories; neither cleanup
step stopping the other; migration 0033; a deletion queueing keys, not text, and the drain
removing only what no other segment has; unreadable voice settings; and neither half of the drain
stopping the other. The tester's tests at the end go through the morning run's ``_main``, a resume
after a cleanup, a committed deletion with one jobs tick, and the web form.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import logging
import os
import shutil
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, Engine, text

from conftest import NewSource
from earbrief import account, accounts, audio_cleanup, audio_deletions, listeners
from earbrief import run as run_command
from earbrief.audio_cleanup import CACHE_KEEP_DAYS, cleanup_cache
from earbrief.listeners import create
from earbrief.tts import FakeTTSClient, TTSConfig
from earbrief.worker import PipelineConfig
from jobs_support import at_et
from jobs_support import run_next as run_next
from test_account_deletion import post_delete
from test_account_deletion import queue as queue
from test_account_pages import Env
from test_account_pages import env as env
from test_accounts import T0, count
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_audio_cleanup import ConnEngine, _patch_run, episode
from test_run import config as config
from test_run_concurrency import committed as committed
from test_tts import DAY, render, scripted_episode, set_status

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent
NOW = dt.datetime(2026, 12, 24, 10, tzinfo=dt.UTC)
OLD = NOW - dt.timedelta(days=CACHE_KEEP_DAYS, hours=1)
RECENT = NOW - dt.timedelta(days=CACHE_KEEP_DAYS, hours=-1)


@pytest.fixture(autouse=True)
def voice(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TTSConfig:
    """The voice settings web and worker read from the environment."""
    for name in ("TTS_VOICE", "TTS_MODEL", "TTS_SETTINGS", "TTS_BITRATE_KBPS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AUDIO_DIR", str(tmp_path))
    return TTSConfig.from_env()


@pytest.fixture
def ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        pytest.fail("needs ffmpeg")


def age(path: Path, when: dt.datetime) -> None:
    os.utime(path, (when.timestamp(), when.timestamp()), follow_symlinks=False)


def clip(config: TTSConfig, key: str, when: dt.datetime = OLD) -> Path:
    path = config.cache_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"clip")
    age(path, when)
    return path


def segment(
    conn: Connection, episode_id: int, script: str, *, kind: str = "open", position: int = 0
) -> None:
    conn.execute(
        text("""
            INSERT INTO segments (episode_id, position, kind, script_text)
            VALUES (:e, :p, :k, :t)
        """),
        {"e": episode_id, "p": position, "k": kind, "t": script},
    )


def queued(conn: Connection) -> set[str]:
    return set(conn.execute(text("SELECT cache_key FROM cache_deletions")).scalars())


def drain(conn: Connection, audio_dir: Path) -> int:
    return audio_deletions.drain(ConnEngine(conn), audio_dir)  # type: ignore[arg-type]


# ── The cleanup ────────────────────────────────────────────────────────────


async def test_a_clip_the_tts_stage_used_stays_and_an_unused_one_goes(
    conn: Connection, new_source: NewSource, voice: TTSConfig, ffmpeg: None
) -> None:
    episode_id = await scripted_episode(conn, new_source, stories=2)
    await render(conn, voice)
    used = sorted((voice.audio_dir / "cache").glob("*.mp3"))
    assert used
    unused = clip(voice, "a" * 64)
    for path in used:
        age(path, dt.datetime.now(dt.UTC) - dt.timedelta(days=30))
    set_status(conn, episode_id, "scripted")
    client = FakeTTSClient()
    await render(conn, voice, client)  # every segment is a hit
    assert client.requests == []
    set_status(conn, episode_id, "published")  # so nothing is kept for being unfinished

    removed = cleanup_cache(conn, voice.audio_dir, dt.datetime.now(dt.UTC))

    assert removed.cache_files == 1 and removed.bytes_freed == 4
    assert not unused.exists()
    assert all(path.exists() for path in used)


async def test_a_hit_still_voices_when_the_time_cannot_be_set(
    conn: Connection,
    new_source: NewSource,
    voice: TTSConfig,
    ffmpeg: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    episode_id = await scripted_episode(conn, new_source, stories=2)
    first, _ = await render(conn, voice)
    set_status(conn, episode_id, "scripted")

    def refuse(*_: object, **__: object) -> None:
        raise PermissionError("not the owner")

    monkeypatch.setattr(os, "utime", refuse)
    report, client = await render(conn, voice)

    assert client.requests == [] and report.cache_hits == first.segments


@pytest.mark.parametrize("status", ["scripted", "rendered"])
def test_an_unfinished_episodes_clips_are_kept_at_any_age(
    conn: Connection, voice: TTSConfig, status: str
) -> None:
    guest = create(conn, "guest").id
    day = dt.date(2026, 1, 2)
    unfinished = episode(conn, day, listener=guest, status=status)
    done = episode(conn, day, status="published")
    segment(conn, unfinished, "a story")
    segment(conn, unfinished, "the weather", kind="local", position=1)
    segment(conn, done, "old news")
    story = clip(voice, voice.cache_key("a story"), NOW - dt.timedelta(days=400))
    weather = clip(voice, voice.cache_key("the weather", day=day))
    # The same words undated, or on another day, are not what the episode needs.
    undated = clip(voice, voice.cache_key("the weather"))
    finished = clip(voice, voice.cache_key("old news"))

    removed = cleanup_cache(conn, voice.audio_dir, NOW)

    assert story.exists() and weather.exists()
    assert not undated.exists() and not finished.exists()
    assert removed.cache_files == 2


def test_only_old_keys_and_partials_go_and_a_second_run_removes_nothing(
    conn: Connection, voice: TTSConfig
) -> None:
    root = voice.audio_dir
    old = clip(voice, "a" * 64)
    recent = clip(voice, "b" * 64, RECENT)
    cache = root / "cache"
    (root / "other").mkdir()
    outside = root / "other" / f"{'c' * 64}.mp3"
    stays = [
        recent,
        outside,
        *(
            cache / n
            for n in (
                "keep.bin",
                "abc.mp3",
                f"{'0A' * 32}.mp3",
                f"{'d' * 63}.mp3",
                f"{'d' * 64}.mp3.bak",
                f"{'d' * 64}.mp3.partial",
            )
        ),
    ]
    for path in stays[1:]:
        path.write_bytes(b"x")
        age(path, OLD)
    directory = cache / f"{'e' * 64}.mp3"
    directory.mkdir()
    link = cache / f"{'f' * 64}.mp3"
    link.symlink_to(outside)
    for path in (directory, link):
        age(path, OLD)
    partial = cache / f".{'1' * 64}.mp3.partial"
    partial.write_bytes(b"half")
    age(partial, OLD)

    removed = cleanup_cache(conn, root, NOW)

    assert not old.exists() and not partial.exists()
    assert all(path.exists() for path in stays)
    assert directory.is_dir() and link.is_symlink()
    assert (removed.cache_files, removed.failed) == (2, 0)
    assert cleanup_cache(conn, root, NOW) == audio_cleanup.Removed()


def test_a_clip_used_after_it_was_selected_stays(
    conn: Connection, voice: TTSConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = clip(voice, "a" * 64)
    real = TTSConfig.segment_cache_keys

    def hit_meanwhile(self: TTSConfig, rows):
        age(path, NOW)
        return real(self, rows)

    monkeypatch.setattr(TTSConfig, "segment_cache_keys", hit_meanwhile)

    assert cleanup_cache(conn, voice.audio_dir, NOW).cache_files == 0
    assert path.exists()


def old_segment_dir(conn: Connection, root: Path) -> Path:
    old = episode(conn, NOW.date() - dt.timedelta(days=30), status="published")
    directory = root / "segments" / str(old)
    directory.mkdir(parents=True)
    (directory / "0.mp3").write_bytes(b"seg")
    return directory


def test_unreadable_voice_settings_remove_no_clip_and_the_rest_still_runs(
    conn: Connection,
    voice: TTSConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    path = clip(voice, "a" * 64)
    directory = old_segment_dir(conn, voice.audio_dir)
    monkeypatch.setenv("AUDIO_CLEANUP", "1")
    monkeypatch.setenv("TTS_SETTINGS", "{not json")

    with caplog.at_level(logging.INFO):
        run_command.audio_cleanup_best_effort(
            ConnEngine(conn),  # type: ignore[arg-type]
            voice.audio_dir,
            NOW.date(),
            now=NOW,
        )

    assert path.exists() and not directory.exists()
    assert "voice cache cleanup skipped: JSONDecodeError" in caplog.text
    assert "1 segment directories and 0 cache files" in caplog.text


def test_a_failing_older_cleanup_still_prunes_the_cache(
    conn: Connection, voice: TTSConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = clip(voice, "a" * 64)

    def boom(*_: object) -> None:
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(audio_cleanup, "select", boom)
    monkeypatch.setenv("AUDIO_CLEANUP", "1")

    run_command.audio_cleanup_best_effort(
        ConnEngine(conn),  # type: ignore[arg-type]
        voice.audio_dir,
        NOW.date(),
        now=NOW,
    )

    assert not path.exists()


def test_the_cache_is_left_alone_with_the_setting_unset(
    conn: Connection, voice: TTSConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = clip(voice, "a" * 64)
    monkeypatch.delenv("AUDIO_CLEANUP", raising=False)

    run_command.audio_cleanup_best_effort(
        ConnEngine(conn),  # type: ignore[arg-type]
        voice.audio_dir,
        NOW.date(),
        now=NOW,
    )

    assert path.exists()


# ── Deletion ───────────────────────────────────────────────────────────────


def test_migration_0033_upgrades_and_downgrades_with_rows(conn: Connection) -> None:
    spec = importlib.util.spec_from_file_location(
        "migration_0033", ROOT / "migrations/versions/0033_cache_deletions.py"
    )
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    conn.execute(text("INSERT INTO cache_deletions (cache_key) VALUES (:k)"), {"k": "a" * 64})
    listeners_before = count(conn, "listeners")

    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert conn.execute(text("SELECT to_regclass('cache_deletions')")).scalar() is None
        migration.upgrade()

    assert count(conn, "cache_deletions") == 0
    assert count(conn, "listeners") == listeners_before


SECRET = "my private story about gardening"


def two_accounts(env: Env, voice: TTSConfig) -> tuple[dict[str, Path], Path]:
    """Mine and theirs, one shared text between them. Returns my clips and theirs."""
    conn = env.conn
    mine = episode(conn, DAY, listener=env.me, status="published")
    theirs = episode(conn, DAY, listener=env.them, status="published")
    segment(conn, mine, SECRET)
    segment(conn, mine, "rain", kind="local", position=1)
    segment(conn, mine, "goodbye", kind="signoff", position=2)
    segment(conn, theirs, "goodbye", kind="signoff")
    clips = {
        "story": clip(voice, voice.cache_key(SECRET), RECENT),
        "local": clip(voice, voice.cache_key("rain", day=DAY), RECENT),
        "shared": clip(voice, voice.cache_key("goodbye"), RECENT),
    }
    return clips, clip(voice, "a" * 64, RECENT)


def test_deleting_an_account_removes_its_clips_but_not_a_shared_one(
    env: Env, voice: TTSConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn = env.conn
    monkeypatch.delenv("AUDIO_CLEANUP", raising=False)
    clips, unrelated = two_accounts(env, voice)

    account.delete_account(conn, env.me_user, now=T0)

    assert queued(conn) == {path.stem for path in clips.values()}  # hashes, not text
    run_command.audio_deletions_best_effort(ConnEngine(conn), voice.audio_dir)  # type: ignore[arg-type]
    assert not clips["story"].exists() and not clips["local"].exists()
    assert clips["shared"].exists() and unrelated.exists()
    assert queued(conn) == set()
    before = set(voice.audio_dir.rglob("*"))
    assert drain(conn, voice.audio_dir) == 0
    assert set(voice.audio_dir.rglob("*")) == before


@pytest.mark.skipif(os.geteuid() == 0, reason="root can remove anything")
def test_a_clip_that_cannot_be_removed_stays_queued(
    env: Env, voice: TTSConfig, caplog: pytest.LogCaptureFixture
) -> None:
    conn = env.conn
    clips, _ = two_accounts(env, voice)
    account.delete_account(conn, env.me_user, now=T0)
    cache = voice.audio_dir / "cache"
    cache.chmod(0o500)
    try:
        with caplog.at_level(logging.INFO):
            drain(conn, voice.audio_dir)
        assert queued(conn) == {clips["story"].stem, clips["local"].stem}
    finally:
        cache.chmod(0o700)
    assert SECRET not in caplog.text

    drain(conn, voice.audio_dir)

    assert queued(conn) == set() and not clips["story"].exists()


def test_a_queued_value_that_is_not_a_key_is_never_a_path(
    conn: Connection, voice: TTSConfig
) -> None:
    (voice.audio_dir / "cache").mkdir()
    victim = voice.audio_dir / "victim.mp3"
    victim.write_bytes(b"x")
    conn.execute(text("INSERT INTO cache_deletions (cache_key) VALUES ('../victim')"))

    drain(conn, voice.audio_dir)

    assert victim.exists() and queued(conn) == set()


@pytest.mark.parametrize("settings", ["{not json", "[1]"])
def test_bad_voice_settings_still_delete_the_account_and_log_one_line_without_text(
    env: Env,
    voice: TTSConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    settings: str,
) -> None:
    conn = env.conn
    clips, _ = two_accounts(env, voice)
    monkeypatch.setenv("TTS_SETTINGS", settings)

    with caplog.at_level(logging.WARNING):
        account.delete_account(conn, env.me_user, now=T0)

    (line,) = [r.getMessage() for r in caplog.records]
    assert "voice cache not queued" in line and "\n" not in line and SECRET not in line
    assert queued(conn) == set() and clips["story"].exists()
    left = conn.execute(
        text("SELECT count(*) FROM episodes WHERE listener_id = :l"), {"l": env.me}
    ).scalar_one()
    assert left == 0


def test_neither_half_of_the_drain_stops_the_other(
    conn: Connection, voice: TTSConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    episodes = voice.audio_dir / "episodes"
    episodes.mkdir()
    (episodes / "5001.mp3").write_bytes(b"x")
    conn.execute(text("INSERT INTO audio_deletions (episode_id) VALUES (5001)"))
    path = clip(voice, "a" * 64)
    conn.execute(text("INSERT INTO cache_deletions (cache_key) VALUES (:k)"), {"k": path.stem})
    monkeypatch.setenv("TTS_SETTINGS", "{not json")

    assert drain(conn, voice.audio_dir) == 1  # the cache half fails

    assert not (episodes / "5001.mp3").exists() and path.exists()
    assert queued(conn) == {path.stem}
    monkeypatch.delenv("TTS_SETTINGS")

    def boom(*_: object) -> bool:
        raise RuntimeError("disk on fire")

    conn.execute(text("INSERT INTO audio_deletions (episode_id) VALUES (5002)"))
    monkeypatch.setattr(audio_deletions, "_remove", boom)

    assert drain(conn, voice.audio_dir) == 0  # the episode half fails

    assert not path.exists() and queued(conn) == set()


# ── Added by the tester ────────────────────────────────────────────────────


async def test_the_morning_run_prunes_by_the_clock_and_a_second_run_changes_nothing(
    conn: Connection, voice: TTSConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``run._main`` for a past date: a clip's age is measured from now, not from that date."""
    now = dt.datetime.now(dt.UTC)
    old = clip(voice, "a" * 64, now - dt.timedelta(days=CACHE_KEEP_DAYS, hours=1))
    recent = clip(voice, "b" * 64, now - dt.timedelta(days=CACHE_KEEP_DAYS, hours=-1))
    _patch_run(monkeypatch, conn, voice.audio_dir)
    monkeypatch.setenv("AUDIO_CLEANUP", "1")

    assert await run_command._main(DAY) == 0
    assert not old.exists() and recent.exists()

    after = set(voice.audio_dir.rglob("*"))
    assert await run_command._main(DAY) == 0
    assert set(voice.audio_dir.rglob("*")) == after


async def test_a_resume_after_a_cleanup_makes_no_new_tts_call(
    conn: Connection, new_source: NewSource, voice: TTSConfig, ffmpeg: None
) -> None:
    """EI-6: every clip of a scripted episode survives, so the resume pays for nothing."""
    episode_id = await scripted_episode(conn, new_source, stories=2)
    segment(conn, episode_id, "rain today", kind="local", position=50)
    first, _ = await render(conn, voice)
    set_status(conn, episode_id, "scripted")
    now = dt.datetime.now(dt.UTC)
    for path in (voice.audio_dir / "cache").glob("*.mp3"):
        age(path, now - dt.timedelta(days=60))

    assert cleanup_cache(conn, voice.audio_dir, now).cache_files == 0
    report, client = await render(conn, voice)

    assert client.requests == [] and report.cache_hits == first.segments


async def test_a_committed_deletion_then_one_tick_removes_the_clips(
    engine: Engine, queue: None, config: PipelineConfig, voice: TTSConfig
) -> None:
    """The real path: two transactions on a real engine, the drain inside a jobs tick."""
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE cache_deletions"))
        mine = listeners.create(conn, "leaving").id
        theirs = listeners.create(conn, "staying").id
        for listener in (mine, theirs):
            made = episode(conn, DAY, listener=listener, status="published")
            segment(conn, made, "goodbye", kind="signoff")
            segment(conn, made, f"only {listener}", position=1)
        owner = accounts.add_user(
            conn, "leaving@example.test", status="active", listener_id=mine, now=T0
        )
    own = clip(voice, voice.cache_key(f"only {mine}"), RECENT)
    other = clip(voice, voice.cache_key(f"only {theirs}"), RECENT)
    shared = clip(voice, voice.cache_key("goodbye"), RECENT)
    try:
        with engine.begin() as conn:
            account.delete_account(conn, owner, now=T0)
        assert await run_next(engine, config, now=at_et(5, 0)) == 0
        assert not own.exists()
        assert other.exists() and shared.exists()
        with engine.connect() as conn:
            assert count(conn, "cache_deletions") == 0
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": owner})
            conn.execute(text("TRUNCATE cache_deletions"))


def test_the_web_form_deletes_the_account_with_a_bad_bitrate(
    env: Env, voice: TTSConfig, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    two_accounts(env, voice)
    monkeypatch.setenv("TTS_BITRATE_KBPS", "loud")

    with caplog.at_level(logging.WARNING, logger="earbrief.account"):
        assert post_delete(env).status_code == 200

    lines = [r.getMessage() for r in caplog.records if r.name == "earbrief.account"]
    assert lines == ["account deletion: voice cache not queued: ValueError"]
    assert SECRET not in caplog.text
    left = env.conn.execute(
        text("SELECT count(*) FROM listeners WHERE id = :l"), {"l": env.me}
    ).scalar_one()
    assert left == 0


def test_the_drain_unlinks_a_symlinked_clip_and_never_follows_it(
    conn: Connection, voice: TTSConfig
) -> None:
    precious = voice.audio_dir / "precious.mp3"
    precious.write_bytes(b"keep")
    link = voice.cache_path("a" * 64)
    link.parent.mkdir()
    link.symlink_to(precious)
    conn.execute(text("INSERT INTO cache_deletions (cache_key) VALUES (:k)"), {"k": "a" * 64})

    drain(conn, voice.audio_dir)

    assert not link.is_symlink() and precious.read_bytes() == b"keep"
    assert queued(conn) == set()
