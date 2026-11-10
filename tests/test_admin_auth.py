"""The admin page: its token guard, and what it shows with the token.

The guard tests need no database: a refused request must be refused before a
connection is opened, so they run against an app whose engine points nowhere.
The page tests render the real template against the rolled-back connection.
"""

from __future__ import annotations

import datetime as dt
import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, text

from conftest import NewSource
from earbrief.web import create_app
from earbrief.web.app import WebConfig, get_conn, get_today
from test_tts import DAY, scripted_episode

ADMIN = secrets.token_urlsafe(32)
FEED = secrets.token_urlsafe(32)

#: Any connection attempt against this fails, so a test that passes with it
#: proves the route never tried.
UNREACHABLE = create_engine("postgresql+psycopg://nobody@127.0.0.1:1/none")


def make_config(tmp_path: Path, admin_token: str | None = ADMIN) -> WebConfig:
    return WebConfig(
        feed_token=FEED,
        public_base_url="https://earbrief.example.test",
        audio_dir=tmp_path,
        admin_token=admin_token,
    )


def client_for(conn: Connection, config: WebConfig, today: dt.date = DAY) -> TestClient:
    app = create_app(config)

    def _conn() -> Iterator[Connection]:
        yield conn

    app.dependency_overrides[get_conn] = _conn
    app.dependency_overrides[get_today] = lambda: today
    return TestClient(app)


# ── The guard ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"t": ""},
        {"t": "wrong"},
        {"t": ADMIN[:-1]},
        {"t": FEED},  # the feed's token is not the admin's
    ],
    ids=["missing", "empty", "wrong", "prefix", "feed-token"],
)
def test_admin_without_the_admin_token_is_404(tmp_path: Path, params: dict[str, str]) -> None:
    app = create_app(make_config(tmp_path), engine=UNREACHABLE)
    with TestClient(app) as client:
        response = client.get("/admin", params=params)

    assert response.status_code == 404
    # The same body as a path that does not exist: nothing admits it is there.
    assert response.json() == client.get("/no-such-page").json()


def test_with_admin_token_unset_no_token_opens_it(tmp_path: Path) -> None:
    app = create_app(make_config(tmp_path, admin_token=None), engine=UNREACHABLE)
    with TestClient(app) as client:
        for params in ({}, {"t": ""}, {"t": "None"}, {"t": ADMIN}):
            assert client.get("/admin", params=params).status_code == 404


def test_admin_token_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN)
    assert WebConfig.from_env().admin_token == ADMIN
    monkeypatch.setenv("ADMIN_TOKEN", "")
    assert WebConfig.from_env().admin_token is None


def test_the_admin_token_does_not_open_the_feed(tmp_path: Path) -> None:
    app = create_app(make_config(tmp_path), engine=UNREACHABLE)
    with TestClient(app) as client:
        assert client.get("/feed.xml", params={"t": ADMIN}).status_code == 404


# ── The page ───────────────────────────────────────────────────────────────


def test_with_the_token_it_renders_the_page_and_the_sources(
    conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    new_source("Associated Wire", source_class="wire", trust_score=0.95)
    new_source("Small <Blog>", kind="rss", source_class="outlet", trust_score=0.6, enabled=False)

    with client_for(conn, make_config(tmp_path)) as client:
        response = client.get("/admin", params={"t": ADMIN})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    page = response.text
    assert "<title>earbrief admin</title>" in page
    assert DAY.isoformat() in page
    assert "No episode for today yet." in page
    assert "Associated Wire" in page
    # Autoescaped: a source name cannot inject markup.
    assert "Small &lt;Blog&gt;" in page
    assert "<Blog>" not in page
    # The admin token never echoes into the page it opened.
    assert ADMIN not in page


@pytest.mark.anyio
async def test_it_shows_todays_episode_and_its_stories(
    conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    episode_id = await scripted_episode(conn, new_source, stories=3)
    status = conn.execute(
        text("SELECT status FROM episodes WHERE id = :id"), {"id": episode_id}
    ).scalar_one()
    titles = (
        conn.execute(
            text("""
            SELECT i.title FROM segments s
            JOIN stories st ON st.id = s.story_id
            JOIN items i ON i.id = st.canonical_item_id
            WHERE s.episode_id = :id AND s.kind = 'story' ORDER BY s.position
        """),
            {"id": episode_id},
        )
        .scalars()
        .all()
    )

    with client_for(conn, make_config(tmp_path)) as client:
        page = client.get("/admin", params={"t": ADMIN}).text

    assert "No episode for today yet." not in page
    assert f'<span class="status">{status}</span>' in page
    assert len(titles) == 3
    for title in titles:
        assert title in page
    assert page.count('rel="noreferrer noopener">source</a>') == 3


@pytest.mark.anyio
async def test_another_days_episode_is_not_todays(
    conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    await scripted_episode(conn, new_source, stories=2)

    tomorrow = DAY + dt.timedelta(days=1)
    with client_for(conn, make_config(tmp_path), today=tomorrow) as client:
        page = client.get("/admin", params={"t": ADMIN}).text

    assert tomorrow.isoformat() in page
    assert "No episode for today yet." in page
