"""Listen logging: every request the audio route serves becomes listen_events rows.

The real route runs against the rolled-back test connection, over a stand-in
file whose segments are laid out at known byte offsets the way publish leaves
them (absolute, ID3 tag included, ``end_byte`` exclusive, a gap of silence
between segments). The audio is never decoded, so the bytes are arbitrary.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from conftest import NewSource
from earbrief import listens
from earbrief.web.app import WebConfig
from test_tts import scripted_episode
from test_web import BASE, TOKEN, client_for, published

SALT = "test-install-salt"
UA = "Overcast/3.0 (+http://overcast.fm/; iOS podcast app)"
CLIENT_IP = "testclient"  # what Starlette's TestClient reports as the peer

TAG = 1_000  # bytes of ID3 tag in front of the audio
#: Open, two stories, sign-off: back to back on the timeline, 0.6 s apart.
SPANS_MS = [(0, 4_000), (4_600, 31_250), (31_850, 60_000), (60_600, 64_100)]
BYTES_PER_MS = 16  # 128 kbit/s CBR


def at(ms: int) -> int:
    return TAG + ms * BYTES_PER_MS


SIZE = at(SPANS_MS[-1][1]) + 417  # one last frame past the sign-off's end
AUDIO = bytes(i % 251 for i in range(SIZE))


# ── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def config(tmp_path: Path) -> WebConfig:
    return WebConfig(feed_token=TOKEN, public_base_url=BASE, audio_dir=tmp_path, listen_salt=SALT)


@pytest.fixture
def client(conn: Connection, config: WebConfig) -> Iterator[TestClient]:
    with client_for(conn, config) as client:
        client.headers["User-Agent"] = UA
        yield client


async def episode(
    conn: Connection, new_source: NewSource, config: WebConfig, *, offsets: bool = True
) -> tuple[int, list[int]]:
    """A published two-story episode, laid out as publish lays it out.

    Returns the episode id and its segment ids in order.
    """
    episode_id = await scripted_episode(conn, new_source, stories=2)
    published(conn, config, episode_id=episode_id, audio=AUDIO, duration_ms=SPANS_MS[-1][1])
    ids = []
    for position, (start, end) in enumerate(SPANS_MS):
        ids.append(
            conn.execute(
                text("""
                    UPDATE segments
                    SET start_ms = :start, end_ms = :end,
                        start_byte = :start_byte, end_byte = :end_byte
                    WHERE episode_id = :id AND position = :p
                    RETURNING id
                """),
                {
                    "start": start,
                    "end": end,
                    "start_byte": at(start) if offsets else None,
                    "end_byte": at(end) if offsets else None,
                    "id": episode_id,
                    "p": position,
                },
            ).scalar_one()
        )
    return episode_id, ids


def events(conn: Connection, episode_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        text("SELECT * FROM listen_events WHERE episode_id = :id ORDER BY id"),
        {"id": episode_id},
    ).mappings()
    return [dict(r) for r in rows]


def expected_hash(value: str) -> str:
    return hmac.new(SALT.encode(), value.encode(), hashlib.sha256).hexdigest()


# ── The Done-when ──────────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_a_range_request_gets_206_and_logs_its_segment_with_hashed_ip_and_ua(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig
) -> None:
    episode_id, segments = await episode(conn, new_source, config)
    first, last = at(10_000), at(20_000) - 1  # inside the first story

    response = client.get(f"/audio/{episode_id}.mp3", headers={"Range": f"bytes={first}-{last}"})

    assert response.status_code == 206
    assert response.content == AUDIO[first : last + 1]
    (row,) = events(conn, episode_id)
    assert row["segment_id"] == segments[1]
    assert row["event"] == "range"
    assert row["range_header"] == f"bytes={first}-{last}"
    assert (row["range_start"], row["range_end"]) == (first, last + 1)
    assert row["position_ms"] == 10_000
    assert row["ip_hash"] == expected_hash(CLIENT_IP)
    assert row["ua_hash"] == expected_hash(UA)
    # No column carries the IP or the user agent in the clear.
    assert not any(isinstance(v, str) and (CLIENT_IP in v or "Overcast" in v) for v in row.values())


# ── Mapping a range to segments ────────────────────────────────────────────


@pytest.mark.anyio
async def test_a_range_spanning_segments_logs_one_row_per_overlapped_segment(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig
) -> None:
    episode_id, segments = await episode(conn, new_source, config)
    first, last = at(2_000), at(40_000) - 1  # open, the gap, story 1, story 2

    client.get(f"/audio/{episode_id}.mp3", headers={"Range": f"bytes={first}-{last}"})

    rows = events(conn, episode_id)
    assert [r["segment_id"] for r in rows] == segments[:3]
    assert len({r["request_id"] for r in rows}) == 1
    assert {(r["range_start"], r["range_end"]) for r in rows} == {(first, last + 1)}
    # Where the overlap with each segment starts: mid-open, then each start.
    assert [r["position_ms"] for r in rows] == [2_000, 4_600, 31_850]


@pytest.mark.anyio
async def test_a_range_touching_a_segment_by_one_byte_overlaps_it(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig
) -> None:
    episode_id, segments = await episode(conn, new_source, config)
    last_of_open = at(4_000) - 1  # end_byte is exclusive

    client.get(
        f"/audio/{episode_id}.mp3",
        headers={"Range": f"bytes={last_of_open}-{at(4_600)}"},  # inclusive: story 1's first byte
    )

    assert [r["segment_id"] for r in events(conn, episode_id)] == segments[:2]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("first", "last"),
    [
        pytest.param(at(4_100), at(4_500), id="the gap between two segments"),
        pytest.param(0, 2, id="the ID3 tag"),
    ],
)
async def test_a_range_that_overlaps_no_segment_is_logged_without_one(
    conn: Connection,
    new_source: NewSource,
    client: TestClient,
    config: WebConfig,
    first: int,
    last: int,
) -> None:
    episode_id, _ = await episode(conn, new_source, config)

    response = client.get(f"/audio/{episode_id}.mp3", headers={"Range": f"bytes={first}-{last}"})

    assert response.status_code == 206
    (row,) = events(conn, episode_id)
    assert (row["segment_id"], row["position_ms"]) == (None, None)
    assert (row["range_start"], row["range_end"]) == (first, last + 1)


@pytest.mark.anyio
async def test_a_suffix_range_is_logged_as_the_bytes_it_served(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig
) -> None:
    episode_id, segments = await episode(conn, new_source, config)
    tail = SIZE - at(63_000)

    response = client.get(f"/audio/{episode_id}.mp3", headers={"Range": f"bytes=-{tail}"})

    assert response.content == AUDIO[-tail:]
    (row,) = events(conn, episode_id)
    assert row["segment_id"] == segments[3]
    assert (row["range_start"], row["range_end"]) == (SIZE - tail, SIZE)


@pytest.mark.anyio
async def test_a_request_for_the_whole_file_is_logged_against_every_segment(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig
) -> None:
    episode_id, segments = await episode(conn, new_source, config)

    response = client.get(f"/audio/{episode_id}.mp3")

    assert response.status_code == 200
    rows = events(conn, episode_id)
    assert [r["segment_id"] for r in rows] == segments
    assert {(r["range_header"], r["range_start"], r["range_end"]) for r in rows} == {
        (None, 0, SIZE)
    }


@pytest.mark.anyio
async def test_a_stale_if_range_is_logged_as_the_whole_file_it_got(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig
) -> None:
    episode_id, _ = await episode(conn, new_source, config)

    response = client.get(
        f"/audio/{episode_id}.mp3", headers={"Range": "bytes=0-99", "If-Range": '"stale"'}
    )

    assert response.status_code == 200
    assert {(r["range_start"], r["range_end"]) for r in events(conn, episode_id)} == {(0, SIZE)}


@pytest.mark.anyio
async def test_an_episode_published_before_byte_offsets_is_logged_without_segments(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig
) -> None:
    episode_id, _ = await episode(conn, new_source, config, offsets=False)

    client.get(f"/audio/{episode_id}.mp3", headers={"Range": "bytes=5000-9999"})

    (row,) = events(conn, episode_id)
    assert row["segment_id"] is None
    assert (row["range_start"], row["range_end"]) == (5_000, 10_000)


# ── What is not logged ─────────────────────────────────────────────────────


@pytest.mark.anyio
@pytest.mark.parametrize("header", [f"bytes={SIZE + 10}-", "bytes=500-100", "items=0-10"])
async def test_a_refused_range_is_not_a_listen(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig, header: str
) -> None:
    episode_id, _ = await episode(conn, new_source, config)

    response = client.get(f"/audio/{episode_id}.mp3", headers={"Range": header})

    assert response.status_code in (400, 416)
    assert events(conn, episode_id) == []


@pytest.mark.anyio
async def test_without_a_salt_audio_is_served_and_nothing_is_logged(
    conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    config = WebConfig(feed_token=TOKEN, public_base_url=BASE, audio_dir=tmp_path)
    episode_id, _ = await episode(conn, new_source, config)

    with client_for(conn, config) as client:
        response = client.get(f"/audio/{episode_id}.mp3", headers={"Range": "bytes=0-99"})

    assert (response.status_code, response.content) == (206, AUDIO[:100])
    assert events(conn, episode_id) == []


@pytest.mark.anyio
async def test_a_logging_failure_still_serves_the_audio(
    conn: Connection,
    new_source: NewSource,
    client: TestClient,
    config: WebConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    episode_id, _ = await episode(conn, new_source, config)

    def broken(conn: Connection, **_: object) -> int:
        conn.execute(text("SELECT 1 FROM no_such_table"))  # aborts the savepoint
        raise AssertionError("unreachable")

    monkeypatch.setattr(listens, "record", broken)

    response = client.get(f"/audio/{episode_id}.mp3", headers={"Range": "bytes=0-99"})

    assert (response.status_code, response.content) == (206, AUDIO[:100])
    # Only the savepoint rolled back: the request's connection is still usable.
    assert events(conn, episode_id) == []


# ── Hashing ────────────────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_the_same_listener_hashes_the_same_across_requests(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig
) -> None:
    """The sessionizer groups requests by (episode, ip_hash, ua_hash)."""
    episode_id, _ = await episode(conn, new_source, config)
    url = f"/audio/{episode_id}.mp3"

    client.get(url, headers={"Range": "bytes=0-99"})
    client.get(url, headers={"Range": "bytes=100-199"})
    client.get(url, headers={"Range": "bytes=200-299", "User-Agent": "AntennaPod/3.4"})

    rows = events(conn, episode_id)
    assert len({r["request_id"] for r in rows}) == 3
    assert len({r["ip_hash"] for r in rows}) == 1
    assert [r["ua_hash"] == rows[0]["ua_hash"] for r in rows] == [True, True, False]


def test_the_hash_is_keyed_by_the_salt() -> None:
    assert listens.keyed_hash("a", "203.0.113.7") != listens.keyed_hash("b", "203.0.113.7")
    assert listens.keyed_hash("a", "203.0.113.7") == listens.keyed_hash("a", "203.0.113.7")
    assert listens.keyed_hash("a", None) is None
    assert listens.keyed_hash("a", "") is None


def test_config_reads_the_salt_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LISTEN_SALT", "s3cret")
    assert WebConfig.from_env().listen_salt == "s3cret"
    monkeypatch.setenv("LISTEN_SALT", "")
    assert WebConfig.from_env().listen_salt is None


# ── Schema ─────────────────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_re_scripting_an_episode_keeps_its_requests_without_their_segments(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig
) -> None:
    episode_id, _ = await episode(conn, new_source, config)
    client.get(f"/audio/{episode_id}.mp3", headers={"Range": f"bytes={at(10_000)}-{at(11_000)}"})

    conn.execute(text("DELETE FROM segments WHERE episode_id = :id"), {"id": episode_id})

    (row,) = events(conn, episode_id)
    assert row["segment_id"] is None


def test_an_empty_range_is_refused_by_the_table(conn: Connection) -> None:
    episode_id = conn.execute(
        text("""
            INSERT INTO episodes (episode_date, status)
            VALUES ('2026-01-01', 'pending') RETURNING id
        """)
    ).scalar_one()

    with pytest.raises(IntegrityError, match="listen_events_range"), conn.begin_nested():
        conn.execute(
            text("""
                INSERT INTO listen_events (request_id, episode_id, event, range_start, range_end)
                VALUES (gen_random_uuid(), :id, 'range', 10, 10)
            """),
            {"id": episode_id},
        )
