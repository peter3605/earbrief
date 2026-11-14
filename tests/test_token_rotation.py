"""Rotating the feed token (design section 12).

``python -m earbrief.admin rotate-feed-token`` issues a new token. The one it
replaces keeps opening the feed for seven days and then gets the same 404 as
any wrong token. The command runs here in the test's rolled-back transaction,
and the web app's clock is pinned through ``get_now`` to step across the grace
period.
"""

from __future__ import annotations

import datetime as dt
import secrets
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from earbrief import admin, feed_tokens
from earbrief.web import create_app
from earbrief.web.app import WebConfig, get_conn, get_now, get_today, get_tx
from test_tts import DAY
from test_web import published

OLD = secrets.token_urlsafe(32)
BASE = "https://earbrief.example.test"
ROTATED_AT = dt.datetime(2026, 11, 14, 9, 30, tzinfo=dt.UTC)


@pytest.fixture
def config(tmp_path: Path) -> WebConfig:
    return WebConfig(feed_token=OLD, public_base_url=BASE, audio_dir=tmp_path)


@pytest.fixture(autouse=True)
def service_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # The command runs where the service's FEED_TOKEN is set.
    monkeypatch.setenv("FEED_TOKEN", OLD)
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)


def client_at(conn: Connection, config: WebConfig, now: dt.datetime) -> TestClient:
    app = create_app(config)

    def _conn() -> Iterator[Connection]:
        yield conn

    app.dependency_overrides[get_conn] = _conn
    app.dependency_overrides[get_tx] = _conn
    app.dependency_overrides[get_now] = lambda: now
    app.dependency_overrides[get_today] = lambda: DAY
    return TestClient(app)


def feed_status(conn: Connection, config: WebConfig, token: str, now: dt.datetime) -> int:
    with client_at(conn, config, now) as client:
        return client.get("/feed.xml", params={"t": token}).status_code


def rotate(
    conn: Connection, capsys: pytest.CaptureFixture[str], now: dt.datetime = ROTATED_AT
) -> str:
    """Run the command in the test's transaction and return the token it printed."""

    @contextmanager
    def begin() -> Iterator[Connection]:
        with conn.begin_nested():
            yield conn

    capsys.readouterr()
    assert admin.main(["rotate-feed-token"], begin=begin, now=now) == 0
    out = capsys.readouterr()
    token = out.out.strip()
    assert token and "\n" not in token
    assert f"{BASE}/feed.xml?t={token}" in out.err
    return token


def test_the_command_issues_a_new_token_and_the_old_one_lasts_seven_days(
    conn: Connection, config: WebConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    published(conn, config)
    assert feed_status(conn, config, OLD, ROTATED_AT) == 200

    new = rotate(conn, capsys)

    assert new != OLD
    assert len(new) >= 43  # 32 random bytes, base64url
    just_after = ROTATED_AT + dt.timedelta(seconds=1)
    assert feed_status(conn, config, new, just_after) == 200
    assert feed_status(conn, config, OLD, just_after) == 200
    last_moment = ROTATED_AT + feed_tokens.GRACE - dt.timedelta(seconds=1)
    assert feed_status(conn, config, OLD, last_moment) == 200

    for after in (ROTATED_AT + feed_tokens.GRACE, ROTATED_AT + dt.timedelta(days=30)):
        assert feed_status(conn, config, OLD, after) == 404
        assert feed_status(conn, config, new, after) == 200


def test_an_expired_token_gets_the_same_404_as_an_unknown_path(
    conn: Connection, config: WebConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    published(conn, config)
    rotate(conn, capsys)

    with client_at(conn, config, ROTATED_AT + dt.timedelta(days=8)) as client:
        response = client.get("/feed.xml", params={"t": OLD})
        assert response.status_code == 404
        assert b"earbrief-episode" not in response.content
        assert response.json() == client.get("/no-such-page").json()


def test_rotating_again_does_not_extend_a_retired_token(
    conn: Connection, config: WebConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    second = rotate(conn, capsys)
    later = ROTATED_AT + dt.timedelta(days=5)
    third = rotate(conn, capsys, now=later)

    at_seven_days = ROTATED_AT + feed_tokens.GRACE
    assert feed_status(conn, config, OLD, at_seven_days) == 404
    assert feed_status(conn, config, second, at_seven_days) == 200
    assert feed_status(conn, config, third, at_seven_days) == 200
    assert feed_status(conn, config, second, later + feed_tokens.GRACE) == 404
    assert feed_status(conn, config, third, later + feed_tokens.GRACE) == 200


def test_the_feedback_page_follows_the_rotation(
    conn: Connection, config: WebConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    episode = published(conn, config)
    new = rotate(conn, capsys)

    def status(token: str, now: dt.datetime) -> int:
        with client_at(conn, config, now) as client:
            return client.get("/feedback", params={"e": episode, "t": token}).status_code

    assert status(OLD, ROTATED_AT + dt.timedelta(days=6)) == 200
    assert status(OLD, ROTATED_AT + feed_tokens.GRACE) == 404
    assert status(new, ROTATED_AT + feed_tokens.GRACE) == 200


def test_only_hashes_are_stored(
    conn: Connection, config: WebConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    new = rotate(conn, capsys)

    rows = conn.execute(text("SELECT token_hash, expires_at FROM feed_tokens")).all()
    stored = {bytes(h): expires_at for h, expires_at in rows}
    assert stored == {
        feed_tokens.token_hash(OLD): ROTATED_AT + feed_tokens.GRACE,
        feed_tokens.token_hash(new): None,
    }


def test_an_unset_feed_token_still_serves_no_feed_after_a_rotation(
    conn: Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    new = rotate(conn, capsys)
    for token, base in ((None, BASE), (OLD, None)):
        config = WebConfig(feed_token=token, public_base_url=base, audio_dir=tmp_path)
        assert feed_status(conn, config, new, ROTATED_AT) == 404


def test_the_first_rotation_refuses_without_the_token_it_replaces(
    conn: Connection, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("FEED_TOKEN")

    @contextmanager
    def begin() -> Iterator[Connection]:
        with conn.begin_nested():
            yield conn

    assert admin.main(["rotate-feed-token"], begin=begin, now=ROTATED_AT) == 2
    assert "FEED_TOKEN" in capsys.readouterr().err
    assert conn.execute(text("SELECT count(*) FROM feed_tokens")).scalar_one() == 0


def test_the_module_runs_as_a_command() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "earbrief.admin", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "rotate-feed-token" in result.stdout
