"""Signed audio and chapters URLs (EAR-40, docs/specs/media-urls.md).

With ``MEDIA_SIGNING_KEY`` set, ``/audio/<id>.mp3`` and ``/chapters/<id>.json`` answer
404 without the listener-and-episode signature, and the feed, ``/listen`` and
``/feedback`` emit signed links. Unset, everything is as before and ``s`` is
ignored. Covers: both routes (GET with and without Range; HEAD stays 405) refusing
no, wrong and other-episode or other-listener signatures with the unknown-id 404; the
feed's enclosure and chapters URLs resolving; the player's audio source; token rotation
leaving URLs alone; a second listener (EI-4) and their player; the demo sample fetched
for real; the chapters 404 matching an unknown id's; listen logging unchanged by
signing; and no signature or key in logs or the listens row (EI-8).
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import logging
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import feedparser
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from earbrief import feed_tokens
from earbrief.listeners import PRIMARY
from earbrief.web import media
from earbrief.web.app import WebConfig
from earbrief.web.sample import SAMPLE_DIR
from test_audio_range import SALT
from test_multi_listener import ENV_TOKEN, NOW, add_listener, client, listener_id, owned_by
from test_web import BASE, DAY, published

KEY = "k" * 40
AUDIO = b"ID3" + bytes(range(256)) * 40


@pytest.fixture(autouse=True)
def service_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEED_TOKEN", ENV_TOKEN)
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)


@pytest.fixture
def config(tmp_path: Path) -> WebConfig:
    return WebConfig(
        feed_token=ENV_TOKEN,
        public_base_url=BASE,
        audio_dir=tmp_path,
        listen_salt=SALT,
        media_signing_key=KEY,
    )


@pytest.fixture
def http(conn: Connection, config: WebConfig) -> Iterator[TestClient]:
    with client(conn, config) as c:
        yield c


def sig(listener: int, episode: int, key: str = KEY) -> str:
    return media.media_signature(key, listener, episode)


def path(url: str) -> str:
    parts = urlsplit(url)
    return parts.path + (f"?{parts.query}" if parts.query else "")


def two_listeners(conn, capsys, config) -> tuple[int, int, int, str]:
    """The primary's episode, the guest's episode, the guest's id and token."""
    token = add_listener(conn, capsys, "guest")
    guest = listener_id(conn, "guest")
    mine = published(conn, config, DAY)
    theirs = owned_by(conn, published(conn, config, DAY - dt.timedelta(days=1)), guest)
    return mine, theirs, guest, token


# ── The signature ──────────────────────────────────────────────────────────


def test_the_signature_is_128_bits_of_hex_and_depends_on_listener_episode_and_key() -> None:
    s = sig(1, 5)
    assert len(s) == 32 and int(s, 16) >= 0
    assert len({s, sig(2, 5), sig(1, 6), sig(1, 5, "other" * 8)}) == 4


def test_signed_media_path_is_unsigned_without_a_key(config: WebConfig) -> None:
    off = dataclasses.replace(config, media_signing_key=None)
    assert media.signed_media_path(off, "audio", 1, 7) == "/audio/7.mp3"
    assert media.signed_media_path(off, "chapters", 1, 7) == "/chapters/7.json"
    assert media.signed_media_path(config, "audio", 1, 7) == f"/audio/7.mp3?s={sig(1, 7)}"
    assert media.signed_media_path(config, "chapters", 1, 7) == f"/chapters/7.json?s={sig(1, 7)}"


# ── The routes ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("method", ["GET"])
@pytest.mark.parametrize("headers", [{}, {"Range": "bytes=0-9"}])
def test_audio_needs_the_episodes_own_signature(
    conn: Connection,
    capsys: pytest.CaptureFixture[str],
    config: WebConfig,
    http: TestClient,
    method: str,
    headers: dict[str, str],
) -> None:
    mine, theirs, guest, _ = two_listeners(conn, capsys, config)
    unknown = http.request(method, "/audio/999999.mp3", headers=headers)
    assert unknown.status_code == 404

    for query in (
        "",
        "?s=",
        "?s=wrong",
        f"?s={sig(PRIMARY_ID, theirs)}",  # right listener, other episode's id
        f"?s={sig(PRIMARY_ID, mine + 1000)}",
        f"?s={sig(guest, mine)}",  # another listener's signature
        f"?s={sig(PRIMARY_ID, mine)[:-1]}",
    ):
        refused = http.request(method, f"/audio/{mine}.mp3{query}", headers=headers)
        assert refused.status_code == 404, query
        assert refused.content == unknown.content
        assert refused.headers.get("content-type") == unknown.headers.get("content-type")
        assert set(refused.headers) == set(unknown.headers)

    ok = http.request(method, f"/audio/{mine}.mp3?s={sig(PRIMARY_ID, mine)}", headers=headers)
    assert ok.status_code == (206 if headers else 200)
    assert ok.headers["content-type"] == "audio/mpeg"
    if method == "GET":
        assert ok.content == (AUDIO[:10] if headers else AUDIO)
    if headers:
        assert ok.headers["content-range"] == f"bytes 0-9/{len(AUDIO)}"
    # The guest's own signature opens the guest's episode only.
    assert http.get(f"/audio/{theirs}.mp3?s={sig(guest, theirs)}").status_code == 200
    assert http.get(f"/audio/{theirs}.mp3?s={sig(PRIMARY_ID, theirs)}").status_code == 404


PRIMARY_ID = 1


def test_head_is_not_routed_before_or_after_signing(
    conn: Connection, config: WebConfig, http: TestClient
) -> None:
    # The audio route is GET-only today (HEAD is 405); signing leaves that as it was.
    episode = published(conn, config, DAY)
    assert http.head(f"/audio/{episode}.mp3").status_code == 405
    assert http.head(f"/audio/{episode}.mp3?s={sig(PRIMARY_ID, episode)}").status_code == 405


def test_chapters_need_the_episodes_own_signature(
    conn: Connection, capsys: pytest.CaptureFixture[str], config: WebConfig, http: TestClient
) -> None:
    mine, theirs, guest, _ = two_listeners(conn, capsys, config)
    unknown = http.get("/chapters/999999.json")
    assert unknown.status_code == 404

    for query in ("", "?s=wrong", f"?s={sig(guest, mine)}", f"?s={sig(PRIMARY_ID, theirs)}"):
        refused = http.get(f"/chapters/{mine}.json{query}")
        assert refused.status_code == 404, query
        assert refused.content == unknown.content

    ok = http.get(f"/chapters/{mine}.json?s={sig(PRIMARY_ID, mine)}")
    assert ok.status_code == 200
    assert ok.json()["version"]
    assert http.get(f"/chapters/{theirs}.json?s={sig(guest, theirs)}").status_code == 200
    assert http.get(f"/chapters/{theirs}.json?s={sig(PRIMARY_ID, theirs)}").status_code == 404


# ── The emitters ───────────────────────────────────────────────────────────


def feed_links(http: TestClient, token: str) -> tuple[feedparser.FeedParserDict, list[str]]:
    response = http.get("/feed.xml", params={"t": token})
    assert response.status_code == 200
    parsed = feedparser.parse(response.content)
    return parsed, [response.text]


def test_the_feed_emits_signed_urls_that_resolve_and_keeps_the_guid(
    conn: Connection, config: WebConfig, http: TestClient
) -> None:
    episode = published(conn, config, DAY)

    parsed, _ = feed_links(http, ENV_TOKEN)

    (entry,) = parsed.entries
    assert entry.id == f"earbrief-episode-{episode}"
    enclosure = entry.enclosures[0]["href"]
    assert enclosure == f"{BASE}/audio/{episode}.mp3?s={sig(PRIMARY_ID, episode)}"
    assert http.get(path(enclosure)).status_code == 200
    assert http.get(path(enclosure), headers={"Range": "bytes=0-9"}).status_code == 206
    body = http.get("/feed.xml", params={"t": ENV_TOKEN}).text
    chapters = f"{BASE}/chapters/{episode}.json?s={sig(PRIMARY_ID, episode)}"
    assert chapters.replace("&", "&amp;") in body or chapters in body
    assert http.get(path(chapters)).status_code == 200


def test_the_player_audio_source_is_signed_and_resolves(
    conn: Connection, config: WebConfig, http: TestClient
) -> None:
    episode = published(conn, config, DAY)

    page = http.get(f"/listen/{episode}", params={"t": ENV_TOKEN})

    assert page.status_code == 200
    assert f'src="/audio/{episode}.mp3?s={sig(PRIMARY_ID, episode)}"' in page.text
    assert http.get(f"/audio/{episode}.mp3?s={sig(PRIMARY_ID, episode)}").status_code == 200


def test_the_feedback_page_links_no_unsigned_media(
    conn: Connection, config: WebConfig, http: TestClient
) -> None:
    episode = published(conn, config, DAY)

    page = http.get("/feedback", params={"e": episode, "t": ENV_TOKEN})

    assert page.status_code == 200
    for url in ("/audio/", "/chapters/"):
        assert all("s=" in line for line in page.text.splitlines() if url in line), (
            f"unsigned {url} link"
        )


def test_rotating_the_feed_token_does_not_change_the_signed_urls(
    conn: Connection, config: WebConfig, http: TestClient
) -> None:
    episode = published(conn, config, DAY)
    before = feedparser.parse(http.get("/feed.xml", params={"t": ENV_TOKEN}).content)

    new = feed_tokens.rotate(conn, ENV_TOKEN, NOW).token
    after = feedparser.parse(http.get("/feed.xml", params={"t": new}).content)

    assert before.entries[0].enclosures[0]["href"] == after.entries[0].enclosures[0]["href"]
    assert f"s={sig(PRIMARY_ID, episode)}" in after.entries[0].enclosures[0]["href"]


def test_a_second_listeners_feed_is_signed_for_them_only(
    conn: Connection, capsys: pytest.CaptureFixture[str], config: WebConfig, http: TestClient
) -> None:
    mine, theirs, guest, token = two_listeners(conn, capsys, config)

    parsed = feedparser.parse(http.get("/feed.xml", params={"t": token}).content)

    (entry,) = parsed.entries
    url = entry.enclosures[0]["href"]
    assert parse_qs(urlsplit(url).query)["s"] == [sig(guest, theirs)]
    assert http.get(path(url)).status_code == 200
    # Neither signature opens the other listener's episode.
    primary_s = sig(PRIMARY_ID, mine)
    assert http.get(f"/audio/{theirs}.mp3?s={primary_s}").status_code == 404
    assert http.get(f"/audio/{mine}.mp3?s={sig(guest, theirs)}").status_code == 404
    assert http.get(f"/chapters/{mine}.json?s={sig(guest, mine)}").status_code == 404


# ── Key unset ──────────────────────────────────────────────────────────────


def test_without_a_key_urls_are_unsigned_and_s_is_ignored(
    conn: Connection, config: WebConfig, caplog: pytest.LogCaptureFixture
) -> None:
    off = dataclasses.replace(config, media_signing_key=None)
    episode = published(conn, off, DAY)

    with caplog.at_level(logging.WARNING), client(conn, off) as http:
        feed = http.get("/feed.xml", params={"t": ENV_TOKEN})
        for url in (f"/audio/{episode}.mp3", f"/audio/{episode}.mp3?s=junk"):
            assert http.get(url).status_code == 200
        assert http.get(f"/chapters/{episode}.json?s=junk").status_code == 200
        assert http.get(f"/chapters/{episode}.json").status_code == 200
        page = http.get(f"/listen/{episode}", params={"t": ENV_TOKEN})

    assert f'url="{BASE}/audio/{episode}.mp3"' in feed.text
    assert f'url="{BASE}/chapters/{episode}.json"' in feed.text
    assert f'src="/audio/{episode}.mp3"' in page.text
    assert "MEDIA_SIGNING_KEY is unset" in caplog.text


# ── Nothing secret is logged ───────────────────────────────────────────────


def test_a_signed_request_logs_the_listen_without_the_signature_or_key(
    conn: Connection, config: WebConfig, http: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    episode = published(conn, config, DAY)
    s = sig(PRIMARY_ID, episode)

    with caplog.at_level(logging.DEBUG):
        assert http.get(f"/audio/{episode}.mp3?s={s}", headers={"Range": "bytes=0-9"}).status_code
        http.get(f"/audio/{episode}.mp3?s=wrong")

    rows = conn.execute(
        text("SELECT * FROM listen_events WHERE episode_id = :e"), {"e": episode}
    ).mappings()
    rows = [dict(r) for r in rows]
    assert len(rows) == 1 and rows[0]["range_header"] == "bytes=0-9"
    assert not any(s in str(v) or KEY in str(v) for r in rows for v in r.values())
    # The test client's own httpx logger records the URL it requested; the app's records are
    # what matter.
    logged = "\n".join(r.getMessage() for r in caplog.records if r.name != "httpx")
    assert s not in logged and KEY not in logged and "wrong" not in logged


def test_the_access_log_filter_redacts_the_signature() -> None:
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4:5", "GET", "/audio/3.mp3?s=abc123&x=1", "1.1", 200), None,
    )  # fmt: skip

    media.RedactSignature().filter(record)

    assert "abc123" not in record.getMessage()
    assert "/audio/3.mp3?s=REDACTED&x=1" in record.getMessage()


# ── Added by the tester ────────────────────────────────────────────────────


def test_the_demo_sample_is_fetched_without_a_signature_when_the_key_is_set(
    http: TestClient,
) -> None:
    index = http.get("/")
    assert index.status_code == 200
    # Unconditional: the checked-in sample must be referenced and must serve.
    assert 'src="/static/sample/episode.mp3"' in index.text
    whole = http.get("/static/sample/episode.mp3")
    assert whole.status_code == 200
    assert whole.content == (SAMPLE_DIR / "episode.mp3").read_bytes()
    ranged = http.get("/static/sample/episode.mp3", headers={"Range": "bytes=0-9"})
    assert ranged.status_code == 206
    assert ranged.content == whole.content[:10]


def test_a_refused_chapters_request_looks_exactly_like_an_unknown_id(
    conn: Connection, config: WebConfig, http: TestClient
) -> None:
    episode = published(conn, config, DAY)
    unknown = http.get("/chapters/999999.json")
    for query in ("", "?s=", "?s=wrong", f"?s={media.media_signature(KEY, 2, episode)}"):
        refused = http.get(f"/chapters/{episode}.json{query}")
        assert refused.status_code == unknown.status_code == 404
        assert refused.content == unknown.content
        assert dict(refused.headers) == dict(unknown.headers)


def test_a_second_listeners_player_is_signed_for_them_and_the_primarys_is_not_theirs(
    conn: Connection, capsys: pytest.CaptureFixture[str], config: WebConfig, http: TestClient
) -> None:
    token = add_listener(conn, capsys, "guest")
    guest = listener_id(conn, "guest")
    mine = published(conn, config, DAY)
    theirs = owned_by(conn, published(conn, config, DAY.replace(day=DAY.day - 1)), guest)

    page = http.get(f"/listen/{theirs}", params={"t": token})

    assert page.status_code == 200
    src = f"/audio/{theirs}.mp3?s={media.media_signature(KEY, guest, theirs)}"
    assert f'src="{src}"' in page.text
    assert http.get(src).status_code == 200
    # Nothing of the primary's appears, and the guest cannot open the primary's player.
    assert media.media_signature(KEY, PRIMARY, mine) not in page.text
    assert http.get(f"/listen/{mine}", params={"t": token}).status_code == 404


_ROW = text("""
    SELECT event, position_ms, range_header, range_start, range_end, ua_hash, ip_hash,
           segment_id
    FROM listen_events WHERE episode_id = :e ORDER BY id
""")


def test_listen_logging_is_the_same_with_and_without_signing(
    conn: Connection, config: WebConfig
) -> None:
    off = dataclasses.replace(config, media_signing_key=None)
    signed_ep = published(conn, config, DAY)
    plain_ep = published(conn, config, DAY.replace(day=DAY.day - 1))
    headers = {"Range": "bytes=100-199", "User-Agent": "Overcast/1.0"}

    with client(conn, config) as on_http:
        s = media.media_signature(KEY, PRIMARY, signed_ep)
        assert on_http.get(f"/audio/{signed_ep}.mp3?s={s}", headers=headers).status_code == 206
        assert on_http.get(f"/audio/{signed_ep}.mp3", headers=headers).status_code == 404
    with client(conn, off) as off_http:
        assert off_http.get(f"/audio/{plain_ep}.mp3", headers=headers).status_code == 206

    signed_rows = [dict(r) for r in conn.execute(_ROW, {"e": signed_ep}).mappings()]
    plain_rows = [dict(r) for r in conn.execute(_ROW, {"e": plain_ep}).mappings()]
    assert len(signed_rows) == 1  # the refused request logs nothing
    assert signed_rows == plain_rows


def test_without_a_key_an_unsigned_range_request_serves_as_before(
    conn: Connection, config: WebConfig
) -> None:
    off = dataclasses.replace(config, media_signing_key=None)
    episode = published(conn, off, DAY)
    with client(conn, off) as http:
        ranged = http.get(f"/audio/{episode}.mp3", headers={"Range": "bytes=0-9"})
        junk = http.get(f"/audio/{episode}.mp3?s=junk", headers={"Range": "bytes=0-9"})
    assert ranged.status_code == junk.status_code == 206
    assert ranged.content == junk.content
    assert ranged.headers["content-range"] == junk.headers["content-range"]
