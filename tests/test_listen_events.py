"""EAR-B28a: the app's listening events (docs/specs/listen-events.md, decision 0018).

Covers: migration 0031 over a database with rows (constraints, then the downgrade); ``ingest``
(stored rows with ``segment_id`` for story chapters only and ``received_at`` = now; each refusal
writes no row: another listener's episode, an unpublished one, a missing one, a chapter out of
range, an ``occurred_at`` past either edge, and both edges just inside are accepted; duplicates
within a batch and across calls; the same id from two listeners; the three counts always sum to the
batch); the route (200 counts, each 422, 404 with no bearer or no listener, the 61st batch in an
hour is 429 with nothing ingested); account deletion (rows gone, another listener's kept); and the
log line (EI-8).
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import logging
import uuid
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import account, listen_events
from earbrief.listen_events import FUTURE_SLACK, MAX_AGE, EventIn
from test_api import API, make_user
from test_api_listener import World, episode_for, story_episode
from test_api_listener import world as world
from test_apple import NOW
from test_multi_listener import owned_by
from test_player import segment_ids

ROOT = Path(__file__).resolve().parent.parent


def ev(
    episode: int,
    chapter: int = 0,
    *,
    kind: str = "start",
    at: dt.datetime = NOW,
    cid: uuid.UUID | None = None,
    position_ms: int = 0,
) -> EventIn:
    return EventIn(cid or uuid.uuid4(), episode, chapter, kind, position_ms, at)


def body(e: EventIn) -> dict[str, object]:
    return {
        "id": str(e.client_event_id),
        "episode_id": e.episode_id,
        "chapter": e.chapter_index,
        "kind": e.kind,
        "position_ms": e.position_ms,
        "occurred_at": e.occurred_at.isoformat(),
    }


def stored(conn: Connection) -> list:
    return list(conn.execute(text("SELECT * FROM app_listen_events ORDER BY id")).mappings())


def post(world: World, events: list, who: str = "ada"):
    return world.client.post(
        f"{API}/listen-events",
        json={"events": events},
        headers=world.hdr(who) if who else {},
    )


def counts(r) -> tuple[int, int, int]:
    j = r.json()
    return j["accepted"], j["duplicates"], j["rejected"]


# ── Migration 0031 ─────────────────────────────────────────────────────────


def test_migration_0031_creates_the_table_over_rows_and_downgrades(
    world: World,
) -> None:
    conn = world.conn
    eid = episode_for(world, world.ada)
    spec = importlib.util.spec_from_file_location(
        "migration_0031", ROOT / "migrations/versions/0031_app_listen_events.py"
    )
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    def exists() -> bool:
        return bool(
            conn.execute(text("SELECT to_regclass('public.app_listen_events')")).scalar_one()
        )

    episodes_before = conn.execute(text("SELECT count(*) FROM episodes")).scalar_one()
    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert not exists()
        migration.upgrade()
    assert exists()
    assert conn.execute(text("SELECT count(*) FROM episodes")).scalar_one() == episodes_before
    assert stored(conn) == []

    insert = text("""
        INSERT INTO app_listen_events (listener_id, episode_id, chapter_index, kind, position_ms,
                                       client_event_id, occurred_at, received_at)
        VALUES (:l, :e, :c, :k, :p, :id, now(), now())
    """)
    ok = {"l": world.ada, "e": eid, "c": 0, "k": "start", "p": 0, "id": uuid.uuid4()}
    conn.execute(insert, ok)
    for bad in (
        {"c": -1},
        {"k": "pause"},
        {"p": -1},
        {"id": ok["id"]},  # unique per listener
        {"l": 999_999},  # foreign key
        {"e": 999_999},
    ):
        with pytest.raises(Exception, match="app_listen_events"), conn.begin_nested():
            conn.execute(insert, {**ok, "id": uuid.uuid4(), **bad})
    # The same id for another listener is fine (the key is per listener).
    conn.execute(insert, {**ok, "l": world.bea})
    assert len(stored(conn)) == 2


# ── ingest ─────────────────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_valid_events_are_stored_with_segment_ids_for_stories_only(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    stories = segment_ids(world.conn, eid)
    events = [
        ev(eid, 0, kind="start"),
        ev(eid, 1, kind="complete", position_ms=31_000),
        ev(eid, 2, kind="skip", position_ms=40_000),
        ev(eid, 3, kind="stop", position_ms=64_000),
    ]
    result = listen_events.ingest(world.conn, world.ada, events, now=NOW)
    assert result == listen_events.IngestResult(4, 0, 0)
    rows = stored(world.conn)
    assert [r["segment_id"] for r in rows] == [None, stories[0], stories[1], None]
    assert [r["kind"] for r in rows] == ["start", "complete", "skip", "stop"]
    assert [r["chapter_index"] for r in rows] == [0, 1, 2, 3]
    assert all(r["listener_id"] == world.ada and r["received_at"] == NOW for r in rows)
    assert rows[1]["position_ms"] == 31_000
    assert rows[0]["client_event_id"] == events[0].client_event_id


@pytest.mark.anyio
async def test_another_listeners_unpublished_and_missing_episodes_are_refused_alike(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    owned_by(world.conn, eid, world.bea)
    theirs = eid
    draft = episode_for(world, world.ada, dt.date(2026, 11, 7), status="scripted")
    events = [ev(theirs), ev(draft), ev(999_999)]
    result = listen_events.ingest(world.conn, world.ada, events, now=NOW)
    assert result == listen_events.IngestResult(0, 0, 3)
    assert stored(world.conn) == []
    owned_by(world.conn, eid, world.ada)  # the same event is fine once the episode is hers
    assert listen_events.ingest(world.conn, world.ada, [ev(eid)], now=NOW).accepted == 1
    owned_by(world.conn, eid, world.bea)
    # The route answers exactly the same for all three: nothing says which.
    r = post(world, [body(ev(theirs)), body(ev(draft)), body(ev(999_999))])
    assert r.status_code == 200 and counts(r) == (0, 0, 3)
    assert len(stored(world.conn)) == 1


@pytest.mark.anyio
async def test_a_chapter_out_of_range_is_refused(world: World, new_source: NewSource) -> None:
    eid = await story_episode(world, new_source)
    events = [ev(eid, 3), ev(eid, 4), ev(eid, 30_000)]
    assert listen_events.ingest(world.conn, world.ada, events, now=NOW) == (
        listen_events.IngestResult(1, 0, 2)
    )
    assert [r["chapter_index"] for r in stored(world.conn)] == [3]


@pytest.mark.anyio
async def test_occurred_at_edges(world: World, new_source: NewSource) -> None:
    eid = await story_episode(world, new_source)
    inside = [NOW + FUTURE_SLACK, NOW - MAX_AGE]
    outside = [
        NOW + FUTURE_SLACK + dt.timedelta(seconds=1),
        NOW - MAX_AGE - dt.timedelta(seconds=1),
    ]
    events = [ev(eid, at=at) for at in (*inside, *outside)]
    result = listen_events.ingest(world.conn, world.ada, events, now=NOW)
    assert result == listen_events.IngestResult(2, 0, 2)
    assert [r["occurred_at"] for r in stored(world.conn)] == inside


@pytest.mark.anyio
async def test_repeats_in_a_batch_and_across_calls_are_duplicates(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    first, second = ev(eid), ev(eid, 1)
    batch = [first, second, first]
    assert listen_events.ingest(world.conn, world.ada, batch, now=NOW) == (
        listen_events.IngestResult(2, 1, 0)
    )
    assert listen_events.ingest(world.conn, world.ada, batch, now=NOW) == (
        listen_events.IngestResult(0, 3, 0)
    )
    assert len(stored(world.conn)) == 2


@pytest.mark.anyio
async def test_the_same_id_from_two_listeners_is_accepted_for_both(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    cid = uuid.uuid4()
    a = listen_events.ingest(world.conn, world.ada, [ev(eid, cid=cid)], now=NOW)
    owned_by(world.conn, eid, world.bea)
    b = listen_events.ingest(world.conn, world.bea, [ev(eid, cid=cid)], now=NOW)
    assert a == b == listen_events.IngestResult(1, 0, 0)
    assert {r["listener_id"] for r in stored(world.conn)} == {world.ada, world.bea}


@pytest.mark.anyio
async def test_the_counts_always_add_up(world: World, new_source: NewSource) -> None:
    eid = await story_episode(world, new_source)
    dup = ev(eid)
    batch = [dup, dup, ev(eid, 9), ev(999_999), ev(eid, at=NOW - 2 * MAX_AGE), ev(eid, 2)]
    r = listen_events.ingest(world.conn, world.ada, batch, now=NOW)
    assert r == listen_events.IngestResult(2, 1, 3)
    assert r.accepted + r.duplicates + r.rejected == len(batch)


# ── The route ──────────────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_the_route_replies_with_the_counts(world: World, new_source: NewSource) -> None:
    eid = await story_episode(world, new_source)
    e = ev(eid, 1, kind="complete", position_ms=31_000)
    r = post(world, [body(e), body(ev(eid, 7))])
    assert r.status_code == 200 and r.json() == {"accepted": 1, "duplicates": 0, "rejected": 1}
    again = post(world, [body(e)])
    assert again.json() == {"accepted": 0, "duplicates": 1, "rejected": 0}
    # A "Z" offset parses too.
    z = body(ev(eid, 2)) | {"occurred_at": "2026-12-05T12:00:00Z"}
    assert counts(post(world, [z])) == (1, 0, 0)


@pytest.mark.anyio
async def test_malformed_bodies_are_422_and_store_nothing(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    good = body(ev(eid))
    bad_events: list[dict[str, object]] = [
        good | {"kind": "pause"},
        {k: v for k, v in good.items() if k != "position_ms"},
        {k: v for k, v in good.items() if k != "id"},
        good | {"id": "not-a-uuid"},
        good | {"occurred_at": "2026-12-05T12:00:00"},  # naive
        good | {"occurred_at": 1_780_000_000},
        good | {"episode_id": True},
        good | {"chapter": True},
        good | {"position_ms": True},
        good | {"episode_id": 1.5},
        good | {"chapter": 1.5},
        good | {"position_ms": 1.0},
        good | {"chapter": -1},
        good | {"position_ms": -1},
        good | {"position_ms": 2**31},
    ]
    for bad in bad_events:
        r = post(world, [good, bad])
        assert r.status_code == 422, bad
    assert post(world, []).status_code == 422
    assert post(world, [body(ev(eid)) for _ in range(101)]).status_code == 422
    assert (
        world.client.post(f"{API}/listen-events", json={}, headers=world.hdr()).status_code == 422
    )
    assert stored(world.conn) == []
    assert counts(post(world, [body(ev(eid)) for _ in range(100)])) == (100, 0, 0)


def test_no_bearer_or_a_bad_one_is_401_and_no_listener_is_404(world: World) -> None:
    e = [body(ev(1))]
    for headers in ({}, world.site.bearer("nope")):
        r = world.client.post(f"{API}/listen-events", json={"events": e}, headers=headers)
        assert r.status_code == 401 and r.json() == {"error": "unauthenticated"}
        assert r.headers["www-authenticate"] == "Bearer"
    token = world.site.token_for(make_user(world.conn, "lone@example.test"))
    r = world.client.post(
        f"{API}/listen-events", json={"events": e}, headers=world.site.bearer(token)
    )
    assert r.status_code == 404 and r.json() == {"error": "not_found"}
    assert stored(world.conn) == []


@pytest.mark.anyio
async def test_the_61st_batch_in_an_hour_is_429_and_ingests_nothing(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    for _ in range(60):
        assert post(world, [body(ev(eid))]).status_code == 200
    r = post(world, [body(ev(eid, 1))])
    assert r.status_code == 429 and r.json() == {"error": "rate_limited"}
    assert len(stored(world.conn)) == 60
    assert all(row["chapter_index"] == 0 for row in stored(world.conn))
    assert post(world, [body(ev(eid))], "bea").status_code == 200  # the limit is per user
    world.site.clock.now = NOW + dt.timedelta(hours=1, minutes=1)
    assert post(world, [body(ev(eid, 1, at=world.site.clock.now))]).status_code == 200


# ── Account deletion ───────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_deleting_an_account_removes_its_events_and_keeps_another_listeners(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    assert counts(post(world, [body(ev(eid)), body(ev(eid, 1))])) == (2, 0, 0)
    owned_by(world.conn, eid, world.bea)
    assert counts(post(world, [body(ev(eid))], "bea")) == (1, 0, 0)
    account.delete_account(world.conn, world.ada_user, now=NOW)
    assert [r["listener_id"] for r in stored(world.conn)] == [world.bea]


# ── Logs (EI-8) ────────────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_one_log_line_with_counts_and_the_listener_only(
    world: World, new_source: NewSource, caplog: pytest.LogCaptureFixture
) -> None:
    eid = await story_episode(world, new_source)
    e = ev(eid, 1, kind="complete", position_ms=31_337)
    with caplog.at_level(logging.DEBUG):
        assert post(world, [body(e)]).status_code == 200
    lines = [r.getMessage() for r in caplog.records if r.name == "earbrief.listen_events"]
    assert lines == [f"listen events: listener-{world.ada}, 1 accepted, 0 duplicates, 0 rejected"]
    logged = "\n".join(r.getMessage() for r in caplog.records)
    for secret in (
        str(e.client_event_id),
        "31337",
        "31_337",
        "complete",
        e.occurred_at.isoformat(),
    ):
        assert secret not in logged
