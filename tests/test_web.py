"""The web surface: health, the private feed, and range-served audio.

The feed and audio tests run the real routes against the rolled-back test
connection (handed in through ``dependency_overrides``) and real files under
``tmp_path``. The audio is stand-in bytes: these routes serve a file as-is and
never decode it, and the audio itself is tests/test_publish.py's business.
"""

from __future__ import annotations

import datetime as dt
import re
import secrets
from collections.abc import Iterator
from pathlib import Path
from xml.etree import ElementTree as ET

import feedparser
import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.pool import NullPool

from conftest import NewSource
from earbrief import __version__, preferences
from earbrief.publish import PublishConfig, episode_audio_url
from earbrief.web import create_app
from earbrief.web import sample as samples
from earbrief.web.app import CHAPTERS_TYPE, FEED_LIMIT, PODCAST_NS, WebConfig, get_conn, get_tx
from test_tts import scripted_episode

BASE = "https://earbrief.example.test"
TOKEN = secrets.token_urlsafe(32)
DAY = dt.date(2026, 11, 6)


def test_healthz_reports_ok_and_the_running_version() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_create_app_returns_a_fresh_instance_each_call() -> None:
    assert create_app() is not create_app()


# ── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def config(tmp_path: Path) -> WebConfig:
    return WebConfig(feed_token=TOKEN, public_base_url=BASE, audio_dir=tmp_path)


def client_for(conn: Connection, config: WebConfig) -> TestClient:
    app = create_app(config)

    def _conn() -> Iterator[Connection]:
        yield conn

    app.dependency_overrides[get_conn] = _conn
    app.dependency_overrides[get_tx] = _conn
    return TestClient(app)


@pytest.fixture
def client(conn: Connection, config: WebConfig) -> Iterator[TestClient]:
    with client_for(conn, config) as client:
        yield client


def published(
    conn: Connection,
    config: WebConfig,
    day: dt.date = DAY,
    *,
    audio: bytes = b"ID3" + bytes(range(256)) * 40,
    duration_ms: int = 129_593,
    status: str = "published",
    episode_id: int | None = None,
) -> int:
    """A published episode row and its file on disk, as publish leaves them."""
    if episode_id is None:
        episode_id = conn.execute(
            text("""
                INSERT INTO episodes (episode_date, status)
                VALUES (:day, 'scripted') RETURNING id
            """),
            {"day": day},
        ).scalar_one()
    conn.execute(
        text("""
            UPDATE episodes
            SET status = :status, audio_url = :url, duration_ms = :ms,
                published_at = :at
            WHERE id = :id
        """),
        {
            "status": status,
            "url": episode_audio_url(episode_id),
            "ms": duration_ms,
            "at": dt.datetime.combine(day, dt.time(5, 30), tzinfo=dt.UTC),
            "id": episode_id,
        },
    )
    path = PublishConfig(audio_dir=config.audio_dir).episode_path(episode_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(audio)
    return episode_id


def parse(client: TestClient) -> feedparser.FeedParserDict:
    response = client.get("/feed.xml", params={"t": TOKEN})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/rss+xml")
    return feedparser.parse(response.content)


# ── The feed ───────────────────────────────────────────────────────────────


def test_the_feed_parses_cleanly_with_one_item_per_published_episode(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    ids = [published(conn, config, DAY - dt.timedelta(days=n)) for n in range(3)]
    published(conn, config, DAY - dt.timedelta(days=3), status="rendered")

    feed = parse(client)

    assert feed.bozo == 0, feed.get("bozo_exception")
    assert feed.version == "rss20"
    assert len(feed.entries) == 3
    hrefs = [entry.enclosures[0].href for entry in feed.entries]
    assert hrefs == [f"{BASE}/audio/{i}.mp3" for i in ids]


def test_each_item_has_an_enclosure_with_the_files_size_and_its_duration(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    audio = b"ID3" + b"\xff\xfb" * 5000
    episode_id = published(conn, config, audio=audio, duration_ms=428_400)

    (entry,) = parse(client).entries

    (enclosure,) = entry.enclosures
    assert enclosure.href == f"{BASE}/audio/{episode_id}.mp3"
    assert enclosure.type == "audio/mpeg"
    assert int(enclosure.length) == len(audio)
    assert entry.itunes_duration == "428"
    assert entry.title == "Friday, 6 November 2026"
    assert entry.id == f"earbrief-episode-{episode_id}"
    assert entry.published_parsed[:5] == (2026, 11, 6, 5, 30)


def test_the_channel_is_itunes_and_blocked_from_directories(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    published(conn, config)

    feed = parse(client)

    assert feed.namespaces.get("itunes") == "http://www.itunes.com/dtds/podcast-1.0.dtd"
    assert feed.feed.itunes_block == 1  # feedparser reads "Yes" as 1
    assert feed.feed.link == f"{BASE}/"


def test_each_item_links_its_chapters(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    episode_id = published(conn, config)

    response = client.get("/feed.xml", params={"t": TOKEN})

    root = ET.fromstring(response.content)
    (chapters,) = root.findall(f"channel/item/{{{PODCAST_NS}}}chapters")
    assert chapters.attrib == {
        "url": f"{BASE}/chapters/{episode_id}.json",
        "type": "application/json+chapters",
    }
    assert b'xmlns:podcast="https://podcastindex.org/namespace/1.0"' in response.content
    assert feedparser.parse(response.content).bozo == 0


def test_the_base_url_comes_from_config(conn: Connection, tmp_path: Path) -> None:
    config = WebConfig(
        feed_token=TOKEN, public_base_url="https://elsewhere.test/", audio_dir=tmp_path
    )
    episode_id = published(conn, config)

    with client_for(conn, config) as client:
        (entry,) = parse(client).entries

    assert entry.enclosures[0].href == f"https://elsewhere.test/audio/{episode_id}.mp3"


@pytest.mark.anyio
async def test_the_description_lists_the_stories_with_source_links(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig
) -> None:
    episode_id = await scripted_episode(conn, new_source, stories=3)
    published(conn, config, episode_id=episode_id)
    titles = conn.execute(
        text("""
            SELECT i.title FROM segments s
            JOIN stories st ON st.id = s.story_id
            JOIN items i ON i.id = st.canonical_item_id
            WHERE s.episode_id = :id ORDER BY s.position
        """),
        {"id": episode_id},
    ).scalars()

    (entry,) = parse(client).entries

    for n, title in enumerate(titles, start=1):
        assert f"{n}. {title}" in entry.summary
    assert entry.summary.count(">source</a>") == 3


def test_a_published_episode_whose_file_is_missing_is_left_out(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    kept = published(conn, config)
    gone = published(conn, config, DAY - dt.timedelta(days=1))
    PublishConfig(audio_dir=config.audio_dir).episode_path(gone).unlink()

    entries = parse(client).entries

    assert [e.id for e in entries] == [f"earbrief-episode-{kept}"]


def test_the_feed_lists_the_latest_episodes_only(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    for n in range(FEED_LIMIT + 2):
        published(conn, config, DAY - dt.timedelta(days=n), audio=b"x")

    entries = parse(client).entries

    assert len(entries) == FEED_LIMIT
    assert entries[0].title == "Friday, 6 November 2026"


def test_an_empty_feed_is_still_valid_rss(client: TestClient) -> None:
    feed = parse(client)

    assert feed.bozo == 0
    assert feed.entries == []


@pytest.mark.parametrize("params", [{}, {"t": ""}, {"t": "wrong"}, {"t": TOKEN[:-1]}])
def test_without_the_token_the_feed_is_a_404(
    conn: Connection, client: TestClient, config: WebConfig, params: dict[str, str]
) -> None:
    published(conn, config)

    response = client.get("/feed.xml", params=params)

    assert response.status_code == 404
    assert b"earbrief-episode" not in response.content


# A present but wrong token is checked against the rotated tokens in the
# database (tests/test_token_rotation.py), so only an absent one is refused
# without a connection.
@pytest.mark.parametrize("params", [{}, {"t": ""}])
def test_a_missing_token_is_refused_before_a_connection_is_opened(
    config: WebConfig, params: dict[str, str]
) -> None:
    app = create_app(config)

    def _no_conn() -> Iterator[Connection]:
        raise AssertionError("an unauthenticated request opened a connection")
        yield  # pragma: no cover - makes this a generator like get_conn

    app.dependency_overrides[get_conn] = _no_conn

    with TestClient(app) as client:
        assert client.get("/feed.xml", params=params).status_code == 404


@pytest.mark.parametrize(
    ("token", "base"),
    [(None, BASE), (TOKEN, None), (None, None)],
    ids=["no-token", "no-base", "neither"],
)
def test_an_unconfigured_app_serves_no_feed(
    conn: Connection, tmp_path: Path, token: str | None, base: str | None
) -> None:
    config = WebConfig(feed_token=token, public_base_url=base, audio_dir=tmp_path)

    with client_for(conn, config) as client:
        for params in ({}, {"t": ""}, {"t": TOKEN}):
            assert client.get("/feed.xml", params=params).status_code == 404


def test_config_reads_the_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("FEED_TOKEN", TOKEN)
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    monkeypatch.setenv("AUDIO_DIR", str(tmp_path))

    assert WebConfig.from_env() == WebConfig(
        feed_token=TOKEN, public_base_url=BASE, audio_dir=tmp_path
    )


# ── Audio ──────────────────────────────────────────────────────────────────


AUDIO = b"ID3\x03\x00" + bytes(range(256)) * 64


def test_a_range_request_gets_206_and_exactly_those_bytes(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    episode_id = published(conn, config, audio=AUDIO)

    response = client.get(f"/audio/{episode_id}.mp3", headers={"Range": "bytes=1000-4999"})

    assert response.status_code == 206
    assert response.content == AUDIO[1000:5000]
    assert response.headers["content-range"] == f"bytes 1000-4999/{len(AUDIO)}"
    assert response.headers["content-type"] == "audio/mpeg"


def test_an_open_ended_and_a_suffix_range_are_served(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    episode_id = published(conn, config, audio=AUDIO)
    url = f"/audio/{episode_id}.mp3"

    tail = client.get(url, headers={"Range": f"bytes={len(AUDIO) - 10}-"})
    suffix = client.get(url, headers={"Range": "bytes=-100"})

    assert (tail.status_code, tail.content) == (206, AUDIO[-10:])
    assert (suffix.status_code, suffix.content) == (206, AUDIO[-100:])


def test_without_a_range_the_whole_file_is_served_as_is(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    episode_id = published(conn, config, audio=AUDIO)

    response = client.get(f"/audio/{episode_id}.mp3")

    assert response.status_code == 200
    assert response.content == AUDIO
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["content-type"] == "audio/mpeg"


def test_a_range_past_the_end_is_416(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    episode_id = published(conn, config, audio=AUDIO)

    response = client.get(
        f"/audio/{episode_id}.mp3", headers={"Range": f"bytes={len(AUDIO) + 10}-"}
    )

    assert response.status_code == 416


def test_the_audio_url_in_the_feed_is_the_one_that_serves_the_file(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    published(conn, config, audio=AUDIO)
    (entry,) = parse(client).entries

    path = entry.enclosures[0].href.removeprefix(BASE)
    response = client.get(path, headers={"Range": "bytes=0-2"})

    assert (response.status_code, response.content) == (206, b"ID3")


def test_audio_of_an_episode_that_is_not_published_is_a_404(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    episode_id = published(conn, config, audio=AUDIO, status="rendered")

    assert client.get(f"/audio/{episode_id}.mp3").status_code == 404


@pytest.mark.parametrize(
    "name", ["999999.mp3", "abc.mp3", "1.wav", "..%2F..%2Fetc%2Fpasswd", "1.mp3.bak"]
)
def test_anything_but_a_published_episode_id_is_a_404(client: TestClient, name: str) -> None:
    assert client.get(f"/audio/{name}").status_code == 404


def test_a_published_row_without_its_file_is_a_404(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    episode_id = published(conn, config, audio=AUDIO)
    PublishConfig(audio_dir=config.audio_dir).episode_path(episode_id).unlink()

    assert client.get(f"/audio/{episode_id}.mp3").status_code == 404


# ── Chapters ───────────────────────────────────────────────────────────────


def timed(conn: Connection, episode_id: int, spans: list[tuple[int, int]]) -> None:
    """Give an episode's segments the timings TTS would have."""
    for position, (start, end) in enumerate(spans):
        conn.execute(
            text("""
                UPDATE segments SET start_ms = :start, end_ms = :end
                WHERE episode_id = :id AND position = :p
            """),
            {"start": start, "end": end, "id": episode_id, "p": position},
        )


@pytest.mark.anyio
async def test_chapters_are_the_segments_back_to_back_in_podcasting_2_json(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig
) -> None:
    episode_id = await scripted_episode(conn, new_source, stories=2)
    published(conn, config, episode_id=episode_id)
    timed(conn, episode_id, [(0, 4_000), (4_600, 31_250), (31_850, 60_000), (60_600, 64_100)])
    headlines = (
        conn.execute(
            text("""
            SELECT i.title FROM segments s
            JOIN stories st ON st.id = s.story_id
            JOIN items i ON i.id = st.canonical_item_id
            WHERE s.episode_id = :id ORDER BY s.position
        """),
            {"id": episode_id},
        )
        .scalars()
        .all()
    )

    response = client.get(f"/chapters/{episode_id}.json")

    assert response.status_code == 200
    assert response.headers["content-type"] == CHAPTERS_TYPE
    document = response.json()
    assert document["version"] == "1.2.0"
    assert document["title"] == "Sunday, 8 November 2026"  # scripted_episode's day
    assert document["chapters"] == [
        {"startTime": 0.0, "endTime": 4.6, "title": "Open"},
        {"startTime": 4.6, "endTime": 31.85, "title": headlines[0]},
        {"startTime": 31.85, "endTime": 60.6, "title": headlines[1]},
        {"startTime": 60.6, "endTime": 64.1, "title": "Sign-off"},
    ]


def test_the_chapters_url_in_the_feed_is_the_one_that_serves_them(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    published(conn, config)
    root = ET.fromstring(client.get("/feed.xml", params={"t": TOKEN}).content)
    url = root.find(f"channel/item/{{{PODCAST_NS}}}chapters").attrib["url"]

    response = client.get(url.removeprefix(BASE))

    assert response.status_code == 200
    assert response.json() == {"version": "1.2.0", "title": "Friday, 6 November 2026",
                               "chapters": []}  # fmt: skip


def test_chapters_of_an_episode_that_is_not_published_are_a_404(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    episode_id = published(conn, config, status="rendered")

    assert client.get(f"/chapters/{episode_id}.json").status_code == 404


@pytest.mark.parametrize("name", ["999999.json", "abc.json", "1.mp3", "1.json.bak"])
def test_anything_but_a_published_episodes_chapters_is_a_404(client: TestClient, name: str) -> None:
    assert client.get(f"/chapters/{name}").status_code == 404


# ── The public demo page ───────────────────────────────────────────────────

ADMIN = secrets.token_urlsafe(32)
SALT = secrets.token_urlsafe(32)


def every_secret_config(tmp_path: Path) -> WebConfig:
    return WebConfig(
        feed_token=TOKEN,
        public_base_url=BASE,
        audio_dir=tmp_path,
        listen_salt=SALT,
        admin_token=ADMIN,
    )


def test_the_home_page_is_public_and_has_the_player_and_the_trust_points(
    client: TestClient,
) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    page = response.text
    sample = samples.load()
    assert sample is not None
    assert f'<audio id="sample" controls preload="none" src="{sample.audio_path}">' in page
    assert 'id="trust-heading"' in page
    # One row per story, under its short title, in playing order; the open and sign-off are
    # not rows.
    assert sample.stories
    shown = re.findall(r'<span class="run__title">([^<]*)</span>', page)
    assert shown == [str(escape(c.short_title or c.title)) for c in sample.stories]
    # Public: indexable, unlike every token page.
    assert "noindex" not in page
    assert "noindex" not in response.headers.get("x-robots-tag", "")


def test_how_it_works_is_public_and_has_the_diagram_and_the_stages(client: TestClient) -> None:
    response = client.get("/how-it-works")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    page = response.text
    assert 'id="architecture-heading"' in page
    assert '<svg class="diagram"' in page
    assert 'id="how-heading"' in page
    assert "noindex" not in page
    assert "noindex" not in response.headers.get("x-robots-tag", "")


def test_the_sample_it_plays_is_served_with_range_support(client: TestClient) -> None:
    sample = samples.load()
    assert sample is not None
    whole = (samples.SAMPLE_DIR / samples.AUDIO_NAME).read_bytes()

    response = client.get(sample.audio_path, headers={"Range": "bytes=0-9"})

    assert response.status_code == 206
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.content == whole[:10]


def test_the_demo_page_needs_no_database(tmp_path: Path) -> None:
    # Nothing listens on port 1: any query would fail the request.
    engine = create_engine("postgresql+psycopg://nobody@127.0.0.1:1/none", poolclass=NullPool)

    with TestClient(create_app(every_secret_config(tmp_path), engine=engine)) as client:
        assert client.get("/").status_code == 200


@pytest.mark.anyio
async def test_no_secret_and_no_listening_data_reaches_the_demo_page(
    conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    config = every_secret_config(tmp_path)
    episode_id = await scripted_episode(conn, new_source, stories=2)
    published(conn, config, episode_id=episode_id)
    headlines = (
        conn.execute(
            text("""
                SELECT i.title FROM segments s
                JOIN stories st ON st.id = s.story_id
                JOIN items i ON i.id = st.canonical_item_id
                WHERE s.episode_id = :id AND s.kind = 'story'
            """),
            {"id": episode_id},
        )
        .scalars()
        .all()
    )
    typed = "less transfer gossip " + secrets.token_hex(8)
    preferences.store(conn, typed, [], episode_id=episode_id)

    with client_for(conn, config) as client:
        client.get(f"/audio/{episode_id}.mp3", headers={"Range": "bytes=0-99"})
        assert conn.execute(text("SELECT count(*) FROM listen_events")).scalar_one() > 0
        page = client.get("/").text

    for secret in (TOKEN, ADMIN, SALT):
        assert secret not in page
    for leaked in [*headlines, typed, f"/audio/{episode_id}.mp3", f"/chapters/{episode_id}"]:
        assert leaked not in page


# ── Show-notes links (EAR-37) ──────────────────────────────────────────────


def _note_links(client: TestClient, token: str) -> list[tuple[str, str]]:
    """The (text, href) of every link in each item's notes, parsed from the feed."""
    import html
    import re

    response = client.get("/feed.xml", params={"t": token})
    assert response.status_code == 200
    assert feedparser.parse(response.content).bozo == 0
    root = ET.fromstring(response.content)
    notes = root.findall("channel/item/description")
    assert notes
    out: list[tuple[str, str]] = []
    for note in notes:
        out += [
            (m.group(2), html.unescape(m.group(1)))
            for m in re.finditer(r'<a href="([^"]*)">([^<]*)</a>', note.text or "")
        ]
    return out


def test_the_notes_open_with_the_feedback_and_player_links(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    from urllib.parse import quote

    episode_id = published(conn, config)
    (entry,) = parse(client).entries
    token = quote(TOKEN, safe="")

    assert entry.summary.startswith(
        f'<a href="{BASE}/feedback?e={episode_id}&amp;t={token}">Rate this episode</a><br />\n'
        f'<a href="{BASE}/listen/{episode_id}?t={token}">Play in the browser</a>'
    )


@pytest.mark.anyio
async def test_the_links_come_before_the_story_list(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig
) -> None:
    published(conn, config, episode_id=await scripted_episode(conn, new_source, stories=2))

    (entry,) = parse(client).entries

    assert entry.summary.index("Play in the browser") < entry.summary.index("1. ")


def test_the_links_resolve_with_the_same_client(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    published(conn, config)
    hrefs = [href for _, href in _note_links(client, TOKEN)]

    assert len(hrefs) == 2
    for href in hrefs:
        assert href.startswith(BASE)
        assert client.get(href.removeprefix(BASE)).status_code == 200


def test_a_token_needing_escaping_still_gives_a_valid_url_in_valid_xml(
    conn: Connection, tmp_path: Path
) -> None:
    odd = 'a b&c"<d>+/'
    config = WebConfig(feed_token=odd, public_base_url=BASE, audio_dir=tmp_path)
    episode_id = published(conn, config)

    with client_for(conn, config) as http:
        response = http.get("/feed.xml", params={"t": odd})
        links = _note_links(http, odd)
        from urllib.parse import parse_qs, urlsplit

        assert response.status_code == 200
        feedback, player = (href for _, href in links)
        assert parse_qs(urlsplit(feedback).query) == {"e": [str(episode_id)], "t": [odd]}
        assert parse_qs(urlsplit(player).query) == {"t": [odd]}
        assert http.get(feedback.removeprefix(BASE)).status_code == 200
        assert http.get(player.removeprefix(BASE)).status_code == 200


# ── EAR-37, added by the tester ────────────────────────────────────────────


def test_every_item_opens_with_links_to_its_own_episode(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    from urllib.parse import quote

    ids = [published(conn, config, DAY - dt.timedelta(days=n)) for n in range(3)]
    token = quote(TOKEN, safe="")

    entries = parse(client).entries

    assert len(entries) == 3
    by_guid = {entry.id: entry.summary for entry in entries}
    for episode_id in ids:
        assert by_guid[f"earbrief-episode-{episode_id}"].startswith(
            f'<a href="{BASE}/feedback?e={episode_id}&amp;t={token}">Rate this episode</a>'
            f'<br />\n<a href="{BASE}/listen/{episode_id}?t={token}">Play in the browser</a>'
        )


def test_an_item_without_stories_still_opens_with_the_two_links_and_nothing_else_changes(
    conn: Connection, client: TestClient, config: WebConfig
) -> None:
    episode_id = published(conn, config)

    (item,) = ET.fromstring(client.get("/feed.xml", params={"t": TOKEN}).content).findall(
        "channel/item"
    )

    assert item.findtext("guid") == f"earbrief-episode-{episode_id}"
    assert item.find("enclosure").get("url") == BASE + episode_audio_url(episode_id)
    assert "Today's briefing." not in item.findtext("description")
    assert item.findtext("description").count("<a href=") == 2


def test_a_token_with_percent_and_non_ascii_characters_round_trips(
    conn: Connection, tmp_path: Path
) -> None:
    from urllib.parse import parse_qs, urlsplit

    odd = "100%é'<>&;#?=ü"
    config = WebConfig(feed_token=odd, public_base_url=BASE, audio_dir=tmp_path)
    episode_id = published(conn, config)

    with client_for(conn, config) as http:
        feedback, player = (href for _, href in _note_links(http, odd))
        assert parse_qs(urlsplit(feedback).query) == {"e": [str(episode_id)], "t": [odd]}
        assert parse_qs(urlsplit(player).query) == {"t": [odd]}
        assert urlsplit(player).path == f"/listen/{episode_id}"
        assert not urlsplit(feedback).fragment and not urlsplit(player).fragment
        assert http.get(feedback.removeprefix(BASE)).status_code == 200
        assert http.get(player.removeprefix(BASE)).status_code == 200


def test_the_demo_page_says_thumbs_are_the_signal_not_byte_ranges(client: TestClient) -> None:
    # EAR-25: podcast apps fetch the whole file, so ranges cannot show what was played.
    # EAR-61: the write-up moved to /how-it-works.
    page = client.get("/how-it-works").text.lower()

    assert "thumbs" in page
    assert "per episode" in page
    assert "which shows what was played" not in page
    assert "against the segments it covers" not in page
    assert "listening is the signal" not in page


def test_the_demo_pages_signal_step_names_thumbs_listen_and_episode_fetches_only(
    client: TestClient,
) -> None:
    # EAR-45: step 8 itself, not just somewhere on the page, says the signal is thumbs in /listen
    # and typed rules, and that fetches count per episode. Any wording that has byte ranges
    # showing playback again fails here.
    page = client.get("/how-it-works").text
    start = page.lower().index("the signal.</strong>")
    step = page[page.rindex("<li>", 0, start) : page.index("</li>", start)].lower()

    assert "thumbs" in step
    assert "/listen" in step
    assert "per episode" in step
    assert "rules" in step
    assert "keyed hashes" in step
    for claim in ("byte range", "against the segments", "shows what was played", "completion"):
        assert claim not in step, claim


def test_the_demo_pages_signal_step_does_not_say_less_is_recorded_than_is(
    client: TestClient,
) -> None:
    # EAR-45 review: listens.py writes a row for every audio request, so step 8 must say each
    # request is recorded, and must not claim it logs per-episode fetches "and nothing more".
    page = client.get("/how-it-works").text
    start = page.lower().index("the signal.</strong>")
    raw = page[page.rindex("<li>", 0, start) : page.index("</li>", start)]
    step = " ".join(raw.lower().split())

    assert "records each audio request" in step
    assert "nothing more" not in step
    assert "logs those fetches per episode" not in step
