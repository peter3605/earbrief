"""EAR-B26b, tester's additions: listener isolation (EI-4) past what the route tests cover.

Covers: a second listener cannot rate the first listener's story segment through its own episode
id; the second listener's media signature does not open the first listener's audio or chapters
from the API's URLs; a feed link issued to one listener serves only that listener's episodes and
leaves the other's feed link working; ratings of other JSON types are 422 and store nothing.
"""

from __future__ import annotations

import datetime as dt
from urllib.parse import urlsplit

import pytest
from sqlalchemy import text

from conftest import NewSource
from earbrief import feed_tokens
from earbrief.web import media
from test_api import API
from test_api_listener import DAY, KEY, World, episode_for, rate, story_episode, world  # noqa: F401
from test_apple import NOW
from test_player import segment_ids


@pytest.mark.anyio
async def test_a_second_listener_cannot_rate_the_firsts_segment_through_its_own_episode(
    world: World,  # noqa: F811
    new_source: NewSource,
) -> None:
    ada_episode = await story_episode(world, new_source)
    [first, _] = segment_ids(world.conn, ada_episode)
    bea_episode = episode_for(world, world.bea, DAY - dt.timedelta(days=1))
    r = rate(world, bea_episode, first, 1, "bea")
    assert r.status_code == 404 and r.json() == {"error": "not_found"}
    assert "www-authenticate" not in r.headers
    assert world.conn.execute(text("SELECT count(*) FROM segment_ratings")).scalar_one() == 0


@pytest.mark.anyio
async def test_another_listeners_signature_does_not_open_the_api_media_urls(
    world: World,  # noqa: F811
    new_source: NewSource,
) -> None:
    eid = await story_episode(world, new_source)
    body = world.get(f"/episodes/{eid}").json()
    ada_sig = media.media_signature(KEY, world.ada, eid)
    bea_sig = media.media_signature(KEY, world.bea, eid)
    for field in ("audio_url", "chapters_url"):
        path = urlsplit(body[field])._replace(scheme="", netloc="").geturl()
        assert world.client.get(path).status_code == 200
        forged = world.client.get(path.replace(ada_sig, bea_sig))
        assert forged.status_code == 404, field
        assert b"ID3" not in forged.content
        unsigned = world.client.get(path.split("?")[0])
        assert unsigned.status_code == 404, field


def test_a_feed_link_serves_only_its_own_listeners_episodes(world: World) -> None:  # noqa: F811
    ada_old = feed_tokens.rotate(world.conn, None, NOW, listener_id=world.ada).token
    ada_episode = episode_for(world, world.ada, DAY)
    bea_episode = episode_for(world, world.bea, DAY - dt.timedelta(days=1))
    r = world.client.post(f"{API}/me/feed-link", headers=world.hdr("bea"))
    assert r.status_code == 201
    token = r.json()["feed_url"].split("t=")[1]
    feed = world.client.get("/feed.xml", params={"t": token})
    assert feed.status_code == 200
    assert f"/audio/{bea_episode}.mp3" in feed.text
    assert f"/audio/{ada_episode}.mp3" not in feed.text
    ada_feed = world.client.get("/feed.xml", params={"t": ada_old})
    assert ada_feed.status_code == 200  # her link is untouched by his new one
    assert f"/audio/{ada_episode}.mp3" in ada_feed.text
    assert f"/audio/{bea_episode}.mp3" not in ada_feed.text


@pytest.mark.parametrize("bad", [False, "1", 1.5, [1], {"v": 1}])
def test_a_rating_that_is_not_one_or_minus_one_is_422_and_stores_nothing(
    world: World,  # noqa: F811
    bad: object,
) -> None:
    eid = episode_for(world, world.ada)
    r = rate(world, eid, 1, bad)
    assert r.status_code == 422, bad
    assert world.conn.execute(text("SELECT count(*) FROM segment_ratings")).scalar_one() == 0
