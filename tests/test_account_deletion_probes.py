"""EAR-60b tester probes: account deletion end to end on committed rows, a form posted twice,
symlinks in the audio directory, and the primary listener's episode when the drain fails.

Complements ``tests/test_account_deletion.py`` (docs/specs/account-deletion.md).
"""

from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path

import pytest
from sqlalchemy import Connection, Engine, text

from earbrief import account, accounts, audio_deletions, listeners
from earbrief.web.app import SESSION_COOKIE
from earbrief.worker import PipelineConfig
from jobs_support import at_et, morning_with_stories
from jobs_support import run_next as run_next
from test_account_deletion import ConnEngine, lay_files, populate, post_delete, rows_for
from test_account_deletion import queue as queue
from test_account_deletion import two as two
from test_account_pages import Env
from test_account_pages import env as env
from test_accounts import T0, count
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_run_concurrency import clean_env as clean_env
from test_run_concurrency import committed as committed
from test_script import DAY as MORNING_DAY


def test_a_delete_form_posted_twice_is_404_the_second_time(two) -> None:
    env, _, _ = two
    old = env.client.cookies.get(SESSION_COOKIE)
    assert post_delete(env).status_code == 200
    env.client.cookies.clear()
    env.client.cookies.set(SESSION_COOKIE, old)
    r = post_delete(env)
    assert r.status_code == 404
    # Nothing of the other listener went with the replay.
    assert rows_for(env.conn, "listeners", "id", env.them) == 1
    assert rows_for(env.conn, "episodes", "listener_id", env.them) == 1


def test_deleting_twice_in_the_service_is_refused_and_changes_nothing(two) -> None:
    env, _, _ = two
    account.delete_account(env.conn, env.me_user, now=T0)
    spend = env.conn.execute(text("SELECT tokens FROM retired_spend")).scalars().all()
    with pytest.raises(account.CannotDelete):
        account.delete_account(env.conn, env.me_user, now=T0)
    assert env.conn.execute(text("SELECT tokens FROM retired_spend")).scalars().all() == spend


def test_drain_unlinks_symlinks_and_never_follows_them(conn: Connection, tmp_path: Path) -> None:
    audio = tmp_path / "audio"
    outside = tmp_path / "outside"
    (outside / "dir").mkdir(parents=True)
    (outside / "dir" / "precious.mp3").write_bytes(b"keep")
    (outside / "file.mp3").write_bytes(b"keep")
    (audio / "episodes").mkdir(parents=True)
    (audio / "segments").mkdir()
    (audio / "episodes" / "4001.mp3").symlink_to(outside / "file.mp3")
    (audio / "segments" / "4001").symlink_to(outside / "dir", target_is_directory=True)
    conn.execute(text("INSERT INTO audio_deletions (episode_id) VALUES (4001)"))

    assert audio_deletions.drain(ConnEngine(conn), audio) == 1  # type: ignore[arg-type]

    assert not (audio / "episodes" / "4001.mp3").is_symlink()
    assert not (audio / "segments" / "4001").is_symlink()
    assert (outside / "file.mp3").read_bytes() == b"keep"
    assert (outside / "dir" / "precious.mp3").read_bytes() == b"keep"
    assert count(conn, "audio_deletions") == 0


def test_drain_with_no_files_on_disk_counts_them_removed(conn: Connection, tmp_path: Path) -> None:
    conn.execute(text("INSERT INTO audio_deletions (episode_id) VALUES (4101), (4102)"))
    assert audio_deletions.drain(ConnEngine(conn), tmp_path / "missing") == 2  # type: ignore[arg-type]
    assert count(conn, "audio_deletions") == 0


@pytest.mark.anyio
async def test_a_committed_deletion_then_one_tick_removes_the_files(
    engine: Engine, queue: None, config: PipelineConfig
) -> None:
    """The real path: delete through the service in its own transaction, then one tick."""
    audio = config.publish.audio_dir
    with engine.begin() as conn:
        mine = listeners.create(conn, "leaving").id
        theirs = listeners.create(conn, "staying").id
        ids = []
        for lid in (mine, theirs):
            ids.append(
                conn.execute(
                    text("""
                        INSERT INTO episodes (listener_id, episode_date, status)
                        VALUES (:l, :d, 'published') RETURNING id
                    """),
                    {"l": lid, "d": MORNING_DAY},
                ).scalar_one()
            )
        owner = accounts.add_user(
            conn, "leaving@example.test", status="active", listener_id=mine, now=T0
        )
    lay_files(audio, ids)
    try:
        with engine.begin() as conn:
            account.delete_account(conn, owner, now=T0)
        assert await run_next(engine, config, now=at_et(5, 0)) == 0
        assert not (audio / "episodes" / f"{ids[0]}.mp3").exists()
        assert not (audio / "segments" / str(ids[0])).exists()
        assert (audio / "episodes" / f"{ids[1]}.mp3").exists()
        assert (audio / "segments" / str(ids[1]) / "0.mp3").exists()
        assert (audio / "cache" / "keep.bin").exists()
        with engine.connect() as conn:
            assert count(conn, "audio_deletions") == 0
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": owner})


@pytest.mark.anyio
async def test_a_failing_drain_still_publishes_the_primary_listeners_episode(
    engine: Engine,
    queue: None,
    config: PipelineConfig,
    ffmpeg: None,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken(*_: object) -> int:
        raise RuntimeError("boom")

    monkeypatch.setattr(audio_deletions, "drain", broken)
    with caplog.at_level(logging.WARNING):
        await morning_with_stories(engine, config, monkeypatch)
    with engine.connect() as conn:
        status = conn.execute(
            text("SELECT status FROM episodes WHERE listener_id = 1 AND episode_date = :d"),
            {"d": MORNING_DAY},
        ).scalar_one()
    assert status == "published"
    assert "audio deletion skipped" in caplog.text


def test_a_second_listeners_session_cannot_delete_the_first(env: Env, new_source) -> None:
    """EI-4: the delete acts on the session user's listener only."""
    populate(env, new_source, env.me, env.me_user, dt.date(2026, 11, 6))
    env.login("them")
    assert post_delete(env).status_code == 200
    assert rows_for(env.conn, "listeners", "id", env.me) == 1
    assert rows_for(env.conn, "episodes", "listener_id", env.me) == 1
    assert rows_for(env.conn, "listeners", "id", env.them) == 0


def test_the_deletes_refuse_a_user_whose_listener_went_while_it_waited(two) -> None:
    """Fix round 1, item 2: a second request that passed the first check before the first
    deletion committed reaches ``_delete_rows`` with the listener already gone. It must refuse
    there, after ``FOR UPDATE``, and change nothing."""
    env, _, _ = two
    account.delete_account(env.conn, env.me_user, now=T0)
    before = env.conn.execute(
        text("SELECT status, email, listener_id FROM users WHERE id = :u"), {"u": env.me_user}
    ).one()
    with pytest.raises(account.CannotDelete) as refused:
        account._delete_rows(env.conn, env.me_user)
    assert refused.value.reason == "admin"
    after = env.conn.execute(
        text("SELECT status, email, listener_id FROM users WHERE id = :u"), {"u": env.me_user}
    ).one()
    assert after == before


def test_the_deletes_refuse_the_primary_listeners_user(env: Env) -> None:
    owner = accounts.add_user(
        env.conn, "owner@example.test", status="active", listener_id=listeners.PRIMARY, now=T0
    )
    with pytest.raises(account.CannotDelete):
        account._delete_rows(env.conn, owner)
    assert rows_for(env.conn, "listeners", "id", listeners.PRIMARY) == 1
