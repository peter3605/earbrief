"""EAR-B26b: the JSON API's topics, rules, episodes, ratings and feed link (docs/specs/api.md).

Covers: every route's reply and each error code in the spec's table through ``TestClient``; the 404
for no bearer, a bad one, a web session token and a user with no listener, on every new route;
topics (catalog order, ``chosen``, unknown keys dropped, ``no_topics``); rules (listing with the
web's wording, add through a stub model, ``empty``, ``too_long``, the sixth add in an hour is 429
with no model call, toggling, a rule that is not this listener's, a non-digit id); episodes (the
list, the detail with chapters, ratings and a source per story, signed absolute URLs, relative ones
without ``PUBLIC_BASE_URL``, the signed audio serving the file); ratings (1 and -1, 0 is 422, the
latest press wins); the feed link (works, the old one in its grace period, 404 when the feed is
off); listener isolation (EI-4); logs (EI-8); and the committed schema.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import accounts, feed_tokens, listeners, preferences
from earbrief.llm import OfflineLLMClient
from earbrief.web import api, media
from earbrief.web.app import WebConfig
from test_api import (
    API,
    B26A_PATHS,
    B26B_PATHS,
    B26C_PATHS,
    B28A_PATHS,
    B52_PATHS,
    EMAIL,
    Api,
    listener_user,
    make_user,
)
from test_apple import AUD, NOW
from test_multi_listener import owned_by
from test_onboarding import seed_catalog, topics_of
from test_player import SPANS, segment_ids
from test_tts import scripted_episode
from test_web import BASE, published, timed

OTHER = "bea@example.test"
KEY = "k" * 32
DAY = dt.date(2026, 11, 6)


class World:
    """Two started listeners, each with a bearer token, behind one site and a stub model."""

    site: Api
    llm: OfflineLLMClient
    ada: int
    bea: int
    ada_user: int
    ada_token: str
    bea_token: str

    @property
    def conn(self) -> Connection:
        return self.site.conn

    @property
    def client(self):
        return self.site.client

    def hdr(self, who: str = "ada") -> dict[str, str]:
        return self.site.bearer(self.ada_token if who == "ada" else self.bea_token)

    def get(self, path: str, who: str = "ada"):
        return self.client.get(API + path, headers=self.hdr(who))


def build(conn: Connection, tmp_path: Path, **over: object) -> World:
    seed_catalog(conn)
    world = World()
    world.site = Api(conn, tmp_path, apple_bundle_id=AUD, **({"media_signing_key": KEY} | over))
    world.llm = OfflineLLMClient(preferences.RESPONDERS)
    world.site.client.app.state.llm_client = world.llm
    _, world.ada = listener_user(conn, EMAIL, "ada")
    world.bea = listeners.create(conn, "bea").id
    bea_user = make_user(conn, OTHER, listener_id=world.bea)
    ada_user = conn.execute(
        text("SELECT id FROM users WHERE email = :e"), {"e": EMAIL}
    ).scalar_one()
    world.ada_user = ada_user
    world.ada_token = world.site.token_for(ada_user)
    world.bea_token = world.site.token_for(bea_user)
    return world


@pytest.fixture
def world(conn: Connection, tmp_path: Path) -> World:
    return build(conn, tmp_path)


def audio_config(world: World) -> WebConfig:
    return world.site.config


def episode_for(world: World, listener: int, day: dt.date = DAY, **kw: object) -> int:
    return owned_by(world.conn, published(world.conn, audio_config(world), day, **kw), listener)  # type: ignore[arg-type]


async def story_episode(world: World, new_source: NewSource, listener: int | None = None) -> int:
    eid = await scripted_episode(world.conn, new_source, stories=2)
    published(world.conn, audio_config(world), episode_id=eid)
    timed(world.conn, eid, SPANS)
    return owned_by(world.conn, eid, world.ada if listener is None else listener)


ROUTES = [
    ("GET", "/topics", None),
    ("PUT", "/topics", {"keys": ["world"]}),
    ("GET", "/rules", None),
    ("POST", "/rules", {"text": "less sport"}),
    ("PATCH", "/rules/1/0", {"active": False}),
    ("GET", "/episodes", None),
    ("GET", "/episodes/1", None),
    ("PUT", "/episodes/1/segments/1/rating", {"rating": 1}),
    ("POST", "/me/feed-link", None),
]


# ── Access ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_no_bearer_a_bad_one_or_a_web_token_is_401(
    world: World, method: str, path: str, body: object
) -> None:
    web = accounts.create_session(world.conn, world.ada_user, kind="web", now=NOW)
    for headers in ({}, world.site.bearer("nope"), world.site.bearer(web), {"Authorization": "x"}):
        r = world.client.request(method, API + path, json=body, headers=headers)
        assert r.status_code == 401 and r.json() == {"error": "unauthenticated"}, headers
        assert r.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_a_user_with_no_listener_is_404(world: World, method: str, path: str, body: object) -> None:
    token = world.site.token_for(make_user(world.conn, "lone@example.test"))
    r = world.client.request(method, API + path, json=body, headers=world.site.bearer(token))
    assert r.status_code == 404 and r.json() == {"error": "not_found"}


# ── Topics ─────────────────────────────────────────────────────────────────


def test_topics_are_listed_in_catalog_order_with_the_chosen_ones_marked(world: World) -> None:
    topics = world.get("/topics").json()["topics"]
    assert [t["key"] for t in topics] == ["world", "tech", "ai", "dc_local"]  # no beta, local, off
    assert topics[0] == {
        "key": "world",
        "name": "World news",
        "description": "About World news",
        "region": None,
        "region_name": None,
        "chosen": False,
        "section": {"key": "world", "label": "World"},
    }
    assert topics[3]["region"] == "dc" and topics[3]["region_name"]
    assert world.client.put(f"{API}/topics", json={"keys": ["tech"]}, headers=world.hdr()).json()
    chosen = {t["key"]: t["chosen"] for t in world.get("/topics").json()["topics"]}
    assert chosen == {"world": False, "tech": True, "ai": False, "dc_local": False}
    assert not any(t["chosen"] for t in world.get("/topics", "bea").json()["topics"])


def test_saving_topics_drops_unknown_keys_and_works_before_onboarding(world: World) -> None:
    world.conn.execute(
        text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": world.ada}
    )
    assert world.conn.execute(
        text("SELECT started_at IS NULL FROM listeners WHERE id = :l"), {"l": world.ada}
    ).scalar_one()
    r = world.client.put(
        f"{API}/topics",
        json={"keys": ["ai", "world", "health", "bogus", "dc_traffic_weather"]},
        headers=world.hdr(),
    )
    assert r.status_code == 200 and sorted(r.json()["keys"]) == ["ai", "world"]
    assert topics_of(world.conn, world.ada) == ["ai", "world"]
    assert topics_of(world.conn, world.bea) == []


@pytest.mark.parametrize("keys", [[], ["bogus"], ["health", "old"]])
def test_no_offered_topic_is_422_no_topics_and_changes_nothing(
    world: World, keys: list[str]
) -> None:
    world.client.put(f"{API}/topics", json={"keys": ["world"]}, headers=world.hdr())
    r = world.client.put(f"{API}/topics", json={"keys": keys}, headers=world.hdr())
    assert r.status_code == 422 and r.json() == {"error": "no_topics"}
    assert topics_of(world.conn, world.ada) == ["world"]


# ── Rules ──────────────────────────────────────────────────────────────────


def add_rule(world: World, text_: str, who: str = "ada"):
    return world.client.post(f"{API}/rules", json={"text": text_}, headers=world.hdr(who))


def test_adding_a_rule_stores_it_and_it_is_listed_with_the_webs_wording(world: World) -> None:
    r = add_rule(world, "less celebrity news")
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "saved" and body["rule_count"] == 1 and body["preference_id"]
    assert len(world.llm.requests) == 1
    [group] = world.get("/rules").json()["groups"]
    assert group["id"] == body["preference_id"] and group["text"] == "less celebrity news"
    assert group["from_signup"] is False and group["created_at"]
    [rule] = group["rules"]
    [(_, expected)] = preferences.submissions(world.conn, listener_id=world.ada)[0].rules
    assert rule == {"index": 0, "text": expected.plain(), "active": True}


def test_rules_come_newest_first(world: World) -> None:
    ids = [add_rule(world, f"less topic{n}").json()["preference_id"] for n in range(3)]
    assert [g["id"] for g in world.get("/rules").json()["groups"]] == ids[::-1]


def test_empty_and_too_long_text_are_422_with_no_model_call(world: World) -> None:
    r = add_rule(world, "   ")
    assert r.status_code == 422 and r.json() == {"error": "empty"}
    r = add_rule(world, "x" * (preferences.MAX_TEXT + 1))
    assert r.status_code == 422 and r.json() == {"error": "too_long"}
    assert world.llm.requests == []
    assert world.get("/rules").json() == {"groups": []}


def test_a_failed_parse_is_saved_as_unparsed(world: World) -> None:
    world.site.client.app.state.llm_client = None
    r = add_rule(world, "less sport")
    assert r.status_code == 201
    assert r.json()["status"] == "unparsed" and r.json()["rule_count"] == 0


def test_the_sixth_add_in_an_hour_is_429_with_no_model_call(world: World) -> None:
    for n in range(5):
        assert add_rule(world, f"less topic{n}").status_code == 201
    calls = len(world.llm.requests)
    r = add_rule(world, "less more")
    assert r.status_code == 429 and r.json() == {"error": "rate_limited"}
    assert len(world.llm.requests) == calls
    assert len(world.get("/rules").json()["groups"]) == 5
    assert add_rule(world, "less topic", "bea").status_code == 201  # the limit is per user
    world.site.clock.now = NOW + dt.timedelta(hours=1, minutes=1)
    assert add_rule(world, "less again").status_code == 201


def test_a_rule_is_toggled_off_and_on(world: World) -> None:
    pid = add_rule(world, "less celebrity news").json()["preference_id"]
    for active in (False, True):
        r = world.client.patch(f"{API}/rules/{pid}/0", json={"active": active}, headers=world.hdr())
        assert r.status_code == 204 and r.content == b""
        assert world.get("/rules").json()["groups"][0]["rules"][0]["active"] is active


def test_toggle_404s_for_another_listeners_rule_a_missing_index_and_non_digits(
    world: World,
) -> None:
    pid = add_rule(world, "less celebrity news").json()["preference_id"]
    for path in (f"/rules/{pid}/9", "/rules/999999/0", f"/rules/{pid}/x", "/rules/x/0",
                 f"/rules/{pid}/-1", f"/rules/{pid}/0.5"):  # fmt: skip
        r = world.client.patch(API + path, json={"active": False}, headers=world.hdr())
        assert r.status_code == 404 and r.json() == {"error": "not_found"}, path
    r = world.client.patch(f"{API}/rules/{pid}/0", json={"active": False}, headers=world.hdr("bea"))
    assert r.status_code == 404
    assert world.get("/rules").json()["groups"][0]["rules"][0]["active"] is True


# ── Episodes ───────────────────────────────────────────────────────────────


def test_the_list_holds_this_listeners_published_episodes_newest_first(world: World) -> None:
    older = episode_for(world, world.ada, DAY - dt.timedelta(days=1), duration_ms=61_999)
    newer = episode_for(world, world.ada, DAY)
    episode_for(world, world.bea, DAY - dt.timedelta(days=2))
    episode_for(world, world.ada, DAY - dt.timedelta(days=3), status="rendered")
    r = world.get("/episodes")
    assert r.status_code == 200
    assert r.json() == {
        "episodes": [
            {"id": newer, "date": "2026-11-06", "title": "Friday, 6 November 2026",
             "duration_s": 129, "stories": None},
            {"id": older, "date": "2026-11-05", "title": "Thursday, 5 November 2026",
             "duration_s": 61, "stories": None},
        ],
        "missed": None,
    }  # fmt: skip
    mine = {e["id"] for e in world.get("/episodes", "bea").json()["episodes"]}
    assert mine.isdisjoint({newer, older}) and len(mine) == 1


@pytest.mark.anyio
async def test_the_detail_has_chapters_ratings_sources_and_signed_absolute_urls(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    first, second = segment_ids(world.conn, eid)
    world.client.put(
        f"{API}/episodes/{eid}/segments/{second}/rating", json={"rating": -1}, headers=world.hdr()
    )
    r = world.get(f"/episodes/{eid}")
    assert r.status_code == 200
    body = r.json()
    sig = media.media_signature(KEY, world.ada, eid)
    assert body["audio_url"] == f"{BASE}/audio/{eid}.mp3?s={sig}"
    assert body["chapters_url"] == f"{BASE}/chapters/{eid}.json?s={sig}"
    day = world.conn.execute(
        text("SELECT episode_date FROM episodes WHERE id = :e"), {"e": eid}
    ).scalar_one()
    assert body["id"] == eid and body["date"] == day.isoformat() and body["duration_s"] == 129
    assert body["title"] == f"{day:%A}, {day.day} {day:%B %Y}"
    o, a, b, c = body["segments"]
    for plain in (o, c):
        assert plain["segment_id"] is None and plain["rating"] is None and plain["source"] is None
    assert [a["segment_id"], b["segment_id"]] == [first, second]
    assert [a["rating"], b["rating"]] == [None, -1]
    assert (o["start_s"], o["end_s"], b["start_s"], b["end_s"]) == (0, 4.6, 31.85, 60.6)
    assert a["source"]["title"] == a["title"] and a["source"]["url"].startswith("http")
    # The signed audio URL serves the file for that listener, and the chapters URL its chapters.
    audio = world.client.get(urlsplit(body["audio_url"])._replace(scheme="", netloc="").geturl())
    assert audio.status_code == 200 and audio.content.startswith(b"ID3")
    chapters = world.client.get(
        urlsplit(body["chapters_url"])._replace(scheme="", netloc="").geturl()
    )
    assert chapters.status_code == 200 and chapters.json()["chapters"]


def test_urls_are_unsigned_when_the_key_is_unset(conn: Connection, tmp_path: Path) -> None:
    world = build(conn, tmp_path, media_signing_key=None)
    eid = episode_for(world, world.ada)
    body = world.get(f"/episodes/{eid}").json()
    assert body["audio_url"] == f"{BASE}/audio/{eid}.mp3" and "s=" not in body["chapters_url"]
    assert body["segments"] == []


def test_urls_are_relative_and_the_route_still_answers_without_a_base_url(
    conn: Connection, tmp_path: Path
) -> None:
    # PUBLIC_BASE_URL unset turns sign-in (so the API) off, so lift that guard to reach the
    # handler: it must still answer, with paths the app resolves against its own API base (EI-11).
    world = build(conn, tmp_path, public_base_url=None)
    world.site.client.app.dependency_overrides[api.require_api] = lambda: None
    eid = episode_for(world, world.ada)
    r = world.get(f"/episodes/{eid}")
    sig = media.media_signature(KEY, world.ada, eid)
    assert r.status_code == 200
    assert r.json()["audio_url"] == f"/audio/{eid}.mp3?s={sig}"
    assert r.json()["chapters_url"] == f"/chapters/{eid}.json?s={sig}"
    assert world.client.get(r.json()["audio_url"]).status_code == 200


def test_missing_unpublished_no_audio_and_non_digit_episodes_are_404(world: World) -> None:
    draft = episode_for(world, world.ada, status="rendered")
    silent = episode_for(world, world.ada, DAY - dt.timedelta(days=1))
    world.conn.execute(text("UPDATE episodes SET audio_url = NULL WHERE id = :e"), {"e": silent})
    for eid in (draft, silent, 999_999_999, "abc", "1x", "-1", "1" * 19):
        r = world.get(f"/episodes/{eid}")
        assert r.status_code == 404 and r.json() == {"error": "not_found"}, eid


# ── Ratings ────────────────────────────────────────────────────────────────


def rate(world: World, eid: object, sid: object, rating: object, who: str = "ada"):
    return world.client.put(
        f"{API}/episodes/{eid}/segments/{sid}/rating",
        json={"rating": rating},
        headers=world.hdr(who),
    )


@pytest.mark.anyio
async def test_a_rating_is_saved_the_latest_press_wins_and_the_detail_shows_it(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    first, _ = segment_ids(world.conn, eid)
    for value in (1, -1):
        r = rate(world, eid, first, value)
        assert r.status_code == 200 and r.json() == {"segment_id": first, "rating": value}
    assert world.get(f"/episodes/{eid}").json()["segments"][1]["rating"] == -1
    stored = world.conn.execute(text("SELECT segment_id, rating FROM segment_ratings")).all()
    assert [tuple(s) for s in stored] == [(first, -1)]


@pytest.mark.anyio
async def test_other_ratings_are_422_and_unknown_segments_or_ids_are_404(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    first, _ = segment_ids(world.conn, eid)
    [open_] = segment_ids(world.conn, eid, "open")
    for bad in (0, 2, -2, "up", None):
        assert rate(world, eid, first, bad).status_code == 422, bad
    assert (
        world.client.put(
            f"{API}/episodes/{eid}/segments/{first}/rating", json={}, headers=world.hdr()
        ).status_code
        == 422
    )
    for e, s in [(eid, open_), (eid, 999_999_999), (999_999_999, first), (eid, "x"), ("x", first)]:
        r = rate(world, e, s, 1)
        assert r.status_code == 404 and r.json() == {"error": "not_found"}, (e, s)
    assert world.conn.execute(text("SELECT count(*) FROM segment_ratings")).scalar_one() == 0


# ── Feed link ──────────────────────────────────────────────────────────────


def test_a_new_feed_link_serves_the_feed_and_the_old_one_keeps_working(world: World) -> None:
    old = feed_tokens.rotate(world.conn, None, NOW, listener_id=world.ada).token
    r = world.client.post(f"{API}/me/feed-link", headers=world.hdr())
    assert r.status_code == 201 and r.headers["cache-control"] == "no-store"
    url = r.json()["feed_url"]
    assert list(r.json()) == ["feed_url"] and url.startswith(f"{BASE}/feed.xml?t=")
    token = url.split("t=")[1]
    assert token != old
    assert world.client.get("/feed.xml", params={"t": token}).status_code == 200
    assert world.client.get("/feed.xml", params={"t": old}).status_code == 200
    assert token not in json.dumps(world.get("/me").json())


def test_the_feed_link_is_404_when_the_feed_is_off_and_nothing_is_issued(
    conn: Connection, tmp_path: Path
) -> None:
    world = build(conn, tmp_path, feed_token=None)
    before = conn.execute(text("SELECT count(*) FROM feed_tokens")).scalar_one()
    r = world.client.post(f"{API}/me/feed-link", headers=world.hdr())
    assert r.status_code == 404 and r.json() == {"error": "not_found"}
    assert conn.execute(text("SELECT count(*) FROM feed_tokens")).scalar_one() == before


# ── Listener isolation (EI-4) ──────────────────────────────────────────────


@pytest.mark.anyio
async def test_a_second_listener_cannot_see_rate_or_toggle_the_firsts_things(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    first, _ = segment_ids(world.conn, eid)
    pid = add_rule(world, "less celebrity news").json()["preference_id"]
    other_episode = world.get(f"/episodes/{eid}", "bea")
    assert other_episode.status_code == 404 and "www-authenticate" not in other_episode.headers
    other_rating = rate(world, eid, first, 1, "bea")
    assert other_rating.status_code == 404 and "www-authenticate" not in other_rating.headers
    toggle = world.client.patch(
        f"{API}/rules/{pid}/0", json={"active": False}, headers=world.hdr("bea")
    )
    assert toggle.status_code == 404 and "www-authenticate" not in toggle.headers
    assert world.get("/episodes", "bea").json() == {"episodes": [], "missed": None}
    assert world.get("/rules", "bea").json() == {"groups": []}
    assert world.conn.execute(text("SELECT count(*) FROM segment_ratings")).scalar_one() == 0
    assert world.get("/rules").json()["groups"][0]["rules"][0]["active"] is True
    assert world.get(f"/episodes/{eid}").status_code == 200  # still hers


# ── Logs (EI-8) ────────────────────────────────────────────────────────────


def test_neither_the_bearer_nor_the_feed_token_is_logged(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    media.install_log_redaction()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    bearer = world.ada_token
    with caplog.at_level(logging.DEBUG):
        eid = episode_for(world, world.ada)
        url = world.client.post(f"{API}/me/feed-link", headers=world.hdr()).json()["feed_url"]
        feed_token = url.split("t=")[1]
        for method, path, body in [*ROUTES[:5], ("GET", f"/episodes/{eid}", None), *ROUTES[8:]]:
            world.client.request(method, API + path, json=body, headers=world.hdr())
            logging.getLogger("uvicorn.access").info(
                '%s - "%s %s HTTP/%s" %d', "203.0.113.7:5000", method, API + path, "1.1", 200
            )
        world.client.get("/feed.xml", params={"t": feed_token})
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d',
            "203.0.113.7:5000",
            "GET",
            f"/feed.xml?t={feed_token}",
            "1.1",
            200,
        )
        world.client.get(f"{API}/rules", headers=world.site.bearer("Zq9MARKERmarkerZq9"))
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "/api/v1/topics" in logged  # the access lines were captured
    for secret in (bearer, feed_token, "Zq9MARKERmarkerZq9", "203.0.113.7", EMAIL):
        assert secret not in logged
    assert "Authorization" not in logged and "Bearer" not in logged
    assert not re.search(r"t=[\w-]{20,}", logged)


# ── The schema ─────────────────────────────────────────────────────────────


def test_the_schema_holds_every_b26b_path(world: World) -> None:
    paths = world.client.get(f"{API}/openapi.json").json()["paths"]
    for path, ops in B26B_PATHS.items():
        assert set(paths[path]) == ops, path
    assert set(paths) == set(B26A_PATHS) | set(B26B_PATHS) | set(B26C_PATHS) | set(
        B28A_PATHS
    ) | set(B52_PATHS)
