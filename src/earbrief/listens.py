"""Log the byte ranges served from ``/audio/<id>.mp3`` as ``listen_events``.

Design section 8: the web service sees every request for an episode's audio,
and each one says which bytes a podcast app wanted. This module turns one
served request into rows: one per segment each served range overlaps, by
overlap rather than containment, because apps ask for large chunks that span
segments. A range that overlaps no segment still gets a row with no segment,
so the request is kept for the sessionizer to judge.

Three regions belong to no segment:

- the ID3 tag in front of the audio;
- the silence between segments. Each segment's ``end_byte`` comes from its own
  ``end_ms``, so the gap before the next ``start_byte`` is nobody's. Counting
  it toward the segment before would inflate that segment's "requested
  through" figure with bytes that are not its audio;
- every byte of an episode published before segments had byte offsets.

None of this guesses at what the listener did. That is the sessionizer's job,
done against these raw rows.

Privacy (section 12): IP and user agent are stored only as HMAC-SHA256 under
the install's salt. The raw IP never reaches the database.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Connection, text

#: A served byte range, end exclusive.
ByteRange = tuple[int, int]


@dataclass(frozen=True)
class SegmentBytes:
    id: int
    start_ms: int
    end_ms: int
    start_byte: int
    end_byte: int  # exclusive


@dataclass(frozen=True)
class Overlap:
    range: ByteRange
    segment_id: int | None
    position_ms: int | None


_SEGMENT_BYTES = text("""
    SELECT id, start_ms, end_ms, start_byte, end_byte
    FROM segments
    WHERE episode_id = :episode_id
      AND start_byte IS NOT NULL AND start_ms IS NOT NULL AND end_ms IS NOT NULL
    ORDER BY start_byte
""")

_INSERT = text("""
    INSERT INTO listen_events
        (request_id, segment_id, episode_id, event, position_ms,
         range_header, range_start, range_end, ua_hash, ip_hash)
    VALUES
        (:request_id, :segment_id, :episode_id, 'range', :position_ms,
         :range_header, :range_start, :range_end, :ua_hash, :ip_hash)
""")


def segment_bytes(conn: Connection, episode_id: int) -> list[SegmentBytes]:
    """An episode's segments that have byte offsets, in file order."""
    return [
        SegmentBytes(**row)
        for row in conn.execute(_SEGMENT_BYTES, {"episode_id": episode_id}).mappings()
    ]


def _position_ms(segment: SegmentBytes, byte: int) -> int:
    """Where ``byte`` falls on the episode timeline, within ``segment``.

    Linear between the segment's two anchors: the file is CBR, so bytes map
    linearly to time, and interpolating between offsets publish measured needs
    no bitrate constant here.
    """
    span = segment.end_byte - segment.start_byte
    if span <= 0:
        return segment.start_ms
    elapsed = (byte - segment.start_byte) * (segment.end_ms - segment.start_ms) // span
    return segment.start_ms + elapsed


def overlaps(ranges: Sequence[ByteRange], segments: Sequence[SegmentBytes]) -> list[Overlap]:
    """Each range against each segment it overlaps; a lone empty one if none."""
    result: list[Overlap] = []
    for start, end in ranges:
        hits = [s for s in segments if start < s.end_byte and s.start_byte < end]
        if not hits:
            result.append(Overlap((start, end), None, None))
        for segment in hits:
            first = max(start, segment.start_byte)
            result.append(Overlap((start, end), segment.id, _position_ms(segment, first)))
    return result


def keyed_hash(salt: str, value: str | None) -> str | None:
    """HMAC-SHA256 of ``value`` under the install's salt, hex. ``None`` stays ``None``.

    An HMAC rather than a bare salted hash: the input space of IPv4 is small
    enough to enumerate, so the salt has to be a secret key, not a nonce.
    """
    if not value:
        return None
    return hmac.new(salt.encode(), value.encode(), hashlib.sha256).hexdigest()


def record(
    conn: Connection,
    *,
    episode_id: int,
    ranges: Sequence[ByteRange],
    range_header: str | None,
    ip: str | None,
    user_agent: str | None,
    salt: str,
) -> int:
    """Write one served request's rows. Returns how many were written."""
    rows = overlaps(ranges, segment_bytes(conn, episode_id))
    request_id = uuid.uuid4()
    ip_hash = keyed_hash(salt, ip)
    ua_hash = keyed_hash(salt, user_agent)
    conn.execute(
        _INSERT,
        [
            {
                "request_id": request_id,
                "segment_id": row.segment_id,
                "episode_id": episode_id,
                "position_ms": row.position_ms,
                "range_header": range_header,
                "range_start": row.range[0],
                "range_end": row.range[1],
                "ua_hash": ua_hash,
                "ip_hash": ip_hash,
            }
            for row in rows
        ],
    )
    return len(rows)
