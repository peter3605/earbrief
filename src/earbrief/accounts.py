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
from typing import TYPE_CHECKING

from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from earbrief.listeners import check_name

if TYPE_CHECKING:
    from earbrief.apple import AppleIdentity

LINK_TTL = dt.timedelta(minutes=15)
SESSION_TTL = dt.timedelta(days=30)
#: A session is renewed on use only when it was last seen longer ago than this.
RENEW_AFTER = dt.timedelta(hours=1)
MAX_EMAIL = 254
#: An invite is live this long after ``invited_at`` (DESIGN 18.1, EAR-55).
INVITE_TTL = dt.timedelta(days=14)
#: Serializes ``invite_next`` so two admins cannot both pass the cap.
_INVITE_LOCK = 5510_0001
#: The unique constraint ``users.apple_sub`` got from ``ALTER TABLE ... ADD COLUMN ... UNIQUE``.
_APPLE_SUB_UNIQUE = "users_apple_sub_key"
# A user may sign in when active, or invited with an invite that has not lapsed. Queries that
# include this bind ``:now`` and ``:ttl``, and alias the users table as ``u``.
_CAN_SIGN_IN = """(u.status = 'active'
    OR (u.status = 'invited'
        AND u.invited_at > CAST(:now AS timestamptz) - CAST(:ttl AS interval)))"""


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


@dataclass(frozen=True)
class AccountSummary:
    email: str
    status: str
    apple_linked: bool
    #: ``(name, started, time_zone)`` of the user's listener, or None for a user with none.
    listener: tuple[str, bool, str] | None


def account_summary(conn: Connection, user_id: int) -> AccountSummary | None:
    """What ``GET /api/v1/me`` says about one user; None if the user does not exist."""
    row = conn.execute(
        text("""
            SELECT u.email, u.status, u.apple_sub IS NOT NULL AS apple_linked,
                   l.name, l.started_at IS NOT NULL AS started, l.time_zone
            FROM users u LEFT JOIN listeners l ON l.id = u.listener_id
            WHERE u.id = :u
        """),
        {"u": user_id},
    ).one_or_none()
    if row is None:
        return None
    listener = None if row.name is None else (row.name, row.started, row.time_zone)
    return AccountSummary(row.email, row.status, row.apple_linked, listener)


def find_user_id(conn: Connection, email: str) -> int | None:
    """The id of the user with this (normalized) email, for log lines that name the user."""
    return conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).scalar()


def request_signin(conn: Connection, email: str, *, now: dt.datetime) -> str | None:
    user_id = conn.execute(
        text(f"SELECT u.id FROM users u WHERE u.email = :e AND {_CAN_SIGN_IN}"),
        {"e": email, "now": now, "ttl": INVITE_TTL},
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
        text(f"""
            UPDATE signin_links l SET used_at = :now
            FROM users u
            WHERE l.token_hash = :h AND u.id = l.user_id
              AND l.used_at IS NULL AND l.expires_at > :now
              AND {_CAN_SIGN_IN}
            RETURNING l.user_id, l.token_hash, u.status
        """),
        {"h": wanted, "now": now, "ttl": INVITE_TTL},
    ).one_or_none()
    if row is None or not _same(row.token_hash, wanted):
        return None
    # Any link activates an invited user (decision 0007); an active user is left alone.
    if row.status == "invited":
        activate(conn, row.user_id, now=now)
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


def resolve_session(
    conn: Connection, token: str, *, kind: str | None = None, now: dt.datetime
) -> SessionUser | None:
    """The user a session token belongs to, renewing it on use.

    With ``kind`` given, a session of the other kind resolves to None: a web cookie is not a
    bearer token and the reverse (decision 0016).
    """
    wanted = _hash(token)
    row = conn.execute(
        text(f"""
            SELECT s.token_hash, s.last_seen_at, u.id, u.email, u.status, u.listener_id, u.is_admin
            FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = :h AND s.expires_at > :now AND {_CAN_SIGN_IN}
              AND (CAST(:kind AS text) IS NULL OR s.kind = :kind)
        """),
        {"h": wanted, "now": now, "ttl": INVITE_TTL, "kind": kind},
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


class NotInvited(Exception):  # noqa: N818
    """An Apple identity matches no account that may sign in."""


class AppleConflict(Exception):  # noqa: N818
    """An Apple identity and an account already point at different partners."""


def apple_signin(conn: Connection, identity: AppleIdentity, *, now: dt.datetime) -> int:
    """The id of the user an Apple identity signs in as (docs/specs/api.md, decision 0016).

    Apple never creates an account: a linked ``sub``, or a verified non-relay email that matches an
    invited or active user, and nothing else. A failed attempt writes nothing. An invite that has
    lapsed does not count, as on the web.
    """
    row = conn.execute(
        text(f"SELECT u.id, u.status FROM users u WHERE u.apple_sub = :sub AND {_CAN_SIGN_IN}"),
        {"sub": identity.sub, "now": now, "ttl": INVITE_TTL},
    ).one_or_none()
    if row is None and identity.email and identity.email_verified and not identity.private_relay:
        row = conn.execute(
            text(f"""
                SELECT u.id, u.status, u.apple_sub FROM users u
                WHERE u.email = :e AND {_CAN_SIGN_IN} FOR UPDATE
            """),
            {"e": identity.email, "now": now, "ttl": INVITE_TTL},
        ).one_or_none()
        # A row that already holds this sub is a first sign-in that raced ahead of us (step 4).
        if row is not None and row.apple_sub != identity.sub:
            if row.apple_sub is not None:
                raise AppleConflict
            # Held by a user who cannot sign in (a lapsed invite): not ours to take over.
            if conn.execute(
                text("SELECT 1 FROM users WHERE apple_sub = :sub"), {"sub": identity.sub}
            ).scalar():
                raise NotInvited
            try:
                with conn.begin_nested():
                    conn.execute(
                        text("UPDATE users SET apple_sub = :sub WHERE id = :u"),
                        {"sub": identity.sub, "u": row.id},
                    )
            except IntegrityError as exc:
                if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) != (
                    _APPLE_SUB_UNIQUE
                ):
                    raise
                # Another row took the sub first: sign in as it, if it may (step 1).
                row = conn.execute(
                    text(
                        "SELECT u.id, u.status FROM users u "
                        f"WHERE u.apple_sub = :sub AND {_CAN_SIGN_IN}"
                    ),
                    {"sub": identity.sub, "now": now, "ttl": INVITE_TTL},
                ).one_or_none()
    if row is None:
        raise NotInvited
    if row.status == "invited":
        activate(conn, row.id, now=now)
    return row.id


def link_apple(conn: Connection, user_id: int, identity: AppleIdentity) -> None:
    """Tie an Apple identity to a signed-in user. The identity's email is not stored."""
    holder = conn.execute(
        text("SELECT id FROM users WHERE apple_sub = :sub"), {"sub": identity.sub}
    ).scalar()
    if holder is not None:
        if holder != user_id:
            raise AppleConflict
        return
    current = conn.execute(
        text("SELECT apple_sub FROM users WHERE id = :u FOR UPDATE"), {"u": user_id}
    ).scalar()
    if current is not None:
        raise AppleConflict
    conn.execute(
        text("UPDATE users SET apple_sub = :sub WHERE id = :u"), {"sub": identity.sub, "u": user_id}
    )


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


# ── Waitlist, invites and the cap (EAR-55, docs/specs/waitlist.md) ──────────────────────────


@dataclass(frozen=True)
class Slots:
    cap: int
    active: int
    invited: int
    free: int


@dataclass(frozen=True)
class Invite:
    user_id: int
    email: str
    token: str


@dataclass(frozen=True)
class WaitlistEntry:
    user_id: int
    email: str
    requested_topics: tuple[str, ...]
    created_at: dt.datetime
    invited_at: dt.datetime | None


def activate(conn: Connection, user_id: int, *, now: dt.datetime) -> int | None:
    """Make an invited user active with an unstarted listener of their own; return its id.

    Does nothing (returns None) for any other status, so a second link never makes a second
    listener. The cap is not checked: the invite already holds the slot. No feed token is made
    here, since its raw value can be shown only once (EAR-58 makes it).
    """
    locked = conn.execute(
        text("SELECT id FROM users WHERE id = :u AND status = 'invited' FOR UPDATE"),
        {"u": user_id},
    ).scalar()
    if locked is None:
        return None
    listener_id = conn.execute(
        text("SELECT nextval(pg_get_serial_sequence('listeners', 'id'))")
    ).scalar_one()
    conn.execute(
        text("INSERT INTO listeners (id, name, started_at) VALUES (:id, :name, NULL)"),
        {"id": listener_id, "name": check_name(f"listener-{listener_id}")},
    )
    conn.execute(text("INSERT INTO profile (listener_id) VALUES (:id)"), {"id": listener_id})
    conn.execute(
        text("""
            UPDATE users SET status = 'active', listener_id = :l, activated_at = :now
            WHERE id = :u
        """),
        {"l": listener_id, "u": user_id, "now": now},
    )
    return listener_id


def join_waitlist(conn: Connection, email: str, topics: list[str], *, now: dt.datetime) -> None:
    """Add a waitlisted user; an email that already exists, in any status, is left unchanged."""
    keys = list(
        conn.execute(
            text("""
                SELECT key FROM topics
                WHERE enabled AND NOT beta AND key = ANY(:keys)
                ORDER BY position
            """),
            {"keys": list(topics)},
        ).scalars()
    )
    conn.execute(
        text("""
            INSERT INTO users (email, status, requested_topics, created_at)
            VALUES (:email, 'waitlisted', :topics, :now)
            ON CONFLICT (email) DO NOTHING
        """),
        {"email": email, "topics": keys, "now": now},
    )


def lapse_invites(conn: Connection, *, now: dt.datetime) -> int:
    """Send invited users whose invite is no longer live back to the waitlist.

    ``invited_at`` stays: it is history and puts them behind the never-invited.
    """
    return conn.execute(
        text("""
            UPDATE users SET status = 'waitlisted'
            WHERE status = 'invited'
              AND invited_at <= CAST(:now AS timestamptz) - CAST(:ttl AS interval)
        """),
        {"now": now, "ttl": INVITE_TTL},
    ).rowcount


def slots(conn: Connection, *, cap: int, now: dt.datetime) -> Slots:
    active, invited = conn.execute(
        text("""
            SELECT count(*) FILTER (WHERE status = 'active' AND listener_id IS NOT NULL),
                   count(*) FILTER (WHERE status = 'invited'
                       AND invited_at > CAST(:now AS timestamptz) - CAST(:ttl AS interval))
            FROM users
        """),
        {"now": now, "ttl": INVITE_TTL},
    ).one()
    return Slots(cap, active, invited, max(0, cap - active - invited))


# Never-invited first, then oldest first.
_ORDER = "ORDER BY (invited_at IS NOT NULL), created_at, id"


def invite_next(conn: Connection, n: int, *, cap: int, now: dt.datetime) -> list[Invite]:
    """Invite up to ``n`` waitlisted users, never past ``cap``. Mailing is the caller's job."""
    conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _INVITE_LOCK})
    lapse_invites(conn, now=now)
    take = min(n, slots(conn, cap=cap, now=now).free)
    if take < 1:
        return []
    rows = conn.execute(
        text(f"SELECT id, email FROM users WHERE status = 'waitlisted' {_ORDER} LIMIT :n"),
        {"n": take},
    ).all()
    invites = []
    for user_id, email in rows:
        token = secrets.token_urlsafe(32)
        conn.execute(
            text("UPDATE users SET status = 'invited', invited_at = :now WHERE id = :u"),
            {"now": now, "u": user_id},
        )
        conn.execute(
            text("""
                INSERT INTO signin_links (token_hash, user_id, purpose, expires_at)
                VALUES (:h, :u, 'invite', :exp)
            """),
            {"h": _hash(token), "u": user_id, "exp": now + INVITE_TTL},
        )
        invites.append(Invite(user_id, email, token))
    return invites


_WAITING = """
    status = 'waitlisted'
    OR (status = 'invited'
        AND invited_at <= CAST(:now AS timestamptz) - CAST(:ttl AS interval))
"""


def waitlist(conn: Connection, *, now: dt.datetime, limit: int) -> list[WaitlistEntry]:
    """The first ``limit`` waiting users (lapsed invites too), in invite order."""
    rows = conn.execute(
        text(f"""
            SELECT id, email, requested_topics, created_at, invited_at FROM users
            WHERE {_WAITING}
            {_ORDER}
            LIMIT :limit
        """),
        {"now": now, "ttl": INVITE_TTL, "limit": limit},
    ).all()
    return [WaitlistEntry(r[0], r[1], tuple(r[2]), r[3], r[4]) for r in rows]


def waitlist_count(conn: Connection, *, now: dt.datetime) -> int:
    """How many people ``waitlist`` would return without a limit."""
    return conn.execute(
        text(f"SELECT count(*) FROM users WHERE {_WAITING}"), {"now": now, "ttl": INVITE_TTL}
    ).scalar_one()


def topic_demand(conn: Connection, *, now: dt.datetime | None = None) -> list[tuple[str, str, int]]:
    """``(key, name, count)`` for each topic waitlisted users asked for, most wanted first.

    With ``now``, an invited user whose invite has lapsed counts too, as the waitlist shows them.
    """
    return [
        (r[0], r[1], r[2])
        for r in conn.execute(
            text("""
                SELECT t.key, t.name, count(*) AS n
                FROM users u CROSS JOIN LATERAL unnest(u.requested_topics) AS k(key)
                JOIN topics t ON t.key = k.key
                WHERE u.status = 'waitlisted'
                   OR (u.status = 'invited' AND CAST(:now AS timestamptz) IS NOT NULL
                       AND u.invited_at <= CAST(:now AS timestamptz) - CAST(:ttl AS interval))
                GROUP BY t.key, t.name, t.position
                ORDER BY n DESC, t.position
            """),
            {"now": now, "ttl": INVITE_TTL},
        ).all()
    ]


def offered_topics(conn: Connection) -> list[tuple[str, str]]:
    """``(key, name)`` of each topic the waitlist form offers: enabled, not beta, catalog order."""
    return [
        (r[0], r[1])
        for r in conn.execute(
            text("SELECT key, name FROM topics WHERE enabled AND NOT beta ORDER BY position")
        ).all()
    ]


def topic_names(conn: Connection) -> list[tuple[str, str, bool]]:
    """``(key, name, enabled)`` of every topic, for showing stored keys as names."""
    return [
        (r[0], r[1], r[2])
        for r in conn.execute(text("SELECT key, name, enabled FROM topics")).all()
    ]
