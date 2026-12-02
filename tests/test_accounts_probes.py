"""EAR-54, tester's additions: a real two-connection race on one link, escaping on the confirm
page, sign-out edge cases, and user input the database cannot store.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import Connection, Engine, text

from earbrief import accounts
from test_accounts import EMAIL, T0, Clock, Site, make_config, user


def test_two_connections_racing_on_one_link_make_at_most_one_session(engine: Engine) -> None:
    email = "race-ear54@x.test"
    with engine.begin() as setup:
        uid = accounts.add_user(setup, email, status="active", now=T0)
        token = accounts.request_signin(setup, email, now=T0)
    assert token
    results: list[int | None] = []
    try:
        first = engine.connect()
        tx = first.begin()
        results.append(accounts.consume_link(first, token, now=T0))

        def loser() -> None:
            with engine.begin() as second:
                won = accounts.consume_link(second, token, now=T0)
                results.append(won)
                if won is not None:
                    accounts.create_session(second, won, now=T0)

        thread = threading.Thread(target=loser)
        thread.start()
        thread.join(timeout=1)
        # The second UPDATE waits on the first's row lock until it commits.
        assert thread.is_alive()
        accounts.create_session(first, uid, now=T0)
        tx.commit()
        first.close()
        thread.join(timeout=10)
        assert not thread.is_alive()
        assert results == [uid, None]
        with engine.connect() as check:
            n = check.execute(
                text("SELECT count(*) FROM sessions WHERE user_id = :u"), {"u": uid}
            ).scalar_one()
        assert n == 1
    finally:
        with engine.begin() as clean:
            clean.execute(text("DELETE FROM sessions WHERE user_id = :u"), {"u": uid})
            clean.execute(text("DELETE FROM signin_links WHERE user_id = :u"), {"u": uid})
            clean.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})


@pytest.fixture
def site(conn: Connection, tmp_path: Path) -> Site:
    from earbrief.mailer import FakeMailer

    mail = FakeMailer()
    return Site(conn, make_config(tmp_path, mail), mail, Clock())


def test_the_confirm_page_escapes_the_token(site: Site) -> None:
    evil = '"><script>alert(1)</script>'
    page = site.client.get("/signin/confirm", params={"t": evil})
    assert page.status_code == 200
    assert "<script>alert(1)" not in page.text
    assert "&lt;script&gt;" in page.text or "&#34;&gt;&lt;script" in page.text


def test_signout_without_a_cookie_and_twice_is_harmless(site: Site, conn: Connection) -> None:
    r = site.client.post("/signout", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, "/")
    user(conn)
    site.sign_in()
    first = site.client.post("/signout", follow_redirects=False)
    assert first.status_code == 303 and "max-age=0" in first.headers["set-cookie"].lower()
    assert conn.execute(text("SELECT count(*) FROM sessions")).scalar_one() == 0
    assert site.client.post("/signout", follow_redirects=False).status_code == 303


def test_a_session_for_one_user_never_shows_another(site: Site, conn: Connection) -> None:
    user(conn)
    user(conn, "other@x.test")
    site.sign_in()
    page = site.client.get("/account")
    assert EMAIL in page.text and "other@x.test" not in page.text


@pytest.mark.parametrize("email", ["a\x00b@x.test", "a@x.test\x00"])
def test_an_email_postgres_cannot_store_is_not_a_server_error(site: Site, email: str) -> None:
    site.client = type(site.client)(
        site.client.app, base_url="https://testserver", raise_server_exceptions=False
    )
    r = site.client.post("/signin", data={"email": email})
    assert r.status_code in (200, 400), r.status_code


# Round 2: the fix makes normalize_email refuse control characters; pin that it is a 400, on both
# the web and the admin path, and that non-ASCII case folding agrees with the database check.

CONTROL_EMAILS = ["a\x00b@x.test", "a@x.test\x00", "a\x01@x.test", "a\x7f@x.test", "a\x1b@x.test"]


@pytest.mark.parametrize("email", CONTROL_EMAILS)
def test_an_email_with_a_control_character_gets_400_and_no_mail(site: Site, email: str) -> None:
    site.client = type(site.client)(
        site.client.app, base_url="https://testserver", raise_server_exceptions=False
    )
    r = site.client.post("/signin", data={"email": email})
    assert r.status_code == 400, r.status_code
    assert site.mail.sent == []


@pytest.mark.parametrize("email", CONTROL_EMAILS)
def test_add_user_refuses_a_control_character_with_exit_2(
    conn: Connection,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    email: str,
) -> None:
    from test_admin import run_add_user, stored_users

    @contextmanager
    def begin() -> Iterator[Connection]:
        with conn.begin_nested():
            yield conn

    assert run_add_user(begin, monkeypatch, email) == 2
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1 and email.strip() not in err
    assert stored_users(conn) == []


@pytest.mark.parametrize("raw", ["ÀDA@X.TEST", "ΑΣ@X.TEST", "İ@X.TEST", "ẞ@X.TEST"])
def test_a_non_ascii_email_normalizes_to_what_the_database_check_accepts(
    conn: Connection, raw: str
) -> None:
    email = accounts.normalize_email(raw)
    assert email is not None
    with conn.begin_nested():
        accounts.add_user(conn, email, status="active", now=T0)
    assert (
        conn.execute(text("SELECT count(*) FROM users WHERE email = :e"), {"e": email}).scalar()
        == 1
    )
