"""Accounts, single-use sign-in links and sessions (DESIGN 18.2 and 18.3, EAR-54).

Service functions with no web imports, so the iOS API (EAR-B26) calls the same ones. Time is
injected. Tokens are 32 random bytes; only the SHA-256 is stored, the row is found by that hash
and the stored hash is then compared in constant time (EI-8, decision 0006). Nothing here logs a
token, a hash or an email; callers log user ids.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
import unicodedata
from dataclasses import dataclass

from sqlalchemy import Connection, text

LINK_TTL = dt.timedelta(minutes=15)
SESSION_TTL = dt.timedelta(days=30)
#: A session is renewed on use only when it was last seen longer ago than this.
RENEW_AFTER = dt.timedelta(hours=1)
MAX_EMAIL = 254
_LIVE = ("active", "invited")


class AccountError(Exception):
    """An account cannot be created, for a reason the operator can fix."""


@dataclass(frozen=True)
class SessionUser:
    user_id: int
    email: str
    status: str
    listener_id: int | None
    is_admin: bool
    #: True when this call extended the session, so the cookie must be set again.
    renewed: bool


def normalize_email(raw: str | None) -> str | None:
    if raw is None:
        return None
    email = raw.strip().lower()
    if not email or len(email) > MAX_EMAIL:
        return None
    if any(c.isspace() or unicodedata.category(c) == "Cc" for c in email):
        return None
    local, sep, domain = email.partition("@")
    if not sep or not local or not domain or "@" in domain:
        return None
    return email


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _same(stored: bytes, wanted: bytes) -> bool:
    return hmac.compare_digest(bytes(stored), wanted)


def add_user(
    conn: Connection,
    email: str,
    *,
    status: str,
    is_admin: bool = False,
    listener_id: int | None = None,
    now: dt.datetime,
) -> int:
    row = conn.execute(
        text("""
            INSERT INTO users (email, status, listener_id, is_admin, created_at, activated_at)
            VALUES (:email, :status, :listener_id, :is_admin, :now,
                    CASE WHEN :status = 'active' THEN CAST(:now AS timestamptz) END)
            ON CONFLICT (email) DO NOTHING
            RETURNING id
        """),
        {
            "email": email,
            "status": status,
            "listener_id": listener_id,
            "is_admin": is_admin,
            "now": now,
        },
    ).scalar_one_or_none()
    if row is None:
        raise AccountError("there is already a user with that email")
    return row


def find_user_id(conn: Connection, email: str) -> int | None:
    """The id of the user with this (normalized) email, for log lines that name the user."""
    return conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).scalar()


def request_signin(conn: Connection, email: str, *, now: dt.datetime) -> str | None:
    user_id = conn.execute(
        text("SELECT id FROM users WHERE email = :e AND status = ANY(:live)"),
        {"e": email, "live": list(_LIVE)},
    ).scalar()
    if user_id is None:
        return None
    token = secrets.token_urlsafe(32)
    conn.execute(
        text("""
            INSERT INTO signin_links (token_hash, user_id, purpose, expires_at)
            VALUES (:h, :u, 'signin', :exp)
        """),
        {"h": _hash(token), "u": user_id, "exp": now + LINK_TTL},
    )
    return token


def consume_link(conn: Connection, token: str, *, now: dt.datetime) -> int | None:
    """Spend a link in one conditional UPDATE, so two racing requests cannot both win."""
    wanted = _hash(token)
    row = conn.execute(
        text("""
            UPDATE signin_links l SET used_at = :now
            FROM users u
            WHERE l.token_hash = :h AND u.id = l.user_id
              AND l.used_at IS NULL AND l.expires_at > :now
              AND u.status = ANY(:live)
            RETURNING l.user_id, l.token_hash
        """),
        {"h": wanted, "now": now, "live": list(_LIVE)},
    ).one_or_none()
    if row is None or not _same(row.token_hash, wanted):
        return None
    return row.user_id


def create_session(conn: Connection, user_id: int, *, kind: str = "web", now: dt.datetime) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        text("""
            INSERT INTO sessions (token_hash, user_id, kind, created_at, expires_at, last_seen_at)
            VALUES (:h, :u, :kind, :now, :exp, :now)
        """),
        {"h": _hash(token), "u": user_id, "kind": kind, "now": now, "exp": now + SESSION_TTL},
    )
    return token


def resolve_session(conn: Connection, token: str, *, now: dt.datetime) -> SessionUser | None:
    wanted = _hash(token)
    row = conn.execute(
        text("""
            SELECT s.token_hash, s.last_seen_at, u.id, u.email, u.status, u.listener_id, u.is_admin
            FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = :h AND s.expires_at > :now AND u.status = ANY(:live)
        """),
        {"h": wanted, "now": now, "live": list(_LIVE)},
    ).one_or_none()
    if row is None or not _same(row.token_hash, wanted):
        return None
    renewed = now - row.last_seen_at > RENEW_AFTER
    if renewed:
        conn.execute(
            text(
                "UPDATE sessions SET last_seen_at = :now, expires_at = :exp WHERE token_hash = :h"
            ),
            {"now": now, "exp": now + SESSION_TTL, "h": wanted},
        )
    return SessionUser(row.id, row.email, row.status, row.listener_id, row.is_admin, renewed)


def end_session(conn: Connection, token: str) -> None:
    conn.execute(text("DELETE FROM sessions WHERE token_hash = :h"), {"h": _hash(token)})


def allow(
    conn: Connection,
    scope: str,
    key_hash: str,
    *,
    limit: int,
    window: dt.timedelta,
    now: dt.datetime,
) -> bool:
    """Record one event and say whether this key is still within ``limit`` per ``window``.

    Also deletes every event in ``scope`` older than ``window``, so one-off keys do not pile up.
    """
    params = {"scope": scope, "key": key_hash, "now": now, "since": now - window}
    conn.execute(
        text("DELETE FROM rate_events WHERE scope = :scope AND at <= :since"),
        params,
    )
    conn.execute(
        text("INSERT INTO rate_events (scope, key_hash, at) VALUES (:scope, :key, :now)"), params
    )
    count = conn.execute(
        text("SELECT count(*) FROM rate_events WHERE scope = :scope AND key_hash = :key"), params
    ).scalar_one()
    return count <= limit
