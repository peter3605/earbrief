"""Collapse raw ``range`` rows into episode-level ``fetch`` events.

``python -m earbrief.sessionize [--episode ID]``

Why only fetches: the listening test (EAR-25, ``docs/listening-test.md``)
showed Apple Podcasts probing the size, then fetching the whole episode within
two seconds of play, and playing from its buffer. A complete, a skip and an
abandoned episode produce identical requests, so nothing per segment can be
read from byte ranges in that app, and earbrief has to behave the same in
every app. Per-segment outcomes come from the feedback page's thumbs
(``segment_ratings``) instead. What ranges do say, everywhere, is that an
episode was fetched, when, and by which device. That is what this writes.

A **fetch** is one device's burst of requests for one episode:

- requests are grouped by ``(episode_id, ip_hash, ua_hash)``. Devices on one
  home network share an ``ip_hash``; the user agent separates them;
- a gap of more than :data:`SILENCE` between requests starts a new fetch;
- a group made only of size probes (a ``bytes=0-1`` request, at most
  :data:`PROBE_MAX_BYTES` served) is not a fetch: nothing was downloaded.

Each fetch becomes one ``event='fetch'`` row at its first request's time, with
that request's ``request_id`` and no segment. A listen and an auto-download
both look like a fetch and only the user agent differs; this does not try to
tell them apart.

Re-running writes nothing new. A fetch is identified by its first request's
``request_id`` (a partial unique index enforces it, migration 0014), and
requests only ever arrive later than the ones already logged, so a fetch that
grows after it was written keeps its first request.
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.pool import NullPool

from earbrief.db import database_url

log = logging.getLogger(__name__)

#: More than this between one device's requests for an episode starts a new fetch.
SILENCE = dt.timedelta(minutes=30)

#: A request that served at most this many bytes is a size probe, not a download.
PROBE_MAX_BYTES = 2


@dataclass(frozen=True)
class Request:
    """One served HTTP request, collapsed from its per-segment rows."""

    request_id: uuid.UUID
    episode_id: int
    ip_hash: str | None
    ua_hash: str | None
    at: dt.datetime
    bytes_served: int

    @property
    def device(self) -> tuple[int, str | None, str | None]:
        return (self.episode_id, self.ip_hash, self.ua_hash)

    @property
    def is_probe(self) -> bool:
        return self.bytes_served <= PROBE_MAX_BYTES


@dataclass(frozen=True)
class Fetch:
    """One device's burst of requests for one episode."""

    requests: tuple[Request, ...]

    @property
    def first(self) -> Request:
        return self.requests[0]


# One row per (request, distinct range): a request's rows repeat its range once
# per segment overlapped, and a multi-range request has one range per part.
_REQUESTS = text("""
    SELECT request_id, episode_id, ip_hash, ua_hash,
           min(created_at) AS at,
           sum(range_end - range_start) AS bytes_served
    FROM (
        SELECT DISTINCT request_id, episode_id, ip_hash, ua_hash, created_at,
               range_start, range_end
        FROM listen_events
        WHERE event = 'range'
          AND (CAST(:episode_id AS bigint) IS NULL OR episode_id = :episode_id)
    ) AS ranges
    GROUP BY request_id, episode_id, ip_hash, ua_hash
    ORDER BY at, request_id
""")

_INSERT = text("""
    INSERT INTO listen_events
        (request_id, episode_id, event, ua_hash, ip_hash, created_at)
    VALUES
        (:request_id, :episode_id, 'fetch', :ua_hash, :ip_hash, :at)
    ON CONFLICT (request_id) WHERE event = 'fetch' DO NOTHING
""")


def requests(conn: Connection, episode_id: int | None = None) -> list[Request]:
    """Every served request, oldest first; one episode's when ``episode_id`` is given."""
    rows = conn.execute(_REQUESTS, {"episode_id": episode_id}).mappings()
    return [
        Request(
            request_id=row["request_id"],
            episode_id=row["episode_id"],
            ip_hash=row["ip_hash"],
            ua_hash=row["ua_hash"],
            at=row["at"],
            bytes_served=int(row["bytes_served"] or 0),
        )
        for row in rows
    ]


def fetches(served: Sequence[Request]) -> list[Fetch]:
    """Group requests into fetches, oldest first. Pure: no database."""
    bursts: dict[tuple[int, str | None, str | None], list[list[Request]]] = defaultdict(list)
    for request in sorted(served, key=lambda r: (r.at, str(r.request_id))):
        device = bursts[request.device]
        if device and request.at - device[-1][-1].at <= SILENCE:
            device[-1].append(request)
        else:
            device.append([request])
    found = [
        Fetch(tuple(burst))
        for device in bursts.values()
        for burst in device
        if not all(r.is_probe for r in burst)
    ]
    return sorted(found, key=lambda f: (f.first.at, str(f.first.request_id)))


def sessionize(conn: Connection, episode_id: int | None = None) -> int:
    """Write a ``fetch`` row for every fetch not yet written. Returns how many were new."""
    found = fetches(requests(conn, episode_id))
    written = 0
    for fetch in found:
        first = fetch.first
        result = conn.execute(
            _INSERT,
            {
                "request_id": first.request_id,
                "episode_id": first.episode_id,
                "ua_hash": first.ua_hash,
                "ip_hash": first.ip_hash,
                "at": first.at,
            },
        )
        written += result.rowcount
    log.info("sessionize: %d fetches, %d new", len(found), written)
    return written


def run(episode_id: int | None = None) -> int:
    """Sessionize in its own transaction against the configured database."""
    engine = create_engine(database_url(), poolclass=NullPool)
    try:
        with engine.begin() as conn:
            return sessionize(conn, episode_id)
    finally:
        engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m earbrief.sessionize",
        description="Collapse logged audio requests into one fetch event per device and burst.",
    )
    parser.add_argument("--episode", type=int, help="only this episode id (default: all)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    written = run(args.episode)
    print(f"sessionize: {written} new fetch events")
    return 0


if __name__ == "__main__":
    sys.exit(main())
