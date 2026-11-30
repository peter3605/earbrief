"""The feed token and its rotation (design section 12).

The token is the feed's only access control, so it has to be replaceable when
it leaks (a shared screenshot, a podcast app's sync). Replacing it outright
would break the listener's own subscription until they paste the new URL, so a
rotated-out token keeps working for :data:`GRACE` and then 404s like any other
wrong token.

``FEED_TOKEN`` in the environment is the first token and the feed's on/off
switch: with it unset there is no feed at all. Until the first rotation it is
the only valid token. A rotation cannot change the running container's
environment, so from then on the ``feed_tokens`` table decides, and the web
service reads it on every request.

Every token belongs to one listener (EAR-B11), and the token is how the web
service tells whose feed is being asked for. ``FEED_TOKEN`` is the primary
listener's; any other listener's tokens only ever live in the table.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
from dataclasses import dataclass

from sqlalchemy import Connection, text

from earbrief.listeners import PRIMARY

#: How long a rotated-out token keeps opening the feed.
GRACE = dt.timedelta(days=7)

#: Random bytes in a new token (design section 12).
TOKEN_BYTES = 32


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def resolve(
    conn: Connection, token: str | None, env_token: str | None, now: dt.datetime
) -> int | None:
    """Whose feed ``token`` opens at ``now``: a listener id, or None.

    Compares in constant time against every live token rather than looking the
    hash up, so the answer's timing says nothing about which tokens exist.
    ``env_token`` is the feed's on/off switch for every listener, and the
    primary listener's token until their first rotation.
    """
    if not (token and env_token):
        return None
    rows = conn.execute(text("SELECT listener_id, token_hash, expires_at FROM feed_tokens")).all()
    given = token_hash(token)
    found: int | None = None
    for listener_id, stored, expires_at in rows:
        live = expires_at is None or expires_at > now
        if hmac.compare_digest(given, bytes(stored)) and live:
            found = listener_id
    # Until the primary listener's first rotation, the environment's token is theirs.
    never_rotated = not any(listener_id == PRIMARY for listener_id, _, _ in rows)
    if never_rotated and hmac.compare_digest(token.encode(), env_token.encode()):
        found = PRIMARY
    return found


def is_valid(conn: Connection, token: str | None, env_token: str | None, now: dt.datetime) -> bool:
    """Whether ``token`` opens some listener's feed at ``now``."""
    return resolve(conn, token, env_token, now) is not None


class UnknownCurrentTokenError(Exception):
    """The first rotation needs the token it retires, and it was not given."""


@dataclass(frozen=True)
class Rotation:
    #: The new current token. Shown once; only its hash is stored.
    token: str
    #: When the token it replaced stops working; None when it replaced none.
    old_expires_at: dt.datetime | None


def rotate(
    conn: Connection, env_token: str | None, now: dt.datetime, *, listener_id: int = PRIMARY
) -> Rotation:
    """Issue ``listener_id`` a new current token; their current one expires ``GRACE`` from now.

    Runs in the caller's transaction. Tokens already retired keep their own,
    earlier, expiry: rotating twice does not extend a leaked token's life. A
    listener with no token yet (a new one) just gets one.
    """
    # Two rotations at once would each retire the current token and insert a
    # new one; the one-current index would fail the second. Serialize instead.
    conn.execute(text("LOCK TABLE feed_tokens IN SHARE ROW EXCLUSIVE MODE"))
    expires_at: dt.datetime | None = now + GRACE
    has_rows = conn.execute(
        text("SELECT EXISTS (SELECT 1 FROM feed_tokens WHERE listener_id = :listener)"),
        {"listener": listener_id},
    ).scalar_one()
    if not has_rows and listener_id == PRIMARY:
        # The live token is the service's FEED_TOKEN. Without it the table
        # would hold only the new token, and the old one would die at once
        # instead of after the grace period.
        if not env_token:
            raise UnknownCurrentTokenError(
                "FEED_TOKEN is unset: the first rotation must know the token it replaces"
            )
        conn.execute(
            text("""
                INSERT INTO feed_tokens (listener_id, token_hash, created_at, expires_at)
                VALUES (:listener, :hash, :now, :expires_at)
            """),
            {
                "listener": listener_id,
                "hash": token_hash(env_token),
                "now": now,
                "expires_at": expires_at,
            },
        )
    elif not has_rows:
        expires_at = None
    else:
        retired = conn.execute(
            text("""
                UPDATE feed_tokens SET expires_at = :expires_at
                WHERE listener_id = :listener AND expires_at IS NULL
            """),
            {"listener": listener_id, "expires_at": expires_at},
        ).rowcount
        if not retired:
            expires_at = None
    # Long-dead tokens are only clutter.
    conn.execute(text("DELETE FROM feed_tokens WHERE expires_at <= :now"), {"now": now})
    token = secrets.token_urlsafe(TOKEN_BYTES)
    conn.execute(
        text("""
            INSERT INTO feed_tokens (listener_id, token_hash, created_at)
            VALUES (:listener, :hash, :now)
        """),
        {"listener": listener_id, "hash": token_hash(token), "now": now},
    )
    return Rotation(token=token, old_expires_at=expires_at)
