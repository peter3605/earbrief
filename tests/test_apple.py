"""EAR-B26a: verifying a Sign in with Apple identity token (src/earbrief/apple.py).

Covers: a well-formed token; each rejection (wrong audience, issuer, expiry past the leeway, another
key, ``alg`` none and HS256, an unknown or missing ``kid``, a missing or wrong nonce, a missing
``sub``, missing required claims); the leeway on ``exp`` and ``iat``; ``email_verified`` and
``is_private_email`` as bool and as string; the private relay domain; and ``AppleKeys`` (one fetch,
a cache, a refetch on an unknown ``kid`` only after 60 s, a fetch error, and its one warning with no
token). A locally generated RSA key and a stub fetch: no network.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from earbrief.apple import (
    APPLE_ISSUER,
    AppleKeys,
    InvalidAppleToken,
    verify_identity_token,
)

AUD = "com.example.earbrief"
NONCE = "raw-nonce-value"
NOW = dt.datetime(2026, 12, 5, 12, 0, tzinfo=dt.UTC)
KID = "kid-1"

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwks(*pairs: tuple[str, Any]) -> dict[str, Any]:
    keys = []
    for kid, private in pairs:
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))
        keys.append({**jwk, "kid": kid, "alg": "RS256", "use": "sig"})
    return {"keys": keys}


class Fetch:
    def __init__(self, document: Any = None) -> None:
        self.document: Any = document or jwks((KID, KEY))
        self.calls = 0

    def __call__(self) -> dict[str, Any]:
        self.calls += 1
        if isinstance(self.document, Exception):
            raise self.document
        return self.document


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def claims(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "iss": APPLE_ISSUER,
        "aud": AUD,
        "exp": int(NOW.timestamp()) + 600,
        "iat": int(NOW.timestamp()) - 5,
        "sub": "001234.abcd",
        "nonce": hashlib.sha256(NONCE.encode()).hexdigest(),
        "email": "Ada@Example.test",
        "email_verified": True,
    }
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def sign(payload: dict[str, Any] | None = None, *, key: Any = KEY, kid: str | None = KID) -> str:
    headers = {"kid": kid} if kid else {}
    return jwt.encode(payload or claims(), key, algorithm="RS256", headers=headers)


def verify(token: str, keys: AppleKeys | None = None, **over: Any):
    kwargs: dict[str, Any] = {
        "keys": keys or AppleKeys(Fetch()),
        "audience": AUD,
        "nonce": NONCE,
        "now": NOW,
    }
    kwargs.update(over)
    return verify_identity_token(token, **kwargs)


def reason(token: str, **over: Any) -> str:
    with pytest.raises(InvalidAppleToken) as refused:
        verify(token, **over)
    return refused.value.reason


def test_a_well_formed_token_gives_the_identity_with_a_normalized_email() -> None:
    identity = verify(sign())
    assert identity.sub == "001234.abcd"
    assert identity.email == "ada@example.test"
    assert identity.email_verified is True and identity.private_relay is False


@pytest.mark.parametrize(
    ("payload", "why"),
    [
        (claims(aud="com.other.app"), "InvalidAudienceError"),
        (claims(iss="https://evil.example"), "InvalidIssuerError"),
        (claims(exp=int(NOW.timestamp()) - 120), "time"),
        (claims(iat=int(NOW.timestamp()) + 120), "time"),
        (claims(sub=None), "MissingRequiredClaimError"),
        (claims(sub=""), "sub"),
        (claims(exp=None), "MissingRequiredClaimError"),
        (claims(iat=None), "MissingRequiredClaimError"),
        (claims(aud=None), "MissingRequiredClaimError"),
        (claims(nonce=None), "nonce"),
        (claims(nonce=hashlib.sha256(b"another").hexdigest()), "nonce"),
        (claims(nonce=NONCE), "nonce"),  # the raw nonce, not its hash
    ],
)
def test_a_token_with_a_bad_claim_is_rejected(payload: dict[str, Any], why: str) -> None:
    assert reason(sign(payload)) == why


def test_a_token_signed_with_a_different_key_is_rejected() -> None:
    assert reason(sign(key=OTHER_KEY)) == "InvalidSignatureError"


def test_a_token_expired_inside_the_leeway_is_accepted() -> None:
    verify(sign(claims(exp=int(NOW.timestamp()) - 30)))


@pytest.mark.parametrize("alg", ["none", "HS256"])
def test_alg_none_and_hs256_are_rejected_before_any_key_is_used(alg: str) -> None:
    fetch = Fetch()
    secret = None if alg == "none" else "x" * 32
    token = jwt.encode(claims(), secret, algorithm=alg, headers={"kid": KID})
    assert reason(token, keys=AppleKeys(fetch)) == "header"
    assert fetch.calls == 0


def test_a_missing_kid_is_rejected() -> None:
    assert reason(sign(kid=None)) == "header"


def test_an_unknown_kid_is_rejected_after_a_refetch() -> None:
    fetch, clock = Fetch(), Clock()
    keys = AppleKeys(fetch, clock=clock)
    verify(sign(), keys)  # primes the cache
    clock.t += 61
    assert reason(sign(kid="rotated"), keys=keys) == "kid"
    assert fetch.calls == 2


def test_garbage_is_rejected() -> None:
    assert reason("not-a-jwt") == "header"


@pytest.mark.parametrize(
    ("verified", "private", "email", "expect_verified", "expect_private"),
    [
        (True, True, "x@y.test", True, True),
        ("true", "true", "x@y.test", True, True),
        ("false", "false", "x@y.test", False, False),
        (False, False, "x@y.test", False, False),
        ("true", None, "abc123@privaterelay.appleid.com", True, True),
        (None, None, None, False, False),
        ("yes", 1, "x@y.test", False, False),
    ],
)
def test_flags_are_read_as_bool_or_string(
    verified: Any, private: Any, email: str | None, expect_verified: bool, expect_private: bool
) -> None:
    identity = verify(sign(claims(email_verified=verified, is_private_email=private, email=email)))
    assert identity.email_verified is expect_verified
    assert identity.private_relay is expect_private
    assert identity.email == (email.lower() if email else None)


def test_keys_are_fetched_once_and_reused() -> None:
    fetch = Fetch()
    keys = AppleKeys(fetch, clock=Clock())
    for _ in range(3):
        verify(sign(), keys)
    assert fetch.calls == 1


def test_an_unknown_kid_refetches_only_when_the_last_fetch_is_over_a_minute_old() -> None:
    fetch, clock = Fetch(), Clock()
    keys = AppleKeys(fetch, clock=clock)
    verify(sign(), keys)
    clock.t += 59
    assert reason(sign(kid="new"), keys=keys) == "kid"
    assert fetch.calls == 1
    # Apple rotates: the new key appears and the old one stays for a while.
    fetch.document = jwks((KID, KEY), ("new", OTHER_KEY))
    clock.t += 2
    assert verify(sign(key=OTHER_KEY, kid="new"), keys).sub == "001234.abcd"
    assert fetch.calls == 2
    verify(sign(), keys)
    assert fetch.calls == 2


@pytest.mark.parametrize(
    "failure", [OSError("down"), {"nope": 1}, {"keys": [{"kid": "k", "kty": "RSA"}]}]
)
def test_a_fetch_error_or_bad_document_is_an_invalid_token(failure: Any) -> None:
    keys = AppleKeys(Fetch(failure), clock=Clock())
    assert reason(sign(), keys=keys) == "keys"


# EAR-B34: a failed key fetch leaves one warning naming the cause, and never a token.


@pytest.mark.parametrize(
    ("failure", "cause"),
    [
        (OSError("down"), "OSError"),
        ({"nope": 1}, "KeyError"),
        (
            httpx.HTTPStatusError(
                "bad", request=httpx.Request("GET", "https://x.test"), response=httpx.Response(503)
            ),
            "HTTPStatusError (HTTP 503)",
        ),
    ],
)
def test_a_failed_key_fetch_logs_one_warning_with_the_cause(
    failure: Any, cause: str, caplog: pytest.LogCaptureFixture
) -> None:
    token = sign()
    keys = AppleKeys(Fetch(failure), clock=Clock())
    with caplog.at_level(logging.DEBUG):
        assert reason(token, keys=keys) == "keys"
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert warnings[0].name == "earbrief.apple"
    assert cause in warnings[0].getMessage()
    assert token not in caplog.text and NONCE not in caplog.text
