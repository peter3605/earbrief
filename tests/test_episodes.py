"""EAR-B26b: the episodes service module (docs/specs/api.md, ``src/earbrief/episodes.py``).

Covers: ``published_episode`` (own, another listener's, unpublished, no audio); ``list_episodes``
(newest first, published with audio only, scoped to the listener, the limit); ``episode_segments``
(chapters in order, story segments with segment id, rating and lead source, open and sign-off
without); ``rate_segment`` (1 and -1 only, the latest press wins, a segment of another episode or a
non-story segment is NotFound, another listener's episode is NotFound).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import episodes, listeners
from earbrief.web.app import WebConfig
from test_multi_listener import owned_by
from test_player import SPANS, segment_ids
from test_tts import scripted_episode
from test_web import BASE, TOKEN, published, timed

DAY = dt.date(2026, 11, 6)


@pytest.fixture
def config(tmp_path: Path) -> WebConfig:
    return WebConfig(
        feed_token=TOKEN, public_base_url=BASE, audio_dir=tmp_path, admin_token="a" * 20
    )


@pytest.fixture
def ada(conn: Connection) -> int:
    return listeners.create(conn, "ada").id


@pytest.fixture
def bea(conn: Connection) -> int:
    return listeners.create(conn, "bea").id


@pytest.fixture
async def story_episode(
    conn: Connection, new_source: NewSource, config: WebConfig, ada: int
) -> int:
    """A timed, published episode of two stories, open and sign-off, owned by ``ada``."""
    episode_id = await scripted_episode(conn, new_source, stories=2)
    published(conn, config, episode_id=episode_id)
    timed(conn, episode_id, SPANS)
    return owned_by(conn, episode_id, ada)


def lead_sources(conn: Connection, episode_id: int) -> list[tuple[str, str]]:
    return [
        (r.title, r.url)
        for r in conn.execute(
            text("""
                SELECT i.title, r.url FROM segments s
                JOIN stories st ON st.id = s.story_id
                JOIN items i ON i.id = st.canonical_item_id
                JOIN raw_items r ON r.id = i.raw_item_id
                WHERE s.episode_id = :e AND s.kind = 'story' ORDER BY s.position
            """),
            {"e": episode_id},
        )
    ]


# ── published_episode ──────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_published_episode_is_the_listeners_own(
    conn: Connection, story_episode: int, ada: int
) -> None:
    episode = episodes.published_episode(conn, story_episode, ada)
    assert set(episode) == {"id", "episode_date", "audio_url", "duration_ms"}
    assert episode["id"] == story_episode


@pytest.mark.anyio
async def test_another_listeners_missing_and_unpublished_episodes_are_not_found(
    conn: Connection, config: WebConfig, story_episode: int, ada: int, bea: int
) -> None:
    for who, eid in [(bea, story_episode), (ada, 999_999_999)]:
        with pytest.raises(episodes.NotFound):
            episodes.published_episode(conn, eid, who)
    draft = owned_by(conn, published(conn, config, DAY, status="rendered"), ada)
    with pytest.raises(episodes.NotFound):
        episodes.published_episode(conn, draft, ada)


def test_an_episode_with_no_audio_is_not_found_when_audio_is_required(
    conn: Connection, config: WebConfig, ada: int
) -> None:
    eid = owned_by(conn, published(conn, config, DAY), ada)
    conn.execute(text("UPDATE episodes SET audio_url = NULL WHERE id = :e"), {"e": eid})
    assert episodes.published_episode(conn, eid, ada)["id"] == eid  # the web's behaviour
    with pytest.raises(episodes.NotFound):
        episodes.published_episode(conn, eid, ada, require_audio=True)
    with pytest.raises(episodes.NotFound):
        episodes.episode_segments(conn, eid, ada)


# ── list_episodes ──────────────────────────────────────────────────────────


def test_the_list_is_this_listeners_published_episodes_with_audio_newest_first(
    conn: Connection, config: WebConfig, ada: int, bea: int
) -> None:
    ids = [
        owned_by(conn, published(conn, config, DAY - dt.timedelta(days=n), duration_ms=d), ada)
        for n, d in [(0, 129_593), (2, 60_000), (1, 61_000)]
    ]
    owned_by(conn, published(conn, config, DAY - dt.timedelta(days=5)), bea)
    owned_by(conn, published(conn, config, DAY - dt.timedelta(days=6), status="rendered"), ada)
    no_audio = owned_by(conn, published(conn, config, DAY - dt.timedelta(days=7)), ada)
    conn.execute(text("UPDATE episodes SET audio_url = NULL WHERE id = :e"), {"e": no_audio})

    listed = episodes.list_episodes(conn, ada)

    assert [e.id for e in listed] == [ids[0], ids[2], ids[1]]
    assert listed[0].title == "Friday, 6 November 2026"
    assert listed[0].episode_date == DAY and listed[0].duration_ms == 129_593
    assert [e.id for e in episodes.list_episodes(conn, bea)] != [e.id for e in listed]
    assert len(episodes.list_episodes(conn, ada, limit=2)) == 2


def test_the_list_is_capped_at_fifty(conn: Connection, config: WebConfig, ada: int) -> None:
    for n in range(episodes.LIST_LIMIT + 3):
        owned_by(conn, published(conn, config, DAY - dt.timedelta(days=n)), ada)
    assert len(episodes.list_episodes(conn, ada)) == 50


# ── episode_segments ───────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_segments_are_the_chapters_with_story_ids_ratings_and_lead_sources(
    conn: Connection, story_episode: int, ada: int
) -> None:
    stories = segment_ids(conn, story_episode)
    episodes.rate_segment(conn, story_episode, ada, stories[1], -1)

    views = episodes.episode_segments(conn, story_episode, ada)

    assert [(v.start_s, v.end_s) for v in views] == [
        (0.0, 4.6),
        (4.6, 31.85),
        (31.85, 60.6),
        (60.6, 64.1),
    ]
    open_, first, second, signoff = views
    for plain in (open_, signoff):  # a non-story segment has no id, rating or source
        assert (plain.segment_id, plain.rating, plain.source) == (None, None, None)
    assert [first.segment_id, second.segment_id] == stories
    assert [first.rating, second.rating] == [None, -1]
    sources = lead_sources(conn, story_episode)
    assert [(v.source.title, v.source.url) for v in (first, second) if v.source] == sources
    assert [first.title, second.title] == [t for t, _ in sources]


@pytest.mark.anyio
async def test_another_listeners_episode_has_no_segments_to_show(
    conn: Connection, story_episode: int, bea: int
) -> None:
    with pytest.raises(episodes.NotFound):
        episodes.episode_segments(conn, story_episode, bea)


# ── rate_segment ───────────────────────────────────────────────────────────


def stored(conn: Connection) -> list[tuple[int, int]]:
    rows = conn.execute(text("SELECT segment_id, rating FROM segment_ratings ORDER BY segment_id"))
    return [tuple(r) for r in rows]


@pytest.mark.anyio
async def test_a_rating_is_one_or_minus_one_and_the_latest_press_wins(
    conn: Connection, story_episode: int, ada: int
) -> None:
    first, _ = segment_ids(conn, story_episode)
    for bad in (0, 2, -2):
        with pytest.raises(ValueError):
            episodes.rate_segment(conn, story_episode, ada, first, bad)
    assert stored(conn) == []
    episodes.rate_segment(conn, story_episode, ada, first, 1)
    episodes.rate_segment(conn, story_episode, ada, first, -1)
    assert stored(conn) == [(first, -1)]
    episodes.rate_segment(conn, story_episode, ada, first, 1)
    assert stored(conn) == [(first, 1)]


@pytest.mark.anyio
async def test_a_segment_of_another_episode_or_not_a_story_is_not_found(
    conn: Connection, story_episode: int, config: WebConfig, ada: int, bea: int
) -> None:
    [first, _] = segment_ids(conn, story_episode)
    [open_, *_] = segment_ids(conn, story_episode, "open")
    elsewhere = owned_by(conn, published(conn, config, DAY - dt.timedelta(days=1)), ada)
    for episode_id, segment in [(elsewhere, first), (story_episode, open_), (story_episode, 1)]:
        with pytest.raises(episodes.NotFound):
            episodes.rate_segment(conn, episode_id, ada, segment, 1)
    with pytest.raises(episodes.NotFound):  # another listener's episode
        episodes.rate_segment(conn, story_episode, bea, first, 1)
    assert stored(conn) == []
