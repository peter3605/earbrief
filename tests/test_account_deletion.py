"""EAR-60b: account deletion (docs/specs/account-deletion.md, decision 0013).

Covers: migration 0027 over existing rows; completeness (every table with a ``listener_id`` or
``user_id`` column, found from ``information_schema``, is emptied for the deleted listener and
untouched for another); the day's global spend unchanged; the refusals (admin, primary, build lock
held elsewhere, lock released after success and failure); the pages (confirmation, 400, 409, 404s,
cookie, ``no-store``, old session, feed token and audio 404, foreign ``Origin``, the link); the
audio queue (a ``run-next`` tick and the morning run's step with ``AUDIO_CLEANUP`` unset, a path
that cannot go stays queued, other listeners' files and ``cache/`` untouched); and the log line
(EI-8).
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import logging
import os
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, Engine, text

from earbrief import account, accounts, audio_deletions, feed_tokens, jobs, listeners, preferences
from earbrief import run as run_command
from earbrief.guards import SpendConfig, global_spent_cents
from earbrief.web.app import SESSION_COOKIE
from earbrief.worker import PipelineConfig
from jobs_support import at_et, morning_with_stories
from jobs_support import run_next as run_next
from test_account_pages import GOOD, OTHER, Env, episode_for
from test_account_pages import env as env
from test_accounts import EMAIL, T0, count, user
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_run_concurrency import clean_env as clean_env
from test_run_concurrency import committed as committed
from test_script import Items
from test_web_layout import test_page_structure as check_structure

ROOT = Path(__file__).resolve().parent.parent
DAY = dt.date(2026, 11, 6)
SPEND = SpendConfig()


def keyed(conn: Connection) -> dict[str, str]:
    """Every table with a ``listener_id`` or ``user_id`` column, and which one."""
    rows = conn.execute(
        text("""
            SELECT table_name, column_name FROM information_schema.columns
            WHERE table_schema = 'public' AND column_name IN ('listener_id', 'user_id')
              AND table_name <> 'users'
        """)
    ).all()
    return {r.table_name: r.column_name for r in rows}


def populate(env: Env, new_source, listener: int, owner: int, day: dt.date = DAY) -> int:
    """One row for the listener in every table that has their key, plus segments, a rating and a
    listen event. Returns the episode id."""
    conn = env.conn
    eid = episode_for(env, listener, day.isoformat())
    seg = conn.execute(
        text("""
            INSERT INTO segments (episode_id, position, kind, script_text)
            VALUES (:e, 0, 'open', 'text') RETURNING id
        """),
        {"e": eid},
    ).scalar_one()
    conn.execute(
        text("INSERT INTO segment_ratings (segment_id, rating) VALUES (:s, 1)"), {"s": seg}
    )
    conn.execute(
        text("""
            INSERT INTO listen_events (request_id, episode_id, segment_id, event)
            VALUES (gen_random_uuid(), :e, :s, 'start')
        """),
        {"e": eid, "s": seg},
    )
    conn.execute(
        text("""
            INSERT INTO app_listen_events (listener_id, episode_id, chapter_index, segment_id, kind,
                                           position_ms, client_event_id, occurred_at, received_at)
            VALUES (:l, :e, 0, :s, 'start', 0, gen_random_uuid(), now(), now())
        """),
        {"l": listener, "e": eid, "s": seg},
    )
    preferences.store(conn, "less sport", [], episode_id=eid, listener_id=listener)
    conn.execute(
        text("INSERT INTO bandit_arms (listener_id, topic) VALUES (:l, 'sport')"), {"l": listener}
    )
    item = Items(conn, new_source(f"S{listener}")).add()
    story = conn.execute(
        text("""
            INSERT INTO stories (canonical_item_id, first_seen_at, last_seen_at, max_trust,
                                 embedding)
            SELECT id, now(), now(), 0.9, embedding FROM items WHERE id = :i RETURNING id
        """),
        {"i": item},
    ).scalar_one()
    conn.execute(
        text("""
            INSERT INTO candidate_outcomes (listener_id, episode_date, story_id, outcome)
            VALUES (:l, :d, :s, 'picked')
        """),
        {"l": listener, "d": day, "s": story},
    )
    conn.execute(
        text("""
            INSERT INTO daily_spend (listener_id, episode_date, tokens, tts_characters)
            VALUES (:l, :d, 1000, 500)
        """),
        {"l": listener, "d": day},
    )
    conn.execute(
        text("""
            INSERT INTO pipeline_runs (listener_id, episode_date, started_at, finished_at,
                                       outcome, tokens, tts_characters)
            VALUES (:l, :d, now(), now(), 'published', 1000, 500)
        """),
        {"l": listener, "d": day},
    )
    feed_tokens.rotate(conn, None, T0, listener_id=listener)
    conn.execute(
        text("INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, 'world')"),
        {"l": listener},
    )
    conn.execute(
        text("INSERT INTO jobs (listener_id, kind) VALUES (:l, 'first_episode')"), {"l": listener}
    )
    conn.execute(
        text("""
            INSERT INTO topic_changes (listener_id, topic_key, change, changed_at, rated_at_change)
            VALUES (:l, 'world', 'added', now(), 0)
        """),
        {"l": listener},
    )
    conn.execute(
        text("""
            INSERT INTO signin_links (token_hash, user_id, purpose, expires_at)
            VALUES (decode(md5(CAST(:u AS text)), 'hex'), :u, 'signin', now() + interval '1 hour')
        """),
        {"u": owner},
    )
    accounts.create_session(conn, owner, now=T0)
    return eid


def rows_for(conn: Connection, table: str, column: str, key: int) -> int:
    return conn.execute(
        text(f"SELECT count(*) FROM {table} WHERE {column} = :k"), {"k": key}
    ).scalar_one()


@pytest.fixture
def two(env: Env, new_source) -> tuple[Env, int, int]:
    mine = populate(env, new_source, env.me, env.me_user)
    theirs = populate(env, new_source, env.them, env.them_user, DAY + dt.timedelta(days=1))
    return env, mine, theirs


def post_delete(env: Env, confirm: str | None = "delete", **kw):
    data = {} if confirm is None else {"confirm": confirm}
    return env.client.post("/account/delete", data=data, follow_redirects=False, **kw)


# ── Migration 0027 ─────────────────────────────────────────────────────────


def test_migration_0027_upgrades_and_downgrades_over_existing_rows(conn: Connection) -> None:
    spec = importlib.util.spec_from_file_location(
        "migration_0027", ROOT / "migrations/versions/0027_account_deletion.py"
    )
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    conn.execute(
        text("INSERT INTO retired_spend (episode_date, tokens) VALUES (:d, 5)"), {"d": DAY}
    )
    conn.execute(text("INSERT INTO audio_deletions (episode_id) VALUES (7)"))
    listener = listeners.create(conn, "m").id

    def tables() -> int:
        return conn.execute(
            text(
                "SELECT count(*) FROM pg_tables "
                "WHERE tablename IN ('retired_spend', 'audio_deletions')"
            )
        ).scalar_one()

    before = count(conn, "listeners")
    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert tables() == 0
        migration.upgrade()
    assert tables() == 2
    assert count(conn, "listeners") == before
    assert rows_for(conn, "listeners", "id", listener) == 1
    # Neither table has a listener or user column (EI-4: nothing to leak).
    assert not {"retired_spend", "audio_deletions"} & set(keyed(conn))


# ── Completeness ───────────────────────────────────────────────────────────


def test_every_row_keyed_by_the_listener_or_user_is_deleted(two, conn: Connection) -> None:
    env, _, _ = two
    tables = keyed(conn)
    # A table added later fails here until deletion (and this test's setup) handles it.
    assert set(tables) == {
        "app_listen_events", "bandit_arms", "candidate_outcomes", "daily_spend", "episodes",
        "feed_tokens", "jobs", "listener_topics", "pipeline_runs", "preferences", "profile",
        "raw_items", "sessions", "signin_links", "topic_changes",
    }  # fmt: skip
    keys = {"listener_id": env.me, "user_id": env.me_user}
    other = {"listener_id": env.them, "user_id": env.them_user}
    raw_before = count(conn, "raw_items")
    kept = {t: rows_for(conn, t, c, other[c]) for t, c in tables.items()}
    for table, column in tables.items():
        if table != "raw_items":
            assert rows_for(conn, table, column, keys[column]) > 0, table
    for table in ("segments", "segment_ratings", "listen_events"):
        assert count(conn, table) >= 2

    account.delete_account(conn, env.me_user, now=T0)

    for table, column in tables.items():
        assert rows_for(conn, table, column, keys[column]) == 0, table
        assert rows_for(conn, table, column, other[column]) == kept[table], table
    assert count(conn, "raw_items") == raw_before  # EI-7
    assert rows_for(conn, "listeners", "id", env.me) == 0
    # The other listener's segments, ratings and listen events remain; ours are gone.
    for table, expected in (("segments", 1), ("segment_ratings", 1), ("listen_events", 1)):
        assert conn.execute(
            text(
                f"SELECT count(*) FROM {table} t WHERE "
                f"{'episode_id' if table != 'segment_ratings' else 'segment_id'} IN "
                + ("(SELECT id FROM episodes)" if table != "segment_ratings"
                   else "(SELECT id FROM segments)")
            )
        ).scalar_one() == expected, table  # fmt: skip
    row = conn.execute(
        text("SELECT status, email, listener_id, requested_topics FROM users WHERE id = :u"),
        {"u": env.me_user},
    ).one()
    assert row.status == "deleted" and row.listener_id is None and row.requested_topics == []
    assert row.email != EMAIL and row.email.endswith("@deleted.invalid")
    assert len(row.email.removeprefix("deleted-").removesuffix("@deleted.invalid")) == 32
    # Their other user, and their listener, are untouched.
    assert (
        conn.execute(
            text("SELECT listener_id FROM users WHERE id = :u"), {"u": env.them_user}
        ).scalar_one()
        == env.them
    )
    # The real address can sign up again.
    user(conn, EMAIL, listener_id=None)


# ── Spend ──────────────────────────────────────────────────────────────────


def test_the_days_global_spend_is_the_same_after_a_deletion(two, conn: Connection) -> None:
    env, _, _ = two
    before = global_spent_cents(conn, episode_date=DAY, config=SPEND)
    assert before > 0
    runs_before = conn.execute(text("SELECT sum(tokens) FROM pipeline_runs")).scalar_one()

    account.delete_account(conn, env.me_user, now=T0)

    assert global_spent_cents(conn, episode_date=DAY, config=SPEND) == before
    assert conn.execute(
        text("SELECT tokens, tts_characters FROM retired_spend WHERE episode_date = :d"), {"d": DAY}
    ).one() == (1000, 500)
    # pipeline_runs holds the same usage and is not counted again, or kept.
    assert conn.execute(text("SELECT sum(tokens) FROM pipeline_runs")).scalar_one() == (
        runs_before - 1000
    )
    # A second deletion on the same date adds to the row.
    account.delete_account(conn, env.them_user, now=T0)
    assert global_spent_cents(conn, episode_date=DAY, config=SPEND) == before
    assert global_spent_cents(conn, episode_date=DAY + dt.timedelta(days=1), config=SPEND) > 0


# ── Refusals ───────────────────────────────────────────────────────────────


def hold_lock(engine: Engine):
    holder = jobs.try_acquire(engine)
    assert holder is not None
    return holder


def test_the_admin_and_the_primary_listener_cannot_be_deleted(conn: Connection, env: Env) -> None:
    admin = user(
        conn, "admin@example.test", is_admin=True, listener_id=listeners.create(conn, "boss").id
    )
    primary = user(conn, "owner@example.test", listener_id=listeners.PRIMARY)
    before = count(conn, "episodes"), count(conn, "listeners")
    for who in (admin, primary):
        with pytest.raises(account.CannotDelete) as refused:
            account.delete_account(conn, who, now=T0)
        assert refused.value.reason == "admin"
    assert (count(conn, "episodes"), count(conn, "listeners")) == before
    assert (
        conn.execute(text("SELECT status FROM users WHERE id = :u"), {"u": admin}).scalar_one()
        == "active"
    )


def test_a_held_build_lock_is_busy_and_nothing_is_deleted(
    two, conn: Connection, engine: Engine
) -> None:
    env, _, _ = two
    holder = hold_lock(engine)
    try:
        with pytest.raises(account.CannotDelete) as refused:
            account.delete_account(conn, env.me_user, now=T0)
        assert refused.value.reason == "busy"
    finally:
        jobs.release(holder)
    assert rows_for(conn, "episodes", "listener_id", env.me) == 1
    assert count(conn, "audio_deletions") == 0 and count(conn, "retired_spend") == 0


def lock_free(engine: Engine) -> bool:
    other = jobs.try_acquire(engine)
    if other is None:
        return False
    jobs.release(other)
    return True


def test_the_lock_is_held_until_the_transaction_ends_and_free_after_a_rollback(
    two, conn: Connection, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    env, _, _ = two

    # The lock is transaction-scoped: from a second connection it is taken while the deleting
    # transaction is open, even after a failure, and free once the transaction ends.
    def broken(*_: object) -> tuple[int, int]:
        raise RuntimeError("boom")

    monkeypatch.setattr(account, "_delete_rows", broken)
    with pytest.raises(RuntimeError):
        account.delete_account(conn, env.me_user, now=T0)
    assert not lock_free(engine)
    assert rows_for(conn, "episodes", "listener_id", env.me) == 1
    monkeypatch.undo()

    account.delete_account(conn, env.me_user, now=T0)
    assert not lock_free(engine)  # deleted but not yet committed: still no build may start

    conn.rollback()
    assert lock_free(engine)


def test_the_lock_is_free_after_the_deleting_transaction_commits(
    engine: Engine, queue: None
) -> None:
    with engine.begin() as setup:
        listener = listeners.create(setup, "leaver").id
        user = setup.execute(
            text(
                "INSERT INTO users (email, listener_id, status, created_at) "
                "VALUES ('leaver@example.com', :l, 'active', now()) RETURNING id"
            ),
            {"l": listener},
        ).scalar_one()
    with engine.begin() as tx:
        account.delete_account(tx, user, now=T0)
        assert not lock_free(engine)
    assert lock_free(engine)
    with engine.begin() as check:
        status = check.execute(
            text("SELECT status FROM users WHERE id = :u"), {"u": user}
        ).scalar_one()
        check.execute(text("DELETE FROM users WHERE id = :u"), {"u": user})  # leave no row behind
    assert status == "deleted"


def test_deleting_an_already_deleted_user_is_refused_and_changes_nothing(
    two, conn: Connection
) -> None:
    env, _, _ = two
    account.delete_account(conn, env.me_user, now=T0)
    before = conn.execute(
        text("SELECT status, email, listener_id FROM users WHERE id = :u"), {"u": env.me_user}
    ).one()
    retired = count(conn, "retired_spend")
    queued_ids = count(conn, "audio_deletions")

    with pytest.raises(account.CannotDelete) as refused:
        account.delete_account(conn, env.me_user, now=T0)

    assert refused.value.reason == "admin"
    after = conn.execute(
        text("SELECT status, email, listener_id FROM users WHERE id = :u"), {"u": env.me_user}
    ).one()
    assert after == before and before.listener_id is None
    assert count(conn, "retired_spend") == retired
    assert count(conn, "audio_deletions") == queued_ids


# ── Pages ──────────────────────────────────────────────────────────────────


def test_the_delete_page_says_what_goes_and_has_the_form(env: Env) -> None:
    r = env.client.get("/account/delete")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert "cannot be undone" in r.text and 'href="/privacy"' in r.text
    assert 'name="confirm"' in r.text and "Type delete to confirm" in r.text
    assert "button--danger" in r.text and "Delete my account" in r.text
    check_structure({"account_delete": r.text}, "account_delete")


def test_the_account_page_links_to_it_for_a_listener(env: Env) -> None:
    assert 'href="/account/delete"' in env.client.get("/account/settings").text


def test_a_missing_or_wrong_confirmation_is_400_and_deletes_nothing(env: Env) -> None:
    for confirm in (None, "", "yes", "deleted", "del"):
        r = post_delete(env, confirm)
        assert r.status_code == 400, confirm
        assert 'role="alert"' in r.text
        check_structure({"account_delete": r.text}, "account_delete")
    assert rows_for(env.conn, "listeners", "id", env.me) == 1
    assert env.client.get("/account").status_code == 200


def test_success_clears_the_cookie_shows_no_data_and_everything_of_theirs_is_404(
    two, caplog: pytest.LogCaptureFixture
) -> None:
    env, mine, _ = two
    old = env.client.cookies.get(SESSION_COOKIE)
    token = feed_tokens.rotate(env.conn, None, T0, listener_id=env.me).token
    audio = env.audio.audio_dir / "episodes" / f"{mine}.mp3"
    assert audio.exists()
    assert env.client.get("/feed.xml", params={"t": token}).status_code == 200

    r = post_delete(env, " Delete ")

    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert "Your account is deleted." in r.text and 'href="/"' in r.text
    for private in (EMAIL, token, str(mine)):
        assert private not in r.text
    assert SESSION_COOKIE in r.headers["set-cookie"] and "Max-Age=0" in r.headers["set-cookie"]
    check_structure({"account_delete": r.text}, "account_delete")
    env.client.cookies.clear()
    env.client.cookies.set(SESSION_COOKIE, old)
    assert env.client.get("/account").status_code == 404
    assert env.client.get("/feed.xml", params={"t": token}).status_code == 404
    assert env.client.get(f"/listen/{mine}", params={"t": token}).status_code == 404
    assert env.client.get(f"/audio/{mine}.mp3").status_code == 404
    assert env.client.get(f"/feedback?e={mine}&t={token}").status_code == 404
    env.login("them")
    assert env.client.get("/account").status_code == 200  # nobody else is affected
    # The file is still on the box: the worker removes it, web cannot.
    assert audio.exists()


def test_a_foreign_origin_is_403_and_deletes_nothing(env: Env) -> None:
    assert post_delete(env, headers={"Origin": "https://evil.example.test"}).status_code == 403
    assert rows_for(env.conn, "listeners", "id", env.me) == 1
    assert post_delete(env, headers={"Origin": GOOD}).status_code == 200


def test_the_page_is_404_without_a_session_and_303_for_an_unstarted_listener(env: Env) -> None:
    env.client.cookies.clear()
    assert env.client.get("/account/delete").status_code == 404
    assert post_delete(env).status_code == 404
    env.login()
    env.conn.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": env.me})
    for r in (env.client.get("/account/delete", follow_redirects=False), post_delete(env)):
        assert r.status_code == 303 and r.headers["location"] == "/onboarding/topics"
    assert rows_for(env.conn, "listeners", "id", env.me) == 1


def test_the_admin_gets_404_and_no_link(env: Env) -> None:
    env.conn.execute(text("UPDATE users SET is_admin = true WHERE id = :u"), {"u": env.me_user})
    assert 'href="/account/delete"' not in env.client.get("/account").text
    settings = env.client.get("/account/settings")
    assert settings.status_code == 200 and 'href="/account/delete"' not in settings.text
    assert env.client.get("/account/delete").status_code == 404
    assert post_delete(env).status_code == 404
    assert rows_for(env.conn, "listeners", "id", env.me) == 1


def test_the_primary_listeners_user_gets_404_too(env: Env) -> None:
    env.conn.execute(text("UPDATE users SET listener_id = NULL WHERE id = :u"), {"u": env.me_user})
    owner = user(env.conn, "owner@example.test", listener_id=listeners.PRIMARY)
    env.conn.execute(text("UPDATE listeners SET started_at = now() WHERE id = 1"))
    env.client.cookies.set(SESSION_COOKIE, accounts.create_session(env.conn, owner, now=T0))
    assert 'href="/account/delete"' not in env.client.get("/account").text
    settings = env.client.get("/account/settings")
    assert settings.status_code == 200 and 'href="/account/delete"' not in settings.text
    assert env.client.get("/account/delete").status_code == 404
    assert post_delete(env).status_code == 404


def test_a_held_build_lock_is_409_with_the_message_and_nothing_is_deleted(
    env: Env, engine: Engine
) -> None:
    holder = hold_lock(engine)
    try:
        r = post_delete(env)
    finally:
        jobs.release(holder)
    assert r.status_code == 409 and 'role="alert"' in r.text
    assert "We're making episodes right now. Try again in an hour." in r.text.replace("&#39;", "'")
    assert rows_for(env.conn, "listeners", "id", env.me) == 1
    assert post_delete(env).status_code == 200


# ── The log line (EI-8) ────────────────────────────────────────────────────


def test_the_log_line_has_no_email_or_token(two, caplog: pytest.LogCaptureFixture) -> None:
    env, _, _ = two
    token = feed_tokens.rotate(env.conn, None, T0, listener_id=env.me).token
    with caplog.at_level(logging.DEBUG):
        r = post_delete(env)
    assert r.status_code == 200
    lines = [r.getMessage() for r in caplog.records if "account deleted" in r.getMessage()]
    assert lines == [f"account deleted: user {env.me_user}, listener-{env.me}, 1 episodes"]
    log = "\n".join(r.getMessage() for r in caplog.records)
    for secret in (EMAIL, OTHER, token, "feed.xml", "deleted.invalid"):
        assert secret not in log


# ── The audio queue ────────────────────────────────────────────────────────


class ConnEngine:
    """An engine whose transactions are the test's rolled-back connection."""

    def __init__(self, conn: Connection) -> None:
        self.conn = conn

    def begin(self):
        from contextlib import contextmanager

        @contextmanager
        def cm():
            yield self.conn

        return cm()


def lay_files(audio: Path, ids: list[int]) -> None:
    for i in ids:
        (audio / "episodes").mkdir(parents=True, exist_ok=True)
        (audio / "episodes" / f"{i}.mp3").write_bytes(b"ID3")
        (audio / "segments" / str(i)).mkdir(parents=True, exist_ok=True)
        (audio / "segments" / str(i) / "0.mp3").write_bytes(b"x")
    (audio / "cache").mkdir(exist_ok=True)
    (audio / "cache" / "keep.bin").write_bytes(b"c")


def test_drain_removes_only_the_queued_ids_files(conn: Connection, tmp_path: Path) -> None:
    lay_files(tmp_path, [1001, 1002])
    conn.execute(text("INSERT INTO audio_deletions (episode_id) VALUES (1001), (1003)"))

    assert audio_deletions.drain(ConnEngine(conn), tmp_path) == 2  # type: ignore[arg-type]

    assert not (tmp_path / "episodes" / "1001.mp3").exists()
    assert not (tmp_path / "segments" / "1001").exists()
    assert (tmp_path / "episodes" / "1002.mp3").exists()
    assert (tmp_path / "segments" / "1002" / "0.mp3").exists()
    assert (tmp_path / "cache" / "keep.bin").exists()
    assert count(conn, "audio_deletions") == 0
    assert audio_deletions.drain(ConnEngine(conn), tmp_path) == 0  # type: ignore[arg-type]


@pytest.mark.skipif(os.geteuid() == 0, reason="root can remove anything")
def test_a_path_that_cannot_be_removed_stays_queued(conn: Connection, tmp_path: Path) -> None:
    lay_files(tmp_path, [2001, 2002])
    conn.execute(text("INSERT INTO audio_deletions (episode_id) VALUES (2001), (2002)"))
    locked = tmp_path / "segments" / "2001"
    locked.chmod(0o500)  # its file cannot be unlinked
    try:
        assert audio_deletions.drain(ConnEngine(conn), tmp_path) == 1  # type: ignore[arg-type]
        assert conn.execute(text("SELECT episode_id FROM audio_deletions")).scalars().all() == [
            2001
        ]
        assert not (tmp_path / "episodes" / "2002.mp3").exists()
    finally:
        locked.chmod(0o700)
    assert audio_deletions.drain(ConnEngine(conn), tmp_path) == 1  # type: ignore[arg-type]
    assert count(conn, "audio_deletions") == 0


def test_a_database_error_is_logged_and_never_raised(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    class Broken:
        def begin(self):
            raise RuntimeError("down")

    with caplog.at_level(logging.WARNING):
        assert audio_deletions.drain(Broken(), tmp_path) == 0  # type: ignore[arg-type]
        run_command.audio_deletions_best_effort(Broken(), tmp_path)  # type: ignore[arg-type]
    assert "audio deletion skipped" in caplog.text


def test_deleting_an_account_queues_its_episodes_and_the_morning_step_removes_the_files(
    two, conn: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    env, mine, theirs = two
    monkeypatch.delenv("AUDIO_CLEANUP", raising=False)
    audio = env.audio.audio_dir
    lay_files(audio, [mine, theirs])

    account.delete_account(conn, env.me_user, now=T0)
    assert conn.execute(text("SELECT episode_id FROM audio_deletions")).scalars().all() == [mine]

    run_command.audio_deletions_best_effort(ConnEngine(conn), audio)  # type: ignore[arg-type]

    assert not (audio / "episodes" / f"{mine}.mp3").exists()
    assert not (audio / "segments" / str(mine)).exists()
    assert (audio / "episodes" / f"{theirs}.mp3").exists()
    assert (audio / "segments" / str(theirs)).exists()
    assert (audio / "cache" / "keep.bin").exists()
    assert count(conn, "audio_deletions") == 0


# ── The jobs tick and the morning run ──────────────────────────────────────


@pytest.fixture
def queue(engine: Engine, committed: None) -> None:
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE audio_deletions, retired_spend"))
    yield
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE audio_deletions, retired_spend"))


def queued(engine: Engine) -> list[int]:
    with engine.connect() as conn:
        return list(
            conn.execute(text("SELECT episode_id FROM audio_deletions ORDER BY 1")).scalars()
        )


def enqueue(engine: Engine, *ids: int) -> None:
    with engine.begin() as conn:
        for i in ids:
            conn.execute(text("INSERT INTO audio_deletions (episode_id) VALUES (:i)"), {"i": i})


@pytest.mark.anyio
async def test_a_run_next_tick_removes_the_files_even_inside_the_morning_window(
    engine: Engine, queue: None, config: PipelineConfig
) -> None:
    audio = config.publish.audio_dir
    lay_files(audio, [3001, 3002])
    enqueue(engine, 3001)

    # 05:00 ET is inside the quiet window: the tick does no job but still drains.
    assert await run_next(engine, config, now=at_et(5, 0)) == 0

    assert queued(engine) == []
    assert not (audio / "episodes" / "3001.mp3").exists()
    assert not (audio / "segments" / "3001").exists()
    assert (audio / "episodes" / "3002.mp3").exists() and (audio / "cache" / "keep.bin").exists()


@pytest.mark.anyio
@pytest.mark.skipif(os.geteuid() == 0, reason="root can remove anything")
async def test_a_tick_still_succeeds_when_a_path_cannot_be_removed(
    engine: Engine, queue: None, config: PipelineConfig
) -> None:
    audio = config.publish.audio_dir
    lay_files(audio, [3101])
    enqueue(engine, 3101)
    locked = audio / "segments" / "3101"
    locked.chmod(0o500)
    try:
        assert await run_next(engine, config) == 0
        assert queued(engine) == [3101]
    finally:
        locked.chmod(0o700)
    assert await run_next(engine, config) == 0
    assert queued(engine) == []


@pytest.mark.anyio
async def test_the_morning_run_drains_the_queue_with_audio_cleanup_unset(
    engine: Engine,
    queue: None,
    config: PipelineConfig,
    ffmpeg: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("AUDIO_CLEANUP", raising=False)
    audio = config.publish.audio_dir
    lay_files(audio, [3201, 3202])
    enqueue(engine, 3201)

    await morning_with_stories(engine, config, monkeypatch)

    assert queued(engine) == []
    assert not (audio / "episodes" / "3201.mp3").exists()
    assert (audio / "episodes" / "3202.mp3").exists() and (audio / "cache" / "keep.bin").exists()


@pytest.mark.anyio
async def test_a_failing_drain_never_changes_the_morning_runs_exit_status(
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
        await morning_with_stories(engine, config, monkeypatch)  # asserts exit status 0
    assert "audio deletion skipped" in caplog.text
