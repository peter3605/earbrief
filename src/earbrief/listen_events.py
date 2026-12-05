"""Ingest the iOS player's listening events (EAR-B28a, ``docs/specs/listen-events.md``, decision
0018).

An event is about a chapter, named by its index in the episode's ``segments`` list. The server
derives ``segment_id`` from that index, so a client cannot attach an event to a segment outside its
episode. Events the server cannot place are refused one by one, not by failing the batch, so the
app can always empty its queue. An episode that is missing, unpublished or another listener's is
refused identically (EI-4). Nothing identifying the device is stored, and the one log line per call
holds counts and the listener id only (EI-8).
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Connection, text

from earbrief.episodes import NotFound, SegmentView, episode_segments

log = logging.getLogger(__name__)

KINDS = ("start", "complete", "skip", "stop")
MAX_BATCH = 100
FUTURE_SLACK = dt.timedelta(minutes=5)
MAX_AGE = dt.timedelta(days=30)


@dataclass(frozen=True)
class EventIn:
    client_event_id: UUID
    episode_id: int
    chapter_index: int
    kind: str
    position_ms: int
    occurred_at: dt.datetime  # aware


@dataclass(frozen=True)
class IngestResult:
    accepted: int
    duplicates: int
    rejected: int


_INSERT = text("""
    INSERT INTO app_listen_events
      (listener_id, episode_id, chapter_index, segment_id, kind, position_ms, client_event_id,
       occurred_at, received_at)
    VALUES (:listener, :episode, :chapter, :segment, :kind, :position, :cid, :occurred, :now)
    ON CONFLICT (listener_id, client_event_id) DO NOTHING
    RETURNING id
""")


def ingest(
    conn: Connection, listener_id: int, events: Sequence[EventIn], *, now: dt.datetime
) -> IngestResult:
    """Store what can be placed; count the rest. ``accepted + duplicates + rejected`` is
    ``len(events)``. A repeated ``client_event_id`` (in the batch or from an earlier call) is a
    duplicate; the key is per listener, so another listener's id is no conflict and
    leaks nothing."""
    chapters: dict[int, list[SegmentView] | None] = {}
    for episode_id in {e.episode_id for e in events}:
        try:
            chapters[episode_id] = episode_segments(conn, episode_id, listener_id)
        except NotFound:
            chapters[episode_id] = None
    accepted = duplicates = rejected = 0
    for e in events:
        views = chapters[e.episode_id]
        if (
            views is None
            or e.chapter_index >= len(views)
            or e.occurred_at > now + FUTURE_SLACK
            or e.occurred_at < now - MAX_AGE
        ):
            rejected += 1
            continue
        inserted = conn.execute(
            _INSERT,
            {
                "listener": listener_id,
                "episode": e.episode_id,
                "chapter": e.chapter_index,
                "segment": views[e.chapter_index].segment_id,
                "kind": e.kind,
                "position": e.position_ms,
                "cid": e.client_event_id,
                "occurred": e.occurred_at,
                "now": now,
            },
        ).first()
        if inserted is None:
            duplicates += 1
        else:
            accepted += 1
    log.info(
        "listen events: listener-%d, %d accepted, %d duplicates, %d rejected",
        listener_id,
        accepted,
        duplicates,
        rejected,
    )
    return IngestResult(accepted, duplicates, rejected)
