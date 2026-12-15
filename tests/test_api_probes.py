"""EAR-B26a, tester's probes: the JSON API beyond the implementer's tests.

Covers: ``DELETE /api/v1/me`` empties every table keyed by the listener or user (the EAR-60b
completeness check, driven through the API) and leaves the other listener whole (EI-4); the primary
listener's user gets 403 ``admin``; a deleted user's Apple ``sub`` is free again and their old web
cookie is dead too; an Apple ``sub`` held by a user who may not sign in is not taken over through a
matching email; an expired identity token and a missing ``sub`` at the route are 401
``invalid_token``; another user's bearer token cannot sign out or delete the first user. Fix
round 1: the web ``/signin`` and ``POST /api/v1/signin-link`` share the per-address and per-client
limits and send the same email, and the schema declares the 401 for a bad bearer.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from earbrief import accounts, listeners
from earbrief.apple import AppleIdentity
from earbrief.web.app import SESSION_COOKIE, SIGNIN_IP_LIMIT
from test_account_deletion import keyed, rows_for
from test_account_deletion import two as two
from test_account_pages import env as env
from test_accounts import LINK, T0, count
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_api import API, EMAIL, NOW, Api, apple_body, listener_user, make_user, user_row
from test_api import site as site
from test_apple import claims, sign

NONCE_BODY = "raw-nonce-value"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ── Deletion through the API ────────────────────────────────────────────────


def test_api_deletion_empties_every_keyed_table_and_keeps_the_other_listener(
    two: Any, conn: Connection
) -> None:
    env, _, _ = two
    tables = keyed(conn)
    keys = {"listener_id": env.me, "user_id": env.me_user}
    other = {"listener_id": env.them, "user_id": env.them_user}
    for table, column in tables.items():
        if table != "raw_items":
            assert rows_for(conn, table, column, keys[column]) > 0, table
    mine = accounts.create_session(conn, env.me_user, kind="api", now=T0)
    theirs = accounts.create_session(conn, env.them_user, kind="api", now=T0)
    web_cookie = env.client.cookies.get(SESSION_COOKIE)
    assert web_cookie

    # The other user deletes their own account: every row of theirs goes, none of ours (EI-4).
    mine_before = {t: rows_for(conn, t, c, keys[c]) for t, c in tables.items()}
    assert env.client.delete(f"{API}/me", headers=bearer(theirs)).status_code == 204
    for table, column in tables.items():
        assert rows_for(conn, table, column, other[column]) == 0, table
        assert rows_for(conn, table, column, keys[column]) == mine_before[table], table
    assert rows_for(conn, "listeners", "id", env.me) == 1
    assert env.client.get(f"{API}/me", headers=bearer(mine)).json()["email"] == EMAIL

    assert env.client.delete(f"{API}/me", headers=bearer(mine)).status_code == 204
    for table, column in tables.items():
        assert rows_for(conn, table, column, keys[column]) == 0, table
    assert rows_for(conn, "listeners", "id", env.me) == 0
    r = env.client.get(f"{API}/me", headers=bearer(mine))
    assert r.status_code == 401 and r.json() == {"error": "unauthenticated"}
    assert r.headers["www-authenticate"] == "Bearer"
    # The web cookie of the deleted user no longer opens a page either.
    env.client.cookies.set(SESSION_COOKIE, web_cookie)
    assert env.client.get("/account", follow_redirects=False).status_code == 404


def test_the_primary_listeners_user_cannot_delete_through_the_api(site: Api) -> None:
    uid = make_user(site.conn, "primary@example.test", listener_id=listeners.PRIMARY)
    r = site.client.delete(f"{API}/me", headers=site.bearer(site.token_for(uid)))
    assert (r.status_code, r.json()) == (403, {"error": "admin"})
    assert user_row(site.conn, uid).status == "active"
    assert count(site.conn, "listeners") >= 1


def test_a_deleted_users_apple_sub_is_free_for_another_user(site: Api) -> None:
    uid, _ = listener_user(site.conn)
    headers = site.bearer(site.token_for(uid))
    linked = site.client.post(f"{API}/me/apple", json=apple_body(), headers=headers)
    assert linked.status_code == 204
    assert site.client.delete(f"{API}/me", headers=headers).status_code == 204
    assert user_row(site.conn, uid).apple_sub is None
    # The same Apple identity no longer signs anyone in...
    r = site.client.post(f"{API}/session/apple", json=apple_body())
    assert (r.status_code, r.json()) == (403, {"error": "not_invited"})
    # ...and a new user can link it.
    new, _ = listener_user(site.conn, "new@example.test", "nova")
    r = site.client.post(
        f"{API}/me/apple", json=apple_body(), headers=site.bearer(site.token_for(new))
    )
    assert r.status_code == 204
    assert user_row(site.conn, new).apple_sub == "001234.abcd"


# ── apple_signin edge cases ─────────────────────────────────────────────────


def test_a_sub_held_by_a_waitlisted_user_is_not_taken_over_by_a_matching_email(
    conn: Connection,
) -> None:
    held = make_user(conn, "held@example.test", status="waitlisted")
    conn.execute(text("UPDATE users SET apple_sub = 'sub-x' WHERE id = :u"), {"u": held})
    target = make_user(conn, EMAIL)
    before = conn.execute(text("SELECT id, status, apple_sub FROM users ORDER BY id")).all()
    who = AppleIdentity(sub="sub-x", email=EMAIL, email_verified=True, private_relay=False)
    try:
        accounts.apple_signin(conn, who, now=NOW)
    except (accounts.NotInvited, accounts.AppleConflict):
        pass
    else:
        raise AssertionError("a sub held by another user signed in someone else")
    assert conn.execute(text("SELECT id, status, apple_sub FROM users ORDER BY id")).all() == before
    assert user_row(conn, target).apple_sub is None


def test_a_linked_but_waitlisted_sub_is_not_invited(conn: Connection) -> None:
    uid = make_user(conn, status="waitlisted")
    conn.execute(text("UPDATE users SET apple_sub = 'sub-1' WHERE id = :u"), {"u": uid})
    who = AppleIdentity(sub="sub-1", email=None, email_verified=False, private_relay=False)
    try:
        accounts.apple_signin(conn, who, now=NOW)
    except accounts.NotInvited:
        pass
    else:
        raise AssertionError("a waitlisted user signed in with Apple")
    assert user_row(conn, uid).status == "waitlisted"


# ── The Apple route's token checks ──────────────────────────────────────────


def test_an_expired_or_subless_identity_token_is_401_at_the_route(site: Api) -> None:
    make_user(site.conn)
    expired = claims(exp=int(NOW.timestamp()) - 120)
    for payload in (expired, claims(sub=None), claims(iss="https://evil.example")):
        r = site.client.post(
            f"{API}/session/apple", json={"identity_token": sign(payload), "nonce": NONCE_BODY}
        )
        assert (r.status_code, r.json()) == (401, {"error": "invalid_token"})
    assert count(site.conn, "sessions") == 0


def test_a_web_session_issued_from_an_api_link_request_is_a_web_session(site: Api) -> None:
    """The emailed link from /api/v1/signin-link also works on the web page, and the cookie
    it gives is not a bearer token."""
    uid, _ = listener_user(site.conn)
    link = site.link_token()
    r = site.client.post("/signin/confirm", data={"t": link}, follow_redirects=False)
    assert r.status_code in (200, 303)
    cookie = r.cookies.get(SESSION_COOKIE) or site.client.cookies.get(SESSION_COOKIE)
    assert cookie
    r = site.client.get(f"{API}/me", headers=site.bearer(cookie))
    assert r.status_code == 401 and r.json() == {"error": "unauthenticated"}
    assert r.headers["www-authenticate"] == "Bearer"
    assert (
        site.conn.execute(text("SELECT kind FROM sessions WHERE user_id = :u"), {"u": uid}).scalar()
        == "web"
    )


# ── Fix round 1: the web /signin and the API's signin-link share one set of limits ──────────


def _web_signin(site: Api, email: str) -> int:
    return site.client.post("/signin", data={"email": email}).status_code


def _api_signin(site: Api, email: str) -> int:
    return site.client.post(f"{API}/signin-link", json={"email": email}).status_code


def test_the_per_address_limit_is_shared_by_the_web_and_the_api(site: Api) -> None:
    make_user(site.conn)
    codes = [(_web_signin if i % 2 == 0 else _api_signin)(site, EMAIL) for i in range(5)]
    assert codes == [200, 202, 200, 202, 200]
    assert len(site.mail.sent) == 5
    # The address has used its five, whichever door it came through.
    assert _api_signin(site, EMAIL) == 429
    assert _web_signin(site, EMAIL) == 429
    assert len(site.mail.sent) == 5


def test_the_per_client_limit_is_shared_by_the_web_and_the_api(site: Api) -> None:
    codes = [
        (_web_signin if i % 2 == 0 else _api_signin)(site, f"nobody{i}@example.test")
        for i in range(SIGNIN_IP_LIMIT)
    ]
    assert set(codes) <= {200, 202}
    assert _web_signin(site, "fresh-web@example.test") == 429
    assert _api_signin(site, "fresh-api@example.test") == 429


def test_the_web_and_the_api_send_the_same_sign_in_email(site: Api) -> None:
    make_user(site.conn)
    assert _web_signin(site, EMAIL) == 200
    assert _api_signin(site, EMAIL) == 202
    (to_web, subject_web, body_web), (to_api, subject_api, body_api) = site.mail.sent[-2:]
    assert (to_web, subject_web) == (to_api, subject_api)

    def strip(body: str) -> str:
        m = LINK.search(body)
        assert m
        return body.replace(m.group(1), "TOKEN")

    assert strip(body_web) == strip(body_api)


def test_the_schema_declares_the_401_for_a_bad_bearer(site: Api) -> None:
    paths = site.client.get(f"{API}/openapi.json").json()["paths"]
    bearer_only = (("/api/v1/me", "get"), ("/api/v1/me", "delete"), ("/api/v1/session", "delete"))
    for path, method in bearer_only:
        responses = paths[path][method]["responses"]
        assert "404" in responses and "401" in responses, (path, method)
