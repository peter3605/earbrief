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
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
from dataclasses import dataclass

from sqlalchemy import Connection, text

#: How long a rotated-out token keeps opening the feed.
GRACE = dt.timedelta(days=7)

#: Random bytes in a new token (design section 12).
TOKEN_BYTES = 32


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def is_valid(conn: Connection, token: str | None, env_token: str | None, now: dt.datetime) -> bool:
    """Whether ``token`` opens the feed at ``now``.

    Compares in constant time against every live token rather than looking the
    hash up, so the answer's timing says nothing about which tokens exist.
    """
    if not (token and env_token):
        return False
    rows = conn.execute(text("SELECT token_hash, expires_at FROM feed_tokens")).all()
    if not rows:
        # Never rotated: the environment's token is the token.
        return hmac.compare_digest(token.encode(), env_token.encode())
    given = token_hash(token)
    ok = False
    for stored, expires_at in rows:
        live = expires_at is None or expires_at > now
        ok |= hmac.compare_digest(given, bytes(stored)) and live
    return ok


class UnknownCurrentTokenError(Exception):
    """The first rotation needs the token it retires, and it was not given."""


@dataclass(frozen=True)
class Rotation:
    #: The new current token. Shown once; only its hash is stored.
    token: str
    #: When the token it replaced stops working.
    old_expires_at: dt.datetime


def rotate(conn: Connection, env_token: str | None, now: dt.datetime) -> Rotation:
    """Issue a new current token; the current one expires ``GRACE`` from now.

    Runs in the caller's transaction. Tokens already retired keep their own,
    earlier, expiry: rotating twice does not extend a leaked token's life.
    """
    # Two rotations at once would each retire the current token and insert a
    # new one; the one-current index would fail the second. Serialize instead.
    conn.execute(text("LOCK TABLE feed_tokens IN SHARE ROW EXCLUSIVE MODE"))
    expires_at = now + GRACE
    has_rows = conn.execute(text("SELECT EXISTS (SELECT 1 FROM feed_tokens)")).scalar_one()
    if not has_rows:
        # The live token is the service's FEED_TOKEN. Without it the table
        # would hold only the new token, and the old one would die at once
        # instead of after the grace period.
        if not env_token:
            raise UnknownCurrentTokenError(
                "FEED_TOKEN is unset: the first rotation must know the token it replaces"
            )
        conn.execute(
            text("""
                INSERT INTO feed_tokens (token_hash, created_at, expires_at)
                VALUES (:hash, :now, :expires_at)
            """),
            {"hash": token_hash(env_token), "now": now, "expires_at": expires_at},
        )
    else:
        conn.execute(
            text("UPDATE feed_tokens SET expires_at = :expires_at WHERE expires_at IS NULL"),
            {"expires_at": expires_at},
        )
    # Long-dead tokens are only clutter.
    conn.execute(text("DELETE FROM feed_tokens WHERE expires_at <= :now"), {"now": now})
    token = secrets.token_urlsafe(TOKEN_BYTES)
    conn.execute(
        text("INSERT INTO feed_tokens (token_hash, created_at) VALUES (:hash, :now)"),
        {"hash": token_hash(token), "now": now},
    )
    return Rotation(token=token, old_expires_at=expires_at)
