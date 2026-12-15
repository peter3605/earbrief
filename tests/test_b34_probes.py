"""EAR-B34, tester's probes: concurrent first Apple sign-in, key-fetch logging.

Covers: the unique constraint ``apple_signin`` matches by name really is the one on
``users.apple_sub``; a unique violation on some other index, or any other integrity error, is not
swallowed as a lost race; two first sign-ins at once make one listener, not two; the real
``default_fetch`` (through a stubbed ``httpx.get``, no network) logs one warning for a non-JSON body
and for a status error, with no key material, token or nonce in the log.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import IntegrityError

from earbrief import accounts, apple
from test_api import (
    NOW,
    RACE_EMAILS,
    _blocked_signin,
    identity,
    make_user,
    user_row,
)
from test_api import committed_users as committed_users
from test_apple import NONCE, Clock, Fetch, reason, sign

# ── Only the unique violation on apple_sub is caught ────────────────────────


def test_the_matched_constraint_is_the_one_on_users_apple_sub(conn: Connection) -> None:
    row = conn.execute(
        text("""
            SELECT c.contype, a.attname FROM pg_constraint c
            JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
            WHERE c.conname = :n AND c.conrelid = 'users'::regclass
        """),
        {"n": accounts._APPLE_SUB_UNIQUE},
    ).all()
    assert [(r.contype, r.attname) for r in row] == [("u", "apple_sub")]


def test_a_unique_violation_on_another_index_is_raised_not_taken_for_a_race(
    conn: Connection,
) -> None:
    conn.execute(text("CREATE UNIQUE INDEX b34_probe_lower_sub ON users (lower(apple_sub))"))
    holder = make_user(conn, "holder@example.test")
    conn.execute(text("UPDATE users SET apple_sub = 'SUB-Y' WHERE id = :u"), {"u": holder})
    target = make_user(conn)
    with pytest.raises(IntegrityError) as raised:
        accounts.apple_signin(conn, identity(sub="sub-y"), now=NOW)
    assert raised.value.orig.diag.constraint_name == "b34_probe_lower_sub"  # type: ignore[union-attr]
    assert user_row(conn, target).apple_sub is None  # the savepoint was undone, the outer is usable


def test_a_check_violation_on_the_write_is_raised(conn: Connection) -> None:
    conn.execute(
        text("ALTER TABLE users ADD CONSTRAINT b34_probe_check CHECK (apple_sub <> 'bad-sub')")
    )
    uid = make_user(conn)
    with pytest.raises(IntegrityError):
        accounts.apple_signin(conn, identity(sub="bad-sub"), now=NOW)
    assert user_row(conn, uid).apple_sub is None


# ── Two first sign-ins at once make one listener ────────────────────────────


def test_two_first_sign_ins_at_once_make_one_listener(
    engine: Engine, committed_users: None
) -> None:
    with engine.begin() as tx:
        uid = make_user(tx, RACE_EMAILS[0], status="invited")
        before = tx.execute(text("SELECT count(*) FROM listeners")).scalar_one()
    who = identity(sub="race-sub-2", email=RACE_EMAILS[0])
    first = engine.connect()
    second = None
    try:
        assert accounts.apple_signin(first, who, now=NOW) == uid
        second, _, future = _blocked_signin(engine, who)
        first.commit()
        assert future.result(timeout=20) == uid
        second.commit()
    finally:
        first.close()
        if second is not None:
            second.close()
    with engine.connect() as check:
        after = check.execute(text("SELECT count(*) FROM listeners")).scalar_one()
        row = user_row(check, uid)
    assert (row.status, row.apple_sub) == ("active", "race-sub-2")
    assert row.listener_id is not None
    assert after == before + 1


# ── The real fetch: non-JSON and a status error, through a stubbed httpx.get ──


@pytest.mark.parametrize(
    ("response", "cause"),
    [
        (httpx.Response(200, text="<html>not json</html>"), "JSONDecodeError"),
        (httpx.Response(503, text="busy"), "HTTPStatusError (HTTP 503)"),
    ],
)
def test_the_real_fetch_logs_one_warning_for_a_bad_reply(
    response: httpx.Response,
    cause: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fake_get(url: str, **kw: Any) -> httpx.Response:
        response.request = httpx.Request("GET", url)
        return response

    monkeypatch.setattr(apple.httpx, "get", fake_get)
    token = sign()
    keys = apple.AppleKeys(clock=Clock())
    with caplog.at_level(logging.DEBUG):
        assert reason(token, keys=keys) == "keys"
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1 and cause in warnings[0].getMessage()
    assert token not in caplog.text and NONCE not in caplog.text


def test_a_bad_key_in_the_document_logs_no_key_material(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secretish = "b34-key-material-should-not-be-logged"
    keys = apple.AppleKeys(
        Fetch({"keys": [{"kid": "k", "kty": "RSA", "n": secretish}]}), clock=Clock()
    )
    with caplog.at_level(logging.DEBUG):
        assert reason(sign(), keys=keys) == "keys"
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert secretish not in caplog.text
