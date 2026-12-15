"""EAR-B26d, tester's probes: a failed bearer on /api/v1 is 401, everything else keeps its 404.

Covers: every operation in the served schema that takes a bearer answers 401 ``unauthenticated``
with ``WWW-Authenticate: Bearer`` when sent none or a bad one, and its schema entry declares the 401
(the schema is read, not a hand-kept list); with sign-in off every API path is 404 with no
``WWW-Authenticate``, with no bearer and with a bad one (EI-11); a user with no listener and a
non-digit id with a good bearer stay 404 ``not_found`` with no ``WWW-Authenticate`` (EI-4); the bad
token is in neither the 401 reply nor any log line (EI-8).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Connection

from test_api import API, AUD, Api, listener_user, make_user
from test_api import site as site

SECRET = "bad-bearer-0123456789abcdef"


def operations(site: Api) -> list[tuple[str, str, bool]]:
    """(method, path with ids filled, takes a bearer) for every operation the app serves."""
    paths = site.client.get(f"{API}/openapi.json").json()["paths"]
    found = []
    for path, ops in paths.items():
        for method, op in ops.items():
            filled = re.sub(r"\{[^}]+\}", "1", path)
            found.append((method.upper(), filled, bool(op.get("security"))))
    assert len(found) >= 19
    return found


def body_for(method: str) -> Any:
    return {} if method in ("POST", "PUT", "PATCH") else None


def test_every_bearer_operation_answers_401_without_a_good_bearer(site: Api) -> None:
    listener_user(site.conn)
    bearer_ops = [(m, p) for m, p, sec in operations(site) if sec]
    assert len(bearer_ops) >= 16
    for method, path in bearer_ops:
        for headers in ({}, site.bearer(SECRET)):
            r = site.client.request(method, path, json=body_for(method), headers=headers)
            assert r.status_code == 401, (method, path, headers, r.text)
            assert r.json() == {"error": "unauthenticated"}, (method, path)
            assert r.headers["www-authenticate"] == "Bearer", (method, path)


def test_every_bearer_operation_declares_the_401_in_the_schema(site: Api) -> None:
    paths = site.client.get(f"{API}/openapi.json").json()["paths"]
    for path, ops in paths.items():
        for method, op in ops.items():
            if op.get("security"):
                assert "401" in op["responses"], (method, path)
                schema = op["responses"]["401"]["content"]["application/json"]["schema"]
                assert schema == {"$ref": "#/components/schemas/ErrorOut"}, (method, path)


@pytest.mark.parametrize("missing", ["mailer", "listen_salt", "public_base_url"])
def test_with_signin_off_every_path_is_404_even_with_no_bearer(
    conn: Connection, tmp_path: Path, missing: str
) -> None:
    on = Api(conn, tmp_path, apple_bundle_id=AUD)
    ops = operations(on)
    off = Api(conn, tmp_path, apple_bundle_id=AUD, **{missing: None})
    assert not off.config.signin_on
    for method, path, _ in ops:
        if path.endswith("/openapi.json"):
            continue
        for headers in ({}, off.bearer(SECRET)):
            r = off.client.request(method, path, json=body_for(method), headers=headers)
            assert r.status_code == 404, (method, path, headers)
            assert "www-authenticate" not in r.headers, (method, path)


def test_a_user_with_no_listener_stays_404_with_no_challenge(site: Api) -> None:
    token = site.token_for(make_user(site.conn, "lone@example.test"))
    for method, path in (("GET", "/episodes"), ("GET", "/rules"), ("GET", "/topics")):
        r = site.client.request(method, API + path, headers=site.bearer(token))
        assert (r.status_code, r.json()) == (404, {"error": "not_found"}), path
        assert "www-authenticate" not in r.headers, path


def test_a_non_digit_id_with_a_good_bearer_stays_404_with_no_challenge(site: Api) -> None:
    uid, _ = listener_user(site.conn)
    headers = site.bearer(site.token_for(uid))
    r = site.client.get(f"{API}/episodes/abc", headers=headers)
    assert (r.status_code, r.json()) == (404, {"error": "not_found"})
    assert "www-authenticate" not in r.headers
    r = site.client.patch(f"{API}/rules/x/0", json={"active": False}, headers=headers)
    assert (r.status_code, r.json()) == (404, {"error": "not_found"})
    assert "www-authenticate" not in r.headers


def test_a_bad_bearer_is_in_neither_the_401_nor_the_logs(
    site: Api, caplog: pytest.LogCaptureFixture
) -> None:
    listener_user(site.conn)
    with caplog.at_level(logging.DEBUG):
        r = site.client.get(f"{API}/episodes", headers=site.bearer(SECRET))
    assert r.status_code == 401
    assert SECRET not in r.text
    assert all(SECRET not in v for v in r.headers.values())
    assert SECRET not in "\n".join(rec.getMessage() for rec in caplog.records)
