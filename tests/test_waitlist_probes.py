"""EAR-55 tester probes: cases tests/test_waitlist.py leaves out.

The real morning run (``run._main``) skipping a listener made by activation; slots ignoring an
explicit ``add-listener`` listener and an admin with no listener; script and quotes escaped on the
waitlist and admin pages; an invite link reused; an invite link and a sign-in link spent at
once on two connections making one listener (EI-4, EI-6); and /admin's bounded waitlist (the
first 200 shown, everyone waiting counted, "showing the first 200" only when more wait).
"""

from __future__ import annotations

import datetime as dt
import re
import threading
from pathlib import Path

import pytest
from sqlalchemy import Connection, Engine, text

from earbrief import accounts
from earbrief import run as run_command
from earbrief.listeners import PRIMARY, create
from earbrief.llm import OfflineLLMClient
from earbrief.mailer import FakeMailer
from earbrief.tts import FakeTTSClient
from earbrief.worker import PipelineResult
from test_accounts import EMAIL, T0, Clock, Site, count
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_audio_cleanup import _TestEngine
from test_waitlist import ADMIN, make_site, seed_topics

DAY = dt.date(2026, 12, 2)


@pytest.fixture
def site(conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock) -> Site:
    seed_topics(conn)
    return make_site(conn, tmp_path, mail, clock)


def _invite(conn: Connection, email: str = EMAIL) -> str:
    accounts.join_waitlist(conn, email, [], now=T0)
    [invite] = accounts.invite_next(conn, 1, cap=100, now=T0)
    return invite.token


@pytest.mark.anyio
async def test_the_real_morning_run_skips_an_activated_listener_and_runs_the_primary(
    conn: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = _invite(conn)
    accounts.consume_link(conn, token, now=T0)
    new_listener = conn.execute(
        text("SELECT listener_id FROM users WHERE email = :e"), {"e": EMAIL}
    ).scalar_one()
    friend = create(conn, "friend").id
    ran: list[object] = []

    async def pipeline(*_: object, **kwargs: object) -> PipelineResult:
        ran.append(kwargs.get("listener_id"))
        return PipelineResult(episode_date=DAY)

    ready = run_command.Preflight(OfflineLLMClient({}), FakeTTSClient(), [])
    monkeypatch.setenv("AUDIO_DIR", str(tmp_path))
    monkeypatch.setattr(run_command, "create_engine", lambda *_a, **_k: _TestEngine(conn))
    monkeypatch.setattr(run_command, "preflight", lambda: ready)
    monkeypatch.setattr(run_command, "run_pipeline", pipeline)
    monkeypatch.setattr(run_command, "sessionize_best_effort", lambda _e: None)
    monkeypatch.setattr(run_command, "profile_update_best_effort", lambda _e: None)
    monkeypatch.setattr(run_command, "write_run_best_effort", lambda _e, _r: None)
    assert await run_command._main(DAY) == 0
    assert ran[0] == PRIMARY and friend in ran and new_listener not in ran


def test_slots_ignore_an_add_listener_listener_and_an_admin_without_one(
    conn: Connection,
) -> None:
    create(conn, "no-user-one")
    create(conn, "no-user-two")
    accounts.add_user(conn, "boss@x.test", status="active", is_admin=True, now=T0)
    s = accounts.slots(conn, cap=2, now=T0)
    assert (s.active, s.invited, s.free) == (0, 0, 2)
    accounts.join_waitlist(conn, "w@x.test", [], now=T0)
    assert len(accounts.invite_next(conn, 5, cap=2, now=T0)) == 1  # only one waiting


def test_script_and_quotes_are_escaped_on_the_waitlist_and_admin_pages(
    site: Site, conn: Connection
) -> None:
    evil = "<script>alert('x')</script>\"q\"@x.test"
    bad = site.client.post("/waitlist", data={"email": "<script>bad</script> x"})
    assert bad.status_code == 400 and "<script>bad" not in bad.text
    ok = site.client.post("/waitlist", data={"email": evil})
    assert ok.status_code == 200 and "<script>alert" not in ok.text
    assert count(conn, "users") == 1
    page = site.client.get("/admin", params={"t": ADMIN}).text
    assert "<script>alert" not in page and "&lt;script&gt;alert(" in page
    assert '"q"@x.test' not in page


def test_an_invite_link_works_once(site: Site, conn: Connection) -> None:
    token = _invite(conn)
    before = count(conn, "listeners")
    first = site.client.post("/signin/confirm", data={"t": token}, follow_redirects=False)
    assert first.status_code == 303
    site.client.cookies.clear()
    again = site.client.post("/signin/confirm", data={"t": token}, follow_redirects=False)
    assert again.status_code == 400 and "earbrief_session" not in again.cookies
    assert count(conn, "listeners") == before + 1


def test_an_invite_link_and_a_signin_link_spent_at_once_make_one_listener(engine: Engine) -> None:
    email = "race-activate-ear55@x.test"
    with engine.begin() as setup:
        before = setup.execute(text("SELECT coalesce(max(id), 0) FROM listeners")).scalar_one()
        invite_token = _invite(setup, email)
        signin_token = accounts.request_signin(setup, email, now=T0)
        assert signin_token is not None
    results: list[int | None] = []
    try:
        first = engine.connect()
        tx = first.begin()
        results.append(accounts.consume_link(first, invite_token, now=T0))

        def second() -> None:
            with engine.begin() as other:
                results.append(accounts.consume_link(other, signin_token, now=T0))

        thread = threading.Thread(target=second)
        thread.start()
        thread.join(timeout=1)
        tx.commit()
        first.close()
        thread.join(timeout=10)
        assert not thread.is_alive()
        assert len(results) == 2 and results[0] is not None
        with engine.connect() as check:
            user = check.execute(
                text("SELECT status, listener_id FROM users WHERE email = :e"), {"e": email}
            ).one()
            assert user.status == "active" and user.listener_id is not None
            made = (
                check.execute(text("SELECT id FROM listeners WHERE id > :b"), {"b": before})
                .scalars()
                .all()
            )
            assert made == [user.listener_id]
    finally:
        with engine.begin() as clean:
            for sql in (
                "DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE email = :e)",
                "DELETE FROM signin_links WHERE user_id IN (SELECT id FROM users WHERE email = :e)",
                "DELETE FROM users WHERE email = :e",
                "DELETE FROM profile WHERE listener_id > :b",
                "DELETE FROM listeners WHERE id > :b",
            ):
                clean.execute(text(sql), {"e": email, "b": before})


# ── Round 2: /admin's waitlist is bounded (brief "Changes", fix round 1) ─────

_SHOWN_EMAIL = r"w\d{4}@x\.test"


def _bulk_waitlisted(conn: Connection, n: int) -> None:
    """``n`` never-invited waitlisted users, w0000 oldest, one minute apart."""
    conn.execute(
        text("""
            INSERT INTO users (email, status, requested_topics, created_at)
            SELECT 'w' || lpad(i::text, 4, '0') || '@x.test', 'waitlisted', '{}',
                   CAST(:t0 AS timestamptz) - interval '1 day' + i * interval '1 minute'
            FROM generate_series(0, :n - 1) AS i
        """),
        {"t0": T0, "n": n},
    )


def test_admin_shows_the_first_200_and_counts_everyone_waiting(
    site: Site, conn: Connection
) -> None:
    _bulk_waitlisted(conn, 201)
    # A lapsed invite waits too (it comes last); a live invite and an active user do not.
    for email, status, invited in [
        ("lapsed@x.test", "invited", T0 - dt.timedelta(days=15)),
        ("live@x.test", "invited", T0 - dt.timedelta(days=1)),
        ("active@x.test", "active", None),
    ]:
        conn.execute(
            text("""INSERT INTO users (email, status, requested_topics, created_at, invited_at)
                    VALUES (:e, :s, '{}', :c, :i)"""),
            {"e": email, "s": status, "c": T0 - dt.timedelta(days=30), "i": invited},
        )
    page = site.client.get("/admin", params={"t": ADMIN}).text
    assert "Waiting (202)" in page
    assert "showing the first 200" in page
    shown = re.findall(_SHOWN_EMAIL, page)
    assert shown == [f"w{i:04d}@x.test" for i in range(200)]
    assert "w0200@x.test" not in page and "lapsed@x.test" not in page
    assert "live@x.test" not in page and "active@x.test" not in page


def test_admin_says_nothing_about_a_limit_at_exactly_200(site: Site, conn: Connection) -> None:
    _bulk_waitlisted(conn, 200)
    page = site.client.get("/admin", params={"t": ADMIN}).text
    assert "Waiting (200)" in page
    assert "showing the first" not in page
    assert len(re.findall(_SHOWN_EMAIL, page)) == 200


def test_admin_with_no_one_waiting_shows_zero(site: Site) -> None:
    page = site.client.get("/admin", params={"t": ADMIN}).text
    assert "Waiting (0)" in page and "No one is waiting." in page
    assert "showing the first" not in page
