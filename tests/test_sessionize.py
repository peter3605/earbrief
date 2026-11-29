"""Sessionize: raw range rows become one episode-level fetch per device and burst.

The episode-6 case replays the requests the box logged during the scripted
listening session in ``docs/listening-test.md`` (EAR-25), minus the laptop
``curl`` smoke test and the Safari check, which the doc says to exclude. The
hashes are the doc's eight-character prefixes; only their equality matters.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Sequence

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import IntegrityError

from earbrief import sessionize
from earbrief.sessionize import Request

ET = dt.timezone(dt.timedelta(hours=-5))  # 2026-11-26 is in EST

#: Episode 6: 5,797,548 bytes, 8 segments.
SIZE = 5_797_548
SEGMENTS = 8

HOME_IP = "171b5055"
DOWNLOAD_UA = "6a7137e7"  # the morning auto-download
PLAYBACK_UA = "00866e93"  # Apple Podcasts, streaming playback


def at_et(day: int, hms: str) -> dt.datetime:
    h, m, s = (int(x) for x in hms.split(":"))
    return dt.datetime(2026, 11, day, h, m, s, tzinfo=ET)


# ── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def episode_id(conn: Connection) -> int:
    return conn.execute(
        text("""
            INSERT INTO episodes (episode_date, status)
            VALUES ('2026-11-26', 'pending') RETURNING id
        """)
    ).scalar_one()


def log_request(
    conn: Connection,
    episode_id: int,
    when: dt.datetime,
    *,
    header: str | None,
    start: int,
    end: int,
    ua: str | None,
    ip: str | None = HOME_IP,
    segments: int = SEGMENTS,
) -> uuid.UUID:
    """Write one served request the way the audio route does: a row per segment overlapped.

    The test episode has no segment rows, so ``segment_id`` is NULL; a request
    that spans the whole file still gets one row per segment, as on the box.
    """
    request_id = uuid.uuid4()
    conn.execute(
        text("""
            INSERT INTO listen_events
                (request_id, episode_id, event, range_header, range_start, range_end,
                 ua_hash, ip_hash, created_at)
            VALUES (:rid, :eid, 'range', :header, :start, :end, :ua, :ip, :at)
        """),
        [
            {
                "rid": request_id,
                "eid": episode_id,
                "header": header,
                "start": start,
                "end": end,
                "ua": ua,
                "ip": ip,
                "at": when,
            }
        ]
        * segments,
    )
    return request_id


def fetch_rows(conn: Connection, episode_id: int) -> list[dict]:
    return [
        dict(row)
        for row in conn.execute(
            text("""
                SELECT request_id, ua_hash, ip_hash, segment_id, range_start, created_at
                FROM listen_events
                WHERE episode_id = :id AND event = 'fetch'
                ORDER BY created_at
            """),
            {"id": episode_id},
        ).mappings()
    ]


# ── The scripted listening session (EAR-25) ────────────────────────────────


def log_episode_6(conn: Connection, episode_id: int) -> dict[str, uuid.UUID]:
    whole = {"start": 0, "end": SIZE}
    return {
        "download": log_request(
            conn, episode_id, at_et(26, "07:45:03"), header=None, ua=DOWNLOAD_UA, **whole
        ),
        "probe": log_request(
            conn,
            episode_id,
            at_et(26, "23:37:35"),
            header="bytes=0-1",
            start=0,
            end=2,
            ua=PLAYBACK_UA,
            segments=1,
        ),
        "range": log_request(
            conn,
            episode_id,
            at_et(26, "23:37:35") + dt.timedelta(milliseconds=200),
            header=f"bytes=0-{SIZE - 1}",
            ua=PLAYBACK_UA,
            **whole,
        ),
        "get": log_request(
            conn, episode_id, at_et(26, "23:37:37"), header=None, ua=PLAYBACK_UA, **whole
        ),
    }


def test_the_listening_session_is_two_fetches(conn: Connection, episode_id: int) -> None:
    ids = log_episode_6(conn, episode_id)

    assert sessionize.sessionize(conn, episode_id) == 2

    rows = fetch_rows(conn, episode_id)
    assert [(r["created_at"], r["ua_hash"]) for r in rows] == [
        (at_et(26, "07:45:03"), DOWNLOAD_UA),
        (at_et(26, "23:37:35"), PLAYBACK_UA),
    ]
    # The playback fetch starts at its first request, the size probe.
    assert [r["request_id"] for r in rows] == [ids["download"], ids["probe"]]
    assert all(r["segment_id"] is None and r["range_start"] is None for r in rows)
    assert all(r["ip_hash"] == HOME_IP for r in rows)


def test_rerunning_writes_nothing_new(conn: Connection, episode_id: int) -> None:
    log_episode_6(conn, episode_id)
    sessionize.sessionize(conn, episode_id)

    assert sessionize.sessionize(conn, episode_id) == 0
    assert sessionize.sessionize(conn) == 0  # all episodes: still nothing new
    assert len(fetch_rows(conn, episode_id)) == 2


def test_a_fetch_that_grows_after_it_was_written_is_not_written_again(
    conn: Connection, episode_id: int
) -> None:
    start = at_et(27, "08:00:00")
    log_request(conn, episode_id, start, header="bytes=0-65535", start=0, end=65_536, ua="ua")
    assert sessionize.sessionize(conn, episode_id) == 1

    log_request(
        conn,
        episode_id,
        start + dt.timedelta(minutes=10),
        header="bytes=65536-",
        start=65_536,
        end=SIZE,
        ua="ua",
    )
    assert sessionize.sessionize(conn, episode_id) == 0
    assert [r["created_at"] for r in fetch_rows(conn, episode_id)] == [start]


# ── The rules, one at a time ───────────────────────────────────────────────


def test_a_lone_size_probe_is_not_a_fetch(conn: Connection, episode_id: int) -> None:
    log_request(
        conn,
        episode_id,
        at_et(27, "08:00:00"),
        header="bytes=0-1",
        start=0,
        end=2,
        ua="ua",
        segments=1,
    )

    assert sessionize.sessionize(conn, episode_id) == 0
    assert fetch_rows(conn, episode_id) == []


def test_more_than_thirty_minutes_of_silence_starts_a_new_fetch(
    conn: Connection, episode_id: int
) -> None:
    first = at_et(27, "08:00:00")
    whole = {"header": None, "start": 0, "end": SIZE, "ua": "ua"}
    log_request(conn, episode_id, first, **whole)
    log_request(conn, episode_id, first + dt.timedelta(minutes=30), **whole)  # same burst
    log_request(conn, episode_id, first + dt.timedelta(minutes=61), **whole)  # 31 min later

    assert sessionize.sessionize(conn, episode_id) == 2
    assert [r["created_at"] for r in fetch_rows(conn, episode_id)] == [
        first,
        first + dt.timedelta(minutes=61),
    ]


def test_devices_on_one_network_are_told_apart_by_user_agent(
    conn: Connection, episode_id: int
) -> None:
    when = at_et(27, "08:00:00")
    whole = {"header": None, "start": 0, "end": SIZE}
    log_request(conn, episode_id, when, ua="phone", **whole)
    log_request(conn, episode_id, when, ua="laptop", **whole)
    log_request(conn, episode_id, when, ua="phone", ip="cellular", **whole)

    assert sessionize.sessionize(conn, episode_id) == 3


def test_episodes_are_sessionized_separately(conn: Connection, episode_id: int) -> None:
    other = conn.execute(
        text(
            "INSERT INTO episodes (episode_date, status) VALUES ('2026-11-27', 'pending') "
            "RETURNING id"
        )
    ).scalar_one()
    when = at_et(27, "08:00:00")
    whole = {"header": None, "start": 0, "end": SIZE, "ua": "ua"}
    log_request(conn, episode_id, when, **whole)
    log_request(conn, other, when + dt.timedelta(minutes=1), **whole)

    assert sessionize.sessionize(conn, episode_id) == 1  # only the one asked for
    assert sessionize.sessionize(conn) == 1  # then the other
    assert len(fetch_rows(conn, other)) == 1


def test_the_database_refuses_a_second_fetch_for_one_request(
    conn: Connection, episode_id: int
) -> None:
    rid = uuid.uuid4()
    insert = text("""
        INSERT INTO listen_events (request_id, episode_id, event)
        VALUES (:rid, :eid, 'fetch')
    """)
    conn.execute(insert, {"rid": rid, "eid": episode_id})
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(insert, {"rid": rid, "eid": episode_id})


def request(at: dt.datetime, *, bytes_served: int, ua: str = "ua") -> Request:
    return Request(uuid.uuid4(), 1, "ip", ua, at, bytes_served)


@pytest.mark.parametrize(
    ("served", "expected"),
    [
        ([], 0),
        ([2], 0),  # a probe alone
        ([2, 2], 0),  # two probes are still no download
        ([2, SIZE], 1),  # probe then download: one fetch
        ([1024], 1),  # a small real range is a fetch
    ],
)
def test_fetches_counts_bursts_with_a_download(served: Sequence[int], expected: int) -> None:
    t0 = dt.datetime(2026, 11, 27, tzinfo=dt.UTC)
    reqs = [request(t0 + dt.timedelta(seconds=i), bytes_served=b) for i, b in enumerate(served)]

    assert len(sessionize.fetches(reqs)) == expected


def test_the_daily_run_survives_a_sessionize_failure(caplog: pytest.LogCaptureFixture) -> None:
    from sqlalchemy.exc import OperationalError

    from earbrief import run

    class Unreachable:
        def begin(self) -> None:
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    run.sessionize_best_effort(Unreachable())  # type: ignore[arg-type]

    assert "sessionize skipped" in caplog.text


def test_the_daily_run_does_not_wait_on_a_locked_table(
    conn: Connection,
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The ``conn`` fixture's TRUNCATE holds the tables, as any long lock would on the box."""
    from earbrief import run

    monkeypatch.setattr(run, "SESSIONIZE_LOCK_TIMEOUT", "200ms")

    run.sessionize_best_effort(engine)

    assert "sessionize skipped" in caplog.text
    assert "lock timeout" in caplog.text
