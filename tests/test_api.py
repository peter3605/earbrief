"""EAR-B26a: the JSON API's auth, sessions, ``me`` and deletion (docs/specs/api.md, decision 0016).

Covers: migration 0030 over rows; ``resolve_session``'s kind filter; ``apple_signin`` (a linked sub,
a verified email, an invite, private relay, unverified, waitlisted and unknown with nothing
written, a different sub) and ``link_apple``; every route's replies and error codes through
``TestClient``; the 401 ``unauthenticated`` cases (no header, malformed, unknown, expired, a web
token, a cookie); the
API off with sign-in off and the Apple routes off without ``APPLE_BUNDLE_ID``; an api token not
opening a web page; link tokens; account deletion (listener rows, token dead, busy, admin);
listener isolation (EI-4); logs (EI-8); two first sign-ins at once (lock wait, a sub taken before
the write, a holder who cannot sign in), on committed rows; and the OpenAPI schema and its committed
copy.
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import importlib.util
import json
import logging
import time
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, text

from earbrief import accounts, jobs, listeners
from earbrief.apple import AppleIdentity, AppleKeys
from earbrief.mailer import FakeMailer
from earbrief.web import api, create_app, media
from earbrief.web.app import (
    SESSION_COOKIE,
    get_conn,
    get_now,
    get_transactions,
    get_tx,
)
from test_accounts import LINK, Clock, count, make_config
from test_apple import AUD, NONCE, NOW, OTHER_KEY, Fetch, claims, sign

ROOT = Path(__file__).resolve().parent.parent
EMAIL = "ada@example.test"
API = "/api/v1"


class Api:
    def __init__(self, conn: Connection, tmp_path: Path, **over: Any) -> None:
        self.conn = conn
        self.mail = FakeMailer()
        self.clock = Clock()
        self.clock.now = NOW
        self.config = make_config(tmp_path, self.mail, **over)
        app = create_app(self.config)

        def _conn() -> Iterator[Connection]:
            yield conn

        app.dependency_overrides[get_conn] = _conn
        app.dependency_overrides[get_tx] = _conn
        app.dependency_overrides[get_transactions] = lambda: lambda: nullcontext(conn)
        app.dependency_overrides[get_now] = self.clock
        self.fetch = Fetch()
        app.state.apple_keys = AppleKeys(self.fetch)
        self.client = TestClient(app, base_url="https://testserver")

    def bearer(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def link_token(self, email: str = EMAIL) -> str:
        before = len(self.mail.sent)
        r = self.client.post(f"{API}/signin-link", json={"email": email})
        assert r.status_code == 202 and r.json() == {}
        assert len(self.mail.sent) == before + 1
        return LINK.search(self.mail.sent[-1][2]).group(1)  # type: ignore[union-attr]

    def token_for(self, user_id: int) -> str:
        return accounts.create_session(self.conn, user_id, kind="api", now=NOW)

    def sign_in(self, email: str = EMAIL) -> str:
        r = self.client.post(f"{API}/session", json={"link_token": self.link_token(email)})
        assert r.status_code == 201
        return r.json()["token"]


def make_user(conn: Connection, email: str = EMAIL, status: str = "active", **kw: Any) -> int:
    uid = accounts.add_user(conn, email, status=status, now=NOW, **kw)
    if status == "invited":
        conn.execute(
            text("UPDATE users SET invited_at = :t WHERE id = :u"),
            {"t": NOW - dt.timedelta(hours=1), "u": uid},
        )
    return uid


def listener_user(conn: Connection, email: str = EMAIL, name: str = "ada") -> tuple[int, int]:
    listener = listeners.create(conn, name).id
    return make_user(conn, email, listener_id=listener), listener


def identity(
    sub: str = "sub-1",
    email: str | None = EMAIL,
    verified: bool = True,
    relay: bool = False,
) -> AppleIdentity:
    return AppleIdentity(sub=sub, email=email, email_verified=verified, private_relay=relay)


def apple_body(**over: Any) -> dict[str, str]:
    payload = claims(**over.pop("claims", {}))
    return {"identity_token": sign(payload, **over), "nonce": NONCE}


def user_row(conn: Connection, uid: int) -> Any:
    return conn.execute(
        text("SELECT status, apple_sub, listener_id FROM users WHERE id = :u"), {"u": uid}
    ).one()


@pytest.fixture
def site(conn: Connection, tmp_path: Path) -> Api:
    return Api(conn, tmp_path, apple_bundle_id=AUD)


# ── Migration 0030 ──────────────────────────────────────────────────────────


def test_migration_0030_upgrades_and_downgrades_over_rows(conn: Connection) -> None:
    uid = make_user(conn)
    spec = importlib.util.spec_from_file_location(
        "migration_0030", ROOT / "migrations/versions/0030_apple_sub.py"
    )
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    def columns() -> set[str]:
        return set(
            conn.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name='users'")
            ).scalars()
        )

    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert "apple_sub" not in columns()
        migration.upgrade()
    assert "apple_sub" in columns()
    assert user_row(conn, uid).apple_sub is None
    conn.execute(text("UPDATE users SET apple_sub = 'a' WHERE id = :u"), {"u": uid})
    other = make_user(conn, "b@example.test")
    with pytest.raises(Exception, match="apple_sub"), conn.begin_nested():
        conn.execute(text("UPDATE users SET apple_sub = 'a' WHERE id = :u"), {"u": other})


# ── Session kinds ───────────────────────────────────────────────────────────


def test_resolve_session_with_a_kind_ignores_the_other_kind(conn: Connection) -> None:
    uid = make_user(conn)
    web = accounts.create_session(conn, uid, now=NOW)
    api_token = accounts.create_session(conn, uid, kind="api", now=NOW)
    resolve = accounts.resolve_session
    assert resolve(conn, web, kind="web", now=NOW) and not resolve(conn, web, kind="api", now=NOW)
    assert resolve(conn, api_token, kind="api", now=NOW)
    assert not resolve(conn, api_token, kind="web", now=NOW)
    assert resolve(conn, web, now=NOW) and resolve(conn, api_token, now=NOW)


# ── apple_signin and link_apple ─────────────────────────────────────────────


def test_a_linked_sub_signs_in_as_its_user(conn: Connection) -> None:
    uid = make_user(conn)
    conn.execute(text("UPDATE users SET apple_sub = 'sub-1' WHERE id = :u"), {"u": uid})
    # Even with an email nobody has: the sub decides.
    assert accounts.apple_signin(conn, identity(email=None, verified=False), now=NOW) == uid


def test_a_verified_matching_email_is_linked_and_signs_in(conn: Connection) -> None:
    uid = make_user(conn)
    assert accounts.apple_signin(conn, identity(email="ada@example.test"), now=NOW) == uid
    assert user_row(conn, uid).apple_sub == "sub-1"


def test_an_invited_user_is_activated_with_a_listener(conn: Connection) -> None:
    uid = make_user(conn, status="invited")
    assert accounts.apple_signin(conn, identity(), now=NOW) == uid
    row = user_row(conn, uid)
    assert row.status == "active" and row.listener_id is not None
    assert (
        conn.execute(
            text("SELECT started_at FROM listeners WHERE id = :l"), {"l": row.listener_id}
        ).scalar()
        is None
    )
    # A second sign-in makes no second listener.
    accounts.apple_signin(conn, identity(), now=NOW)
    assert user_row(conn, uid).listener_id == row.listener_id


def test_an_invited_user_linked_by_sub_is_activated_too(conn: Connection) -> None:
    uid = make_user(conn, status="invited")
    conn.execute(text("UPDATE users SET apple_sub = 'sub-1' WHERE id = :u"), {"u": uid})
    assert accounts.apple_signin(conn, identity(email=None, verified=False), now=NOW) == uid
    assert user_row(conn, uid).status == "active"


@pytest.mark.parametrize(
    "who",
    [
        identity(email="x@privaterelay.appleid.com", relay=True),
        identity(verified=False),
        identity(email=None, verified=True),
        identity(email="nobody@example.test"),
        identity(relay=True),
    ],
)
def test_an_identity_that_matches_no_one_is_not_invited_and_nothing_changes(
    conn: Connection, who: AppleIdentity
) -> None:
    make_user(conn, "x@privaterelay.appleid.com")
    make_user(conn, EMAIL)
    before = conn.execute(text("SELECT id, status, apple_sub FROM users ORDER BY id")).all()
    with pytest.raises(accounts.NotInvited):
        accounts.apple_signin(conn, who, now=NOW)
    assert conn.execute(text("SELECT id, status, apple_sub FROM users ORDER BY id")).all() == before


@pytest.mark.parametrize("status", ["waitlisted", "deleted"])
def test_a_waitlisted_or_deleted_email_is_not_invited_and_not_changed(
    conn: Connection, status: str
) -> None:
    uid = make_user(conn, status=status)
    users, listeners_before = count(conn, "users"), count(conn, "listeners")
    with pytest.raises(accounts.NotInvited):
        accounts.apple_signin(conn, identity(), now=NOW)
    assert user_row(conn, uid).status == status and user_row(conn, uid).apple_sub is None
    assert (count(conn, "users"), count(conn, "listeners")) == (users, listeners_before)


def test_a_lapsed_invite_is_not_invited(conn: Connection) -> None:
    uid = make_user(conn, status="invited")
    conn.execute(
        text("UPDATE users SET invited_at = :t WHERE id = :u"),
        {"t": NOW - accounts.INVITE_TTL - dt.timedelta(minutes=1), "u": uid},
    )
    with pytest.raises(accounts.NotInvited):
        accounts.apple_signin(conn, identity(), now=NOW)
    assert user_row(conn, uid).status == "invited"


def test_an_email_user_holding_a_different_sub_is_a_conflict(conn: Connection) -> None:
    uid = make_user(conn)
    conn.execute(text("UPDATE users SET apple_sub = 'old' WHERE id = :u"), {"u": uid})
    with pytest.raises(accounts.AppleConflict):
        accounts.apple_signin(conn, identity(sub="new"), now=NOW)
    assert user_row(conn, uid).apple_sub == "old"


def test_link_apple_links_is_idempotent_and_refuses_a_second_or_taken_sub(
    conn: Connection,
) -> None:
    a = make_user(conn, "a@example.test")
    b = make_user(conn, "b@example.test")
    accounts.link_apple(conn, a, identity(sub="s1", email="other@example.test"))
    assert user_row(conn, a).apple_sub == "s1"
    accounts.link_apple(conn, a, identity(sub="s1"))
    assert user_row(conn, a).apple_sub == "s1"
    with pytest.raises(accounts.AppleConflict):
        accounts.link_apple(conn, b, identity(sub="s1"))
    with pytest.raises(accounts.AppleConflict):
        accounts.link_apple(conn, a, identity(sub="s2"))
    assert (user_row(conn, a).apple_sub, user_row(conn, b).apple_sub) == ("s1", None)
    # The identity's email was never stored.
    assert (
        conn.execute(text("SELECT count(*) FROM users WHERE email = 'other@example.test'")).scalar()
        == 0
    )


# ── POST /signin-link and POST /session ─────────────────────────────────────


def test_signin_link_answers_202_for_every_address_and_mails_only_a_known_one(site: Api) -> None:
    make_user(site.conn)
    site.link_token()
    for email in ("nobody@example.test", "not an email", ""):
        r = site.client.post(f"{API}/signin-link", json={"email": email})
        assert (r.status_code, r.json()) == (202, {})
    assert len(site.mail.sent) == 1


def test_signin_link_is_limited_per_address(site: Api) -> None:
    codes = [
        site.client.post(f"{API}/signin-link", json={"email": EMAIL}).status_code for _ in range(6)
    ]
    assert codes == [202] * 5 + [429]
    assert site.client.post(f"{API}/signin-link", json={"email": EMAIL}).json() == {
        "error": "rate_limited"
    }


def test_a_link_token_becomes_a_bearer_token_that_reads_me(site: Api) -> None:
    uid, _ = listener_user(site.conn)
    r = site.client.post(f"{API}/session", json={"link_token": site.link_token()})
    assert r.status_code == 201
    body = r.json()
    assert set(body) == {"token", "expires_at"}
    assert dt.datetime.fromisoformat(body["expires_at"]) == NOW + accounts.SESSION_TTL
    assert (
        site.conn.execute(text("SELECT kind FROM sessions WHERE user_id = :u"), {"u": uid}).scalar()
        == "api"
    )
    assert site.client.get(f"{API}/me", headers=site.bearer(body["token"])).status_code == 200


def test_a_used_expired_or_unknown_link_is_401_invalid_link(site: Api) -> None:
    make_user(site.conn)
    used = site.link_token()
    assert site.client.post(f"{API}/session", json={"link_token": used}).status_code == 201
    expired = site.link_token()
    site.clock.now = NOW + accounts.LINK_TTL + dt.timedelta(seconds=1)
    for token in (used, expired, "unknown"):
        r = site.client.post(f"{API}/session", json={"link_token": token})
        assert (r.status_code, r.json()) == (401, {"error": "invalid_link"})


def test_a_valid_invite_link_activates_the_user(site: Api) -> None:
    uid = make_user(site.conn, status="waitlisted")
    [invite] = accounts.invite_next(site.conn, 1, cap=5, now=NOW)
    r = site.client.post(f"{API}/session", json={"link_token": invite.token})
    assert r.status_code == 201
    assert user_row(site.conn, uid).status == "active" and user_row(site.conn, uid).listener_id
    assert site.client.get(f"{API}/me", headers=site.bearer(r.json()["token"])).status_code == 200


def test_session_sign_ins_are_limited_per_client(site: Api) -> None:
    codes = [
        site.client.post(f"{API}/session", json={"link_token": "x"}).status_code
        for _ in range(api.SESSION_LIMIT + 1)
    ]
    assert codes[:-1] == [401] * api.SESSION_LIMIT and codes[-1] == 429


def test_a_body_that_does_not_parse_is_422(site: Api) -> None:
    assert site.client.post(f"{API}/session", json={}).status_code == 422
    assert site.client.post(f"{API}/session", json={"link_token": "x" * 500}).status_code == 422
    assert site.client.post(f"{API}/signin-link", json={"email": 5}).status_code == 422


# ── POST /session/apple ─────────────────────────────────────────────────────


def test_apple_signs_in_a_matching_user_and_the_token_works(site: Api) -> None:
    uid, _ = listener_user(site.conn)
    r = site.client.post(f"{API}/session/apple", json=apple_body())
    assert r.status_code == 201
    me = site.client.get(f"{API}/me", headers=site.bearer(r.json()["token"]))
    assert me.json()["email"] == EMAIL and me.json()["apple_linked"] is True
    assert user_row(site.conn, uid).apple_sub == "001234.abcd"


def test_apple_activates_an_invited_user(site: Api) -> None:
    uid = make_user(site.conn, status="invited")
    assert site.client.post(f"{API}/session/apple", json=apple_body()).status_code == 201
    assert user_row(site.conn, uid).status == "active"


@pytest.mark.parametrize(
    "body",
    [
        {"identity_token": "garbage", "nonce": NONCE},
        {"identity_token": sign(claims(aud="com.other")), "nonce": NONCE},
        {"identity_token": sign(), "nonce": "wrong"},
        {"identity_token": sign(key=OTHER_KEY), "nonce": NONCE},
    ],
)
def test_a_bad_identity_token_is_401_invalid_token(site: Api, body: dict[str, str]) -> None:
    make_user(site.conn)
    r = site.client.post(f"{API}/session/apple", json=body)
    assert (r.status_code, r.json()) == (401, {"error": "invalid_token"})
    assert count(site.conn, "sessions") == 0


@pytest.mark.parametrize(
    "who",
    [
        {"claims": {"email": "x@privaterelay.appleid.com"}},
        {"claims": {"email_verified": False}},
        {"claims": {"email": "nobody@example.test"}},
    ],
)
def test_an_unknown_apple_identity_is_403_not_invited_and_makes_no_account(
    site: Api, who: dict[str, Any]
) -> None:
    make_user(site.conn)
    users = count(site.conn, "users")
    r = site.client.post(f"{API}/session/apple", json=apple_body(**who))
    assert (r.status_code, r.json()) == (403, {"error": "not_invited"})
    assert count(site.conn, "users") == users and count(site.conn, "sessions") == 0


def test_a_different_sub_for_a_linked_email_is_409(site: Api) -> None:
    uid = make_user(site.conn)
    site.conn.execute(text("UPDATE users SET apple_sub = 'old' WHERE id = :u"), {"u": uid})
    r = site.client.post(f"{API}/session/apple", json=apple_body())
    assert (r.status_code, r.json()) == (409, {"error": "apple_conflict"})


def test_apple_sign_in_is_limited_per_client(site: Api) -> None:
    body = {"identity_token": "garbage", "nonce": NONCE}
    codes = [
        site.client.post(f"{API}/session/apple", json=body).status_code
        for _ in range(api.SESSION_LIMIT + 1)
    ]
    assert codes[:-1] == [401] * api.SESSION_LIMIT and codes[-1] == 429


# ── Bearer auth ─────────────────────────────────────────────────────────────

PROTECTED = [
    ("DELETE", f"{API}/session", None),
    ("GET", f"{API}/me", None),
    ("POST", f"{API}/me/apple", {"identity_token": "x", "nonce": "y"}),
    ("DELETE", f"{API}/me", None),
]


def assert_unauthenticated(r: Any) -> None:
    assert r.status_code == 401
    assert r.json() == {"error": "unauthenticated"}
    assert r.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(("method", "path", "body"), PROTECTED)
def test_every_protected_route_is_401_without_a_good_bearer(
    site: Api, method: str, path: str, body: Any
) -> None:
    uid, _ = listener_user(site.conn)
    web = accounts.create_session(site.conn, uid, now=NOW)
    good = site.token_for(uid)
    short = accounts.create_session(site.conn, uid, kind="api", now=NOW)
    expired_at = NOW + accounts.SESSION_TTL + dt.timedelta(seconds=1)
    headers: list[dict[str, str]] = [
        {},
        {"Authorization": good},
        {"Authorization": f"Basic {good}"},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer "},
        {"Authorization": f"Bearer {good} extra"},
        site.bearer("unknown-token"),
        site.bearer("x" * 500),
        site.bearer(web),
    ]
    for h in headers:
        assert_unauthenticated(site.client.request(method, path, json=body, headers=h))
    # A cookie with no bearer.
    site.client.cookies.set(SESSION_COOKIE, web)
    assert_unauthenticated(site.client.request(method, path, json=body))
    site.client.cookies.set(SESSION_COOKIE, good)
    assert_unauthenticated(site.client.request(method, path, json=body))
    site.client.cookies.clear()
    # An expired token.
    site.clock.now = expired_at
    assert_unauthenticated(site.client.request(method, path, json=body, headers=site.bearer(short)))


CORE_ROUTES = [
    ("GET", f"{API}/me", None),
    ("GET", f"{API}/episodes", None),
    ("DELETE", f"{API}/session", None),
    ("POST", f"{API}/listen-events", {"events": []}),
]


@pytest.mark.parametrize(("method", "path", "body"), CORE_ROUTES)
@pytest.mark.parametrize(
    "case",
    ["none", "not_bearer", "empty", "too_long", "unknown", "expired", "ended", "web", "inactive"],
)
def test_each_bearer_failure_is_401_unauthenticated(
    site: Api, method: str, path: str, body: Any, case: str
) -> None:
    uid, _ = listener_user(site.conn)
    good = site.token_for(uid)
    headers: dict[str, str] = {}
    if case == "not_bearer":
        headers = {"Authorization": f"Basic {good}"}
    elif case == "empty":
        headers = {"Authorization": "Bearer "}
    elif case == "too_long":
        headers = site.bearer("x" * 500)
    elif case == "unknown":
        headers = site.bearer("unknown-token")
    elif case == "expired":
        site.clock.now = NOW + accounts.SESSION_TTL + dt.timedelta(seconds=1)
        headers = site.bearer(good)
    elif case == "ended":
        accounts.end_session(site.conn, good)
        headers = site.bearer(good)
    elif case == "web":
        headers = site.bearer(accounts.create_session(site.conn, uid, kind="web", now=NOW))
    elif case == "inactive":
        site.conn.execute(text("UPDATE users SET status = 'waitlisted' WHERE id = :u"), {"u": uid})
        headers = site.bearer(good)
    assert_unauthenticated(site.client.request(method, path, json=body, headers=headers))


def test_me_apple_tells_a_bad_bearer_from_a_bad_identity_token(site: Api) -> None:
    uid, _ = listener_user(site.conn)
    body = {"identity_token": "x", "nonce": "y"}
    bad_bearer = site.client.post(f"{API}/me/apple", json=body, headers=site.bearer("nope"))
    assert_unauthenticated(bad_bearer)
    ok = site.client.post(f"{API}/me/apple", json=body, headers=site.bearer(site.token_for(uid)))
    assert (ok.status_code, ok.json()) == (401, {"error": "invalid_token"})
    assert "www-authenticate" not in ok.headers


def test_a_token_of_a_user_who_is_not_active_is_401(site: Api) -> None:
    uid, _ = listener_user(site.conn)
    token = site.token_for(uid)
    site.conn.execute(text("UPDATE users SET status = 'waitlisted' WHERE id = :u"), {"u": uid})
    assert_unauthenticated(site.client.get(f"{API}/me", headers=site.bearer(token)))


def test_the_scheme_is_case_insensitive(site: Api) -> None:
    uid, _ = listener_user(site.conn)
    r = site.client.get(f"{API}/me", headers={"Authorization": f"bearer {site.token_for(uid)}"})
    assert r.status_code == 200


def test_an_api_token_sent_as_the_web_cookie_is_no_session(site: Api) -> None:
    uid, _ = listener_user(site.conn)
    token = site.token_for(uid)
    site.client.cookies.set(SESSION_COOKIE, token)
    for path in ("/account", "/account/mix", "/account/topics", "/account/rules"):
        assert site.client.get(path, follow_redirects=False).status_code == 404


def test_a_web_session_still_opens_the_web_pages(site: Api) -> None:
    uid, _ = listener_user(site.conn)
    site.client.cookies.set(SESSION_COOKIE, accounts.create_session(site.conn, uid, now=NOW))
    assert site.client.get("/account", follow_redirects=False).status_code in (200, 303)


# ── me, sign-out ────────────────────────────────────────────────────────────


def test_me_shows_the_account_and_its_listener(site: Api) -> None:
    uid, listener = listener_user(site.conn, name="ada")
    token = site.token_for(uid)
    site.conn.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": listener})
    r = site.client.get(f"{API}/me", headers=site.bearer(token))
    assert r.status_code == 200
    assert r.json() == {
        "email": EMAIL,
        "status": "active",
        "apple_linked": False,
        "listener": {
            "name": "ada",
            "started": False,
            "time_zone": "America/New_York",
            "delivery": "We start making your episode at 5am New York time every day.",
        },
    }
    site.conn.execute(
        text("UPDATE listeners SET started_at = :t, time_zone = 'Europe/Paris' WHERE id = :l"),
        {"t": NOW, "l": listener},
    )
    assert site.client.get(f"{API}/me", headers=site.bearer(token)).json()["listener"] == {
        "name": "ada",
        "started": True,
        "time_zone": "Europe/Paris",
        "delivery": "We start making your episode at 5am New York time every day.",
    }


def test_me_for_a_user_with_no_listener_has_a_null_listener(site: Api) -> None:
    uid = make_user(site.conn)
    r = site.client.get(f"{API}/me", headers=site.bearer(site.token_for(uid)))
    assert r.json()["listener"] is None


def test_me_never_shows_a_token_hash_or_another_user(site: Api) -> None:
    uid, _ = listener_user(site.conn)
    listener_user(site.conn, "grace@example.test", "grace")
    body = site.client.get(f"{API}/me", headers=site.bearer(site.token_for(uid))).text
    assert "grace" not in body and "hash" not in body and "token" not in body


def test_each_token_reads_only_its_own_me(site: Api) -> None:
    a, _ = listener_user(site.conn, "a@example.test", "alice")
    b, _ = listener_user(site.conn, "b@example.test", "bob")
    ta, tb = site.token_for(a), site.token_for(b)
    assert site.client.get(f"{API}/me", headers=site.bearer(ta)).json()["email"] == "a@example.test"
    assert site.client.get(f"{API}/me", headers=site.bearer(tb)).json()["email"] == "b@example.test"
    assert site.client.get(f"{API}/me", headers=site.bearer(tb)).json()["listener"]["name"] == "bob"


def test_signing_out_ends_only_that_token(site: Api) -> None:
    uid, _ = listener_user(site.conn)
    one, two = site.token_for(uid), site.token_for(uid)
    assert site.client.delete(f"{API}/session", headers=site.bearer(one)).status_code == 204
    assert_unauthenticated(site.client.get(f"{API}/me", headers=site.bearer(one)))
    assert site.client.get(f"{API}/me", headers=site.bearer(two)).status_code == 200


# ── POST /me/apple ──────────────────────────────────────────────────────────


def test_a_signed_in_user_links_apple_and_linking_again_is_a_no_op(site: Api) -> None:
    uid, _ = listener_user(site.conn)
    headers = site.bearer(site.token_for(uid))
    body = apple_body(claims={"email": "x@privaterelay.appleid.com", "is_private_email": "true"})
    for _ in range(2):
        assert site.client.post(f"{API}/me/apple", json=body, headers=headers).status_code == 204
    assert user_row(site.conn, uid).apple_sub == "001234.abcd"
    assert site.client.get(f"{API}/me", headers=headers).json()["apple_linked"] is True
    # The relay address is how this user now signs in with Apple, without matching by email.
    r = site.client.post(f"{API}/session/apple", json=body)
    assert r.status_code == 201


def test_linking_a_sub_held_by_another_or_a_second_sub_is_409(site: Api) -> None:
    a, _ = listener_user(site.conn, "a@example.test", "alice")
    b, _ = listener_user(site.conn, "b@example.test", "bob")
    site.conn.execute(text("UPDATE users SET apple_sub = '001234.abcd' WHERE id = :u"), {"u": a})
    r = site.client.post(
        f"{API}/me/apple", json=apple_body(), headers=site.bearer(site.token_for(b))
    )
    assert (r.status_code, r.json()) == (409, {"error": "apple_conflict"})
    r = site.client.post(
        f"{API}/me/apple",
        json=apple_body(claims={"sub": "another"}),
        headers=site.bearer(site.token_for(a)),
    )
    assert r.status_code == 409


def test_linking_with_a_bad_identity_token_is_401_invalid_token(site: Api) -> None:
    uid, _ = listener_user(site.conn)
    r = site.client.post(
        f"{API}/me/apple",
        json={"identity_token": "garbage", "nonce": NONCE},
        headers=site.bearer(site.token_for(uid)),
    )
    assert (r.status_code, r.json()) == (401, {"error": "invalid_token"})


# ── DELETE /me ──────────────────────────────────────────────────────────────


def test_deleting_the_account_removes_the_listener_and_kills_the_token(site: Api) -> None:
    uid, listener = listener_user(site.conn)
    other_uid, other = listener_user(site.conn, "grace@example.test", "grace")
    site.conn.execute(text("UPDATE users SET apple_sub = 'mine' WHERE id = :u"), {"u": uid})
    token, other_token = site.token_for(uid), site.token_for(other_uid)
    assert site.client.delete(f"{API}/me", headers=site.bearer(token)).status_code == 204
    one = "SELECT count(*) FROM {t} WHERE {c} = :v"
    for table, column in (("listeners", "id"),):
        assert site.conn.execute(text(one.format(t=table, c=column)), {"v": listener}).scalar() == 0
        assert site.conn.execute(text(one.format(t=table, c=column)), {"v": other}).scalar() == 1
    row = user_row(site.conn, uid)
    assert (row.status, row.listener_id, row.apple_sub) == ("deleted", None, None)
    assert (
        site.conn.execute(
            text("SELECT count(*) FROM sessions WHERE user_id = :u"), {"u": uid}
        ).scalar()
        == 0
    )
    assert_unauthenticated(site.client.get(f"{API}/me", headers=site.bearer(token)))
    assert site.client.get(f"{API}/me", headers=site.bearer(other_token)).status_code == 200


def test_the_admin_cannot_delete_through_the_api(site: Api) -> None:
    uid = make_user(
        site.conn,
        "admin@example.test",
        is_admin=True,
        listener_id=listeners.create(site.conn, "boss").id,
    )
    r = site.client.delete(f"{API}/me", headers=site.bearer(site.token_for(uid)))
    assert (r.status_code, r.json()) == (403, {"error": "admin"})
    assert user_row(site.conn, uid).status == "active"


def test_a_held_build_lock_is_409_busy_and_nothing_is_deleted(site: Api, engine: Engine) -> None:
    uid, _ = listener_user(site.conn)
    token = site.token_for(uid)
    holder = jobs.try_acquire(engine)
    assert holder is not None
    try:
        r = site.client.delete(f"{API}/me", headers=site.bearer(token))
    finally:
        jobs.release(holder)
    assert (r.status_code, r.json()) == (409, {"error": "busy"})
    assert user_row(site.conn, uid).status == "active"
    assert site.client.get(f"{API}/me", headers=site.bearer(token)).status_code == 200


# ── Switches ────────────────────────────────────────────────────────────────

ALL_ROUTES = [
    ("POST", "/signin-link", {"email": EMAIL}),
    ("POST", "/session", {"link_token": "x"}),
    ("POST", "/session/apple", {"identity_token": "x", "nonce": "y"}),
    ("DELETE", "/session", None),
    ("GET", "/me", None),
    ("POST", "/me/apple", {"identity_token": "x", "nonce": "y"}),
    ("DELETE", "/me", None),
    ("GET", "/openapi.json", None),
]


@pytest.mark.parametrize("missing", ["mailer", "listen_salt", "public_base_url"])
def test_with_signin_off_the_whole_api_is_404(
    conn: Connection, tmp_path: Path, missing: str
) -> None:
    off = Api(conn, tmp_path, apple_bundle_id=AUD, **{missing: None})
    assert not off.config.signin_on
    uid, _ = listener_user(conn)
    headers = off.bearer(off.token_for(uid))
    for method, path, body in ALL_ROUTES:
        r = off.client.request(method, API + path, json=body, headers=headers)
        assert r.status_code == 404, (method, path)


def test_with_no_bundle_id_the_apple_routes_are_404_and_the_rest_works(
    conn: Connection, tmp_path: Path
) -> None:
    off = Api(conn, tmp_path)
    assert off.config.apple_bundle_id is None
    uid, _ = listener_user(conn)
    headers = off.bearer(off.token_for(uid))
    body = apple_body()
    assert off.client.post(f"{API}/session/apple", json=body).status_code == 404
    assert off.client.post(f"{API}/me/apple", json=body, headers=headers).status_code == 404
    assert off.client.post(f"{API}/me/apple", json=body).status_code == 404  # before auth
    assert off.client.get(f"{API}/me", headers=headers).status_code == 200
    assert (
        off.client.post(f"{API}/session", json={"link_token": off.link_token()}).status_code == 201
    )


def test_the_bundle_id_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    from earbrief.web.app import WebConfig

    monkeypatch.delenv("APPLE_BUNDLE_ID", raising=False)
    assert WebConfig.from_env().apple_bundle_id is None
    monkeypatch.setenv("APPLE_BUNDLE_ID", " com.example.app ")
    assert WebConfig.from_env().apple_bundle_id == "com.example.app"
    monkeypatch.setenv("APPLE_BUNDLE_ID", " ")
    assert WebConfig.from_env().apple_bundle_id is None


# ── Logs (EI-8) ─────────────────────────────────────────────────────────────


def test_no_log_line_holds_an_identity_token_bearer_token_link_token_or_email(
    site: Api, caplog: pytest.LogCaptureFixture
) -> None:
    media.install_log_redaction()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    listener_user(site.conn)
    marker = "Zq9MARKERmarkerZq9"
    bad_identity = sign(claims(aud=marker))
    good_identity = sign()
    with caplog.at_level(logging.DEBUG):
        link = site.link_token()
        session = site.client.post(f"{API}/session", json={"link_token": link}).json()["token"]
        site.client.post(f"{API}/session", json={"link_token": marker})
        site.client.post(
            f"{API}/session/apple", json={"identity_token": bad_identity, "nonce": NONCE}
        )
        site.client.post(
            f"{API}/session/apple", json={"identity_token": good_identity, "nonce": NONCE}
        )
        site.client.get(f"{API}/me", headers=site.bearer(session))
        site.client.get(f"{API}/me", headers=site.bearer(marker))
        site.client.post(
            f"{API}/me/apple",
            json={"identity_token": good_identity, "nonce": NONCE},
            headers=site.bearer(session),
        )
        for path in ("/session", "/session/apple", "/me", "/me/apple"):
            logging.getLogger("uvicorn.access").info(
                '%s - "%s %s HTTP/%s" %d', "203.0.113.7:5000", "POST", API + path, "1.1", 200
            )
        site.client.delete(f"{API}/session", headers=site.bearer(session))
        site.client.delete(f"{API}/me", headers=site.bearer(marker))
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "/api/v1/me" in logged  # the access lines were captured
    for secret in (link, session, marker, bad_identity, good_identity, EMAIL, "203.0.113.7"):
        assert secret not in logged
    assert "Bearer" not in logged and "Authorization" not in logged


# ── The schema ──────────────────────────────────────────────────────────────

B26A_PATHS = {
    f"{API}/signin-link": {"post"},
    f"{API}/session": {"post", "delete"},
    f"{API}/session/apple": {"post"},
    f"{API}/me": {"get", "delete"},
    f"{API}/me/apple": {"post"},
}


B26B_PATHS = {
    f"{API}/topics": {"get", "put"},
    f"{API}/rules": {"get", "post"},
    f"{API}/rules/{{preference_id}}/{{index}}": {"patch"},
    f"{API}/episodes": {"get"},
    f"{API}/episodes/{{episode_id}}": {"get"},
    f"{API}/episodes/{{episode_id}}/segments/{{segment_id}}/rating": {"put"},
    f"{API}/me/feed-link": {"post"},
}


B28A_PATHS = {f"{API}/listen-events": {"post"}}


B52_PATHS = {
    f"{API}/me/time-zone": {"put"},
    f"{API}/me/shows": {"post"},
}


B26C_PATHS = {
    f"{API}/onboarding/about": {"post"},
    f"{API}/onboarding/first-episode": {"get"},
}


def test_the_schema_holds_the_api_paths_and_no_others(site: Api) -> None:
    r = site.client.get(f"{API}/openapi.json")
    assert r.status_code == 200
    paths = r.json()["paths"]
    assert {p: set(ops) for p, ops in paths.items()} == {
        **B26A_PATHS,
        **B26B_PATHS,
        **B26C_PATHS,
        **B28A_PATHS,
        **B52_PATHS,
    }
    assert r.json()["info"] == {"title": "earbrief API", "version": "1"}
    assert all(p.startswith(f"{API}/") for p in paths)


def test_the_committed_schema_equals_the_served_one(site: Api) -> None:
    committed = (ROOT / "docs/api/openapi.json").read_text()
    assert committed == api.schema_text()
    assert site.client.get(f"{API}/openapi.json").json() == json.loads(committed)
    assert committed.endswith("}\n") and '\n  "' in committed


def test_the_frameworks_default_docs_urls_are_gone(site: Api) -> None:
    for path in ("/openapi.json", "/docs", "/redoc"):
        assert site.client.get(path).status_code == 404


def test_write_schema_rewrites_the_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "api" / "openapi.json"
    monkeypatch.setattr(api, "SCHEMA_PATH", target)
    assert api.main(["--write-schema"]) == 0
    assert target.read_text() == (ROOT / "docs/api/openapi.json").read_text()
    assert api.main(["--other"]) == 2


def test_apple_keys_are_built_at_start_without_fetching(tmp_path: Path) -> None:
    app = create_app(make_config(tmp_path, FakeMailer(), apple_bundle_id=AUD))
    assert isinstance(app.state.apple_keys, AppleKeys)


# ── EAR-B34: two first sign-ins at once ─────────────────────────────────────

RACE_EMAILS = ("race-a@example.test", "race-b@example.test")


@pytest.fixture
def committed_users(engine: Engine) -> Iterator[None]:
    """The race tests commit on real connections, so they clean up after themselves."""

    def wipe() -> None:
        with engine.begin() as tx:
            listener_ids = [
                r[0]
                for r in tx.execute(
                    text(
                        "SELECT listener_id FROM users "
                        "WHERE email = ANY(:e) AND listener_id IS NOT NULL"
                    ),
                    {"e": list(RACE_EMAILS)},
                )
            ]
            tx.execute(text("DELETE FROM users WHERE email = ANY(:e)"), {"e": list(RACE_EMAILS)})
            tx.execute(text("DELETE FROM profile WHERE listener_id = ANY(:l)"), {"l": listener_ids})
            tx.execute(text("DELETE FROM listeners WHERE id = ANY(:l)"), {"l": listener_ids})

    wipe()
    yield
    wipe()


def _wait_until_blocked(engine: Engine, pid: int) -> None:
    """Return once backend ``pid`` waits on a lock held by another transaction.

    A condition, not a sleep used as the race: the caller goes on only when Postgres says so.
    """
    deadline = time.monotonic() + 20
    with engine.connect() as watcher:
        while time.monotonic() < deadline:
            waiting = watcher.execute(
                text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :p"), {"p": pid}
            ).scalar()
            if waiting == "Lock":
                return
            time.sleep(0.01)
    raise AssertionError("the second sign-in never blocked")


def _blocked_signin(
    engine: Engine, who: AppleIdentity
) -> tuple[Connection, int, concurrent.futures.Future[int]]:
    """Start ``apple_signin`` on its own connection; return it once it is blocked on a lock."""
    other = engine.connect()
    pid = other.execute(text("SELECT pg_backend_pid()")).scalar_one()
    other.commit()
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = pool.submit(accounts.apple_signin, other, who, now=NOW)
    pool.shutdown(wait=False)
    try:
        _wait_until_blocked(engine, pid)
    except AssertionError:
        # End the stuck backend so the thread returns and the shard fails instead of hanging.
        with engine.connect() as killer:
            killer.execute(text("SELECT pg_terminate_backend(:p)"), {"p": pid})
            killer.commit()
        other.close()
        raise
    return other, pid, future


def test_two_first_sign_ins_for_one_invited_user_both_sign_in_as_them(
    engine: Engine, committed_users: None
) -> None:
    with engine.begin() as tx:
        uid = make_user(tx, RACE_EMAILS[0], status="invited")
    who = identity(sub="race-sub", email=RACE_EMAILS[0])
    first = engine.connect()
    second = None
    try:
        assert accounts.apple_signin(first, who, now=NOW) == uid  # holds the row lock
        second, _, future = _blocked_signin(engine, who)
        first.commit()
        assert future.result(timeout=20) == uid
        second.commit()
    finally:
        first.close()
        if second is not None:
            second.close()
    with engine.connect() as check:
        row = user_row(check, uid)
        listeners_made = check.execute(
            text("SELECT count(*) FROM users WHERE id = :u AND listener_id IS NOT NULL"), {"u": uid}
        ).scalar_one()
    assert (row.status, row.apple_sub) == ("active", "race-sub")
    assert listeners_made == 1


def test_a_sub_taken_between_the_checks_and_the_write_signs_in_as_its_holder(
    engine: Engine, committed_users: None
) -> None:
    with engine.begin() as tx:
        wanted = make_user(tx, RACE_EMAILS[0])
        holder = make_user(tx, RACE_EMAILS[1])
    who = identity(sub="race-sub", email=RACE_EMAILS[0])
    taker = engine.connect()
    second = None
    try:
        taker.execute(text("UPDATE users SET apple_sub = 'race-sub' WHERE id = :u"), {"u": holder})
        second, _, future = _blocked_signin(engine, who)  # blocked on the unique index
        taker.commit()
        assert future.result(timeout=20) == holder
        assert second.execute(text("SELECT 1")).scalar_one() == 1  # the transaction survived
        second.commit()
    finally:
        taker.close()
        if second is not None:
            second.close()
    with engine.connect() as check:
        assert user_row(check, wanted).apple_sub is None
        assert user_row(check, holder).apple_sub == "race-sub"


def test_a_unique_violation_whose_holder_cannot_sign_in_is_not_invited(
    engine: Engine, committed_users: None
) -> None:
    with engine.begin() as tx:
        wanted = make_user(tx, RACE_EMAILS[0])
        holder = make_user(tx, RACE_EMAILS[1])
    who = identity(sub="race-sub", email=RACE_EMAILS[0])
    taker = engine.connect()
    second = None
    try:
        taker.execute(
            text("UPDATE users SET apple_sub = 'race-sub', status = 'waitlisted' WHERE id = :u"),
            {"u": holder},
        )
        second, _, future = _blocked_signin(engine, who)
        taker.commit()
        with pytest.raises(accounts.NotInvited):
            future.result(timeout=20)
        assert second.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        taker.close()
        if second is not None:
            second.close()
    with engine.connect() as check:
        assert user_row(check, wanted).apple_sub is None
