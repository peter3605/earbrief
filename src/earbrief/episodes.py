"""A listener's published episodes: the list, one episode's chapters with sources and thumbs, and
rating a story (EAR-B26b, ``docs/specs/api.md``, design 18.11).

The player, the feedback page, both web rating routes and the JSON API all read and write through
here, so what an app shows and what a page shows cannot drift apart. Every query on episodes is
scoped by ``listener_id``; an episode that is missing, unpublished or another listener's is
:class:`NotFound`, the same answer for all three (EI-4).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, text

from earbrief.publish import chapters, episode_title, load_segments

LIST_LIMIT = 50


class NotFound(LookupError):  # noqa: N818 - the answer is a 404, not an error
    """The episode or segment is missing, not published, or not this listener's."""


@dataclass(frozen=True)
class EpisodeSummary:
    id: int
    episode_date: dt.date
    title: str
    duration_ms: int | None


@dataclass(frozen=True)
class Source:
    title: str
    url: str


@dataclass(frozen=True)
class SegmentView:
    #: ``segment_id``, ``rating`` and ``source`` are set for story segments only.
    segment_id: int | None
    title: str
    start_s: float
    end_s: float
    rating: int | None
    source: Source | None


_EPISODE = text("""
    SELECT id, episode_date, audio_url, duration_ms FROM episodes
    WHERE id = :id AND listener_id = :listener AND status = 'published'
""")

_LIST = text("""
    SELECT id, episode_date, duration_ms FROM episodes
    WHERE listener_id = :listener AND status = 'published' AND audio_url IS NOT NULL
    ORDER BY episode_date DESC, id DESC
    LIMIT :limit
""")

_RATED_SEGMENTS = text("""
    SELECT s.id, s.position, i.title, r.url, g.rating
    FROM segments s
    JOIN stories st ON st.id = s.story_id
    JOIN items i ON i.id = COALESCE(s.item_id, st.canonical_item_id)
    JOIN raw_items r ON r.id = i.raw_item_id
    LEFT JOIN segment_ratings g ON g.segment_id = s.id
    WHERE s.episode_id = :id AND s.kind = 'story'
    ORDER BY s.position
""")

_RATE = text("""
    INSERT INTO segment_ratings (segment_id, rating)
    SELECT s.id, :rating FROM segments s
    WHERE s.id = :segment_id AND s.episode_id = :episode_id AND s.kind = 'story'
    ON CONFLICT (segment_id) DO UPDATE SET rating = EXCLUDED.rating, updated_at = now()
    RETURNING segment_id
""")

_EPISODE_RATINGS = text("""
    SELECT g.segment_id, g.rating
    FROM segment_ratings g
    JOIN segments s ON s.id = g.segment_id
    WHERE s.episode_id = :id
""")


def published_episode(
    conn: Connection, episode_id: int, listener_id: int, *, require_audio: bool = False
) -> dict[str, Any]:
    """``listener_id``'s published episode (``id, episode_date, audio_url, duration_ms``).

    ``require_audio`` is for the API, which has nothing to play without it; the web pages have
    never required it and keep that.
    """
    row = conn.execute(_EPISODE, {"id": episode_id, "listener": listener_id}).mappings().first()
    if row is None or (require_audio and not row["audio_url"]):
        raise NotFound(episode_id)
    return dict(row)


def list_episodes(
    conn: Connection, listener_id: int, *, limit: int = LIST_LIMIT
) -> list[EpisodeSummary]:
    """This listener's published episodes that have audio, newest first."""
    rows = conn.execute(_LIST, {"listener": listener_id, "limit": limit}).all()
    return [
        EpisodeSummary(r.id, r.episode_date, episode_title(r.episode_date), r.duration_ms)
        for r in rows
    ]


def rated_stories(conn: Connection, episode_id: int) -> list[Any]:
    """The episode's story segments with headline, lead source url and rating (feedback page).

    Callers have already checked the episode is the listener's.
    """
    return list(conn.execute(_RATED_SEGMENTS, {"id": episode_id}).mappings().all())


def ratings(conn: Connection, episode_id: int) -> dict[int, int]:
    """``segment_id -> rating`` for the episode."""
    return dict(conn.execute(_EPISODE_RATINGS, {"id": episode_id}).tuples().all())


def episode_segments(conn: Connection, episode_id: int, listener_id: int) -> list[SegmentView]:
    """One view per chapter, in order, with each story's thumb and lead source."""
    published_episode(conn, episode_id, listener_id, require_audio=True)
    segments = [s for s in load_segments(conn, episode_id) if s.start_ms is not None]
    given = ratings(conn, episode_id)
    sources = {r["id"]: Source(r["title"], r["url"]) for r in rated_stories(conn, episode_id)}
    return [
        SegmentView(
            segment_id=s.id if s.kind == "story" else None,
            title=c.title,
            start_s=c.start_ms / 1000,
            end_s=c.end_ms / 1000,
            rating=given.get(s.id) if s.kind == "story" else None,
            source=sources.get(s.id) if s.kind == "story" else None,
        )
        for s, c in zip(segments, chapters(segments), strict=True)
    ]


def rate_segment(
    conn: Connection, episode_id: int, listener_id: int, segment_id: int, rating: int
) -> None:
    """Record a thumb (1 or -1) on one story segment of the listener's published episode.

    The latest press wins. ``ValueError`` for any other rating; :class:`NotFound` for an episode
    that is not the listener's or a segment that is not one of its stories.
    """
    if rating not in (-1, 1):
        raise ValueError(rating)
    published_episode(conn, episode_id, listener_id)
    params = {"segment_id": segment_id, "episode_id": episode_id, "rating": rating}
    if conn.execute(_RATE, params).first() is None:
        raise NotFound(segment_id)
