"""Verify a Sign in with Apple identity token (DESIGN 18.11, EAR-B26a).

``docs/specs/api.md`` and decision 0016. The iOS app sends the token Apple gave it and a nonce;
this module checks the signature against Apple's published keys, the audience (the app's bundle
id), the issuer, the times and the nonce, and returns who the token says the user is. Accounts
decides what that identity may do (:func:`earbrief.accounts.apple_signin`). The keys are fetched
through an injectable function and the clock is injected, so tests use a local key and no network.
Nothing here logs a token; ``InvalidAppleToken.reason`` is a short label (EI-8).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
import jwt

from earbrief.accounts import normalize_email

log = logging.getLogger(__name__)

APPLE_ISSUER = "https://appleid.apple.com"
APPLE_KEYS_URL = APPLE_ISSUER + "/auth/keys"
#: Clock skew allowed on ``exp`` and ``iat``.
LEEWAY_SECONDS = 60
#: An unknown ``kid`` triggers a refetch only when the last fetch is older than this.
REFETCH_AFTER_SECONDS = 60
RELAY_DOMAIN = "@privaterelay.appleid.com"
_REQUIRED = ["iss", "aud", "exp", "iat", "sub"]


class InvalidAppleToken(Exception):  # noqa: N818
    """Any reason an identity token is not acceptable. ``reason`` is a label, never the token."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class AppleIdentity:
    sub: str
    email: str | None
    email_verified: bool
    private_relay: bool


def default_fetch() -> dict[str, Any]:
    response = httpx.get(APPLE_KEYS_URL, timeout=5.0)
    response.raise_for_status()
    return response.json()


class AppleKeys:
    """Apple's signing keys by ``kid``: fetched on first use, refetched at most once a minute."""

    def __init__(
        self,
        fetch: Callable[[], dict[str, Any]] = default_fetch,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._fetch = fetch
        self._clock = clock
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at: float | None = None

    def _load(self) -> None:
        self._fetched_at = self._clock()
        try:
            document = self._fetch()
            keys = {k["kid"]: jwt.PyJWK(k) for k in document["keys"]}
        except Exception as exc:  # network, status, JSON or key errors: one answer
            status = (
                f" (HTTP {exc.response.status_code})"
                if isinstance(exc, httpx.HTTPStatusError)
                else ""
            )
            log.warning("apple keys not loaded: %s%s", type(exc).__name__, status)
            raise InvalidAppleToken("keys") from exc
        self._keys = keys

    def key(self, kid: str) -> jwt.PyJWK:
        if self._fetched_at is None:
            self._load()
        if kid not in self._keys and self._clock() - self._fetched_at >= REFETCH_AFTER_SECONDS:  # type: ignore[operator]
            self._load()
        try:
            return self._keys[kid]
        except KeyError:
            raise InvalidAppleToken("kid") from None


def _flag(value: object) -> bool:
    """Apple sends booleans as JSON booleans or as the strings ``"true"`` and ``"false"``."""
    return value is True or (isinstance(value, str) and value.strip().lower() == "true")


def verify_identity_token(
    token: str, *, keys: AppleKeys, audience: str, nonce: str, now: dt.datetime
) -> AppleIdentity:
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise InvalidAppleToken("header") from exc
    kid = header.get("kid")
    if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid:
        raise InvalidAppleToken("header")
    signing_key = keys.key(kid)
    try:
        # exp and iat are checked below against the injected ``now``; pyjwt reads the real clock.
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=audience,
            issuer=APPLE_ISSUER,
            options={
                "require": _REQUIRED,
                "verify_exp": False,
                "verify_iat": False,
                "verify_nbf": False,
            },
        )
    except jwt.PyJWTError as exc:
        raise InvalidAppleToken(type(exc).__name__) from exc
    stamp = now.timestamp()
    exp, iat = claims["exp"], claims["iat"]
    if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in (exp, iat)):
        raise InvalidAppleToken("time")
    if exp < stamp - LEEWAY_SECONDS or iat > stamp + LEEWAY_SECONDS:
        raise InvalidAppleToken("time")
    sub = claims["sub"]
    if not isinstance(sub, str) or not sub:
        raise InvalidAppleToken("sub")
    wanted = hashlib.sha256(nonce.encode()).hexdigest()
    given = claims.get("nonce")
    if not isinstance(given, str) or not hmac.compare_digest(given.encode(), wanted.encode()):
        raise InvalidAppleToken("nonce")
    raw_email = claims.get("email")
    email = normalize_email(raw_email) if isinstance(raw_email, str) else None
    private = _flag(claims.get("is_private_email")) or bool(email and email.endswith(RELAY_DOMAIN))
    return AppleIdentity(
        sub=sub,
        email=email,
        email_verified=_flag(claims.get("email_verified")),
        private_relay=private,
    )
