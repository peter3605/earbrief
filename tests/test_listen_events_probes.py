"""EAR-B28a tester probes: the table as the spec defines it (columns, types, cascades, index, no
device data), the downgrade with rows present, the committed schema's body and reply, the
``occurred_at`` edges and ``received_at`` through the route's clock, nothing of a refused or
malformed batch in the logs (EI-8), and nothing outside ingestion and deletion touching the table
(EI-11).

Complements ``tests/test_listen_events.py`` (docs/specs/listen-events.md).
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import logging
import uuid
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text

from conftest import NewSource
from earbrief.listen_events import FUTURE_SLACK, MAX_AGE
from test_api_listener import World, episode_for, story_episode
from test_api_listener import world as world
from test_listen_events import body, counts, ev, post, stored

ROOT = Path(__file__).resolve().parent.parent


def test_the_table_matches_the_spec_and_holds_no_device_data(world: World) -> None:
    conn = world.conn
    cols = {
        r["column_name"]: (r["data_type"], r["is_nullable"])
        for r in conn.execute(
            text("""
                SELECT column_name, data_type, is_nullable FROM information_schema.columns
                WHERE table_name = 'app_listen_events'
            """)
        ).mappings()
    }
    assert set(cols) == {
        "id", "listener_id", "episode_id", "chapter_index", "segment_id", "kind", "position_ms",
        "client_event_id", "occurred_at", "received_at",
    }  # fmt: skip
    assert cols["chapter_index"] == ("smallint", "NO")
    assert cols["position_ms"] == ("integer", "NO")
    assert cols["kind"] == ("text", "NO")
    assert cols["client_event_id"] == ("uuid", "NO")
    assert cols["occurred_at"] == ("timestamp with time zone", "NO")
    assert cols["received_at"] == ("timestamp with time zone", "NO")
    assert cols["segment_id"][1] == "YES"
    assert cols["listener_id"][1] == cols["episode_id"][1] == "NO"

    def id_type(table: str) -> str:
        return conn.execute(
            text("""
                SELECT data_type FROM information_schema.columns
                WHERE table_name = :t AND column_name = 'id'
            """),
            {"t": table},
        ).scalar_one()

    # FK columns match the referenced ids' types, and each FK cascades on delete.
    fks = {
        r["col"]: (r["ref"], r["deltype"])
        for r in conn.execute(
            text("""
                SELECT a.attname AS col, c.confrelid::regclass::text AS ref,
                       c.confdeltype AS deltype
                FROM pg_constraint c
                JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
                WHERE c.conrelid = 'app_listen_events'::regclass AND c.contype = 'f'
            """)
        ).mappings()
    }
    assert fks == {
        "listener_id": ("listeners", "c"),
        "episode_id": ("episodes", "c"),
        "segment_id": ("segments", "c"),
    }
    for col, (ref, _) in fks.items():
        assert cols[col][0] == id_type(ref), col

    indexes = conn.execute(
        text("SELECT indexdef FROM pg_indexes WHERE tablename = 'app_listen_events'")
    ).scalars()
    defs = [d.replace(" ", "") for d in indexes]
    assert any("(listener_id,episode_id)" in d for d in defs), defs
    assert any("UNIQUE" in d.upper() and "(listener_id,client_event_id)" in d for d in defs), defs


def test_the_downgrade_with_rows_present_then_the_upgrade(world: World) -> None:
    conn = world.conn
    eid = episode_for(world, world.ada)
    conn.execute(
        text("""
            INSERT INTO app_listen_events (listener_id, episode_id, chapter_index, kind,
                                           position_ms, client_event_id, occurred_at, received_at)
            VALUES (:l, :e, 0, 'start', 0, :id, now(), now())
        """),
        {"l": world.ada, "e": eid, "id": uuid.uuid4()},
    )
    spec = importlib.util.spec_from_file_location(
        "migration_0031_probe", ROOT / "migrations/versions/0031_app_listen_events.py"
    )
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert conn.execute(text("SELECT to_regclass('public.app_listen_events')")).scalar() is None
        migration.upgrade()
    assert stored(conn) == []
    assert conn.execute(text("SELECT count(*) FROM episodes WHERE id = :e"), {"e": eid}).scalar()


def test_the_committed_schema_describes_the_body_and_the_reply() -> None:
    schema = json.loads((ROOT / "docs/api/openapi.json").read_text())
    op = schema["paths"]["/api/v1/listen-events"]["post"]
    ref = op["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    assert ref == "#/components/schemas/ListenEventsIn"
    reply = op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    assert reply == "#/components/schemas/ListenEventsOut"
    assert {"404", "422", "429"} <= set(op["responses"])
    comps = schema["components"]["schemas"]
    events = comps["ListenEventsIn"]["properties"]["events"]
    assert events["minItems"] == 1 and events["maxItems"] == 100
    assert events["items"]["$ref"] == "#/components/schemas/ListenEventIn"
    item = comps["ListenEventIn"]
    assert set(item["required"]) == {
        "id", "episode_id", "chapter", "kind", "position_ms", "occurred_at",
    }  # fmt: skip
    assert item["properties"]["kind"]["enum"] == ["start", "complete", "skip", "stop"]
    assert item["properties"]["chapter"]["minimum"] == 0
    assert item["properties"]["position_ms"]["minimum"] == 0
    assert set(comps["ListenEventsOut"]["required"]) == {"accepted", "duplicates", "rejected"}


@pytest.mark.anyio
async def test_the_route_uses_its_clock_for_the_edges_and_received_at(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    now = world.site.clock.now
    later = now + FUTURE_SLACK
    older = now - MAX_AGE
    events = [
        body(ev(eid, at=later)),
        body(ev(eid, at=older)),
        body(ev(eid, at=later + dt.timedelta(seconds=1))),
        body(ev(eid, at=older - dt.timedelta(seconds=1))),
    ]
    r = post(world, events)
    assert r.status_code == 200 and counts(r) == (2, 0, 2)
    rows = stored(world.conn)
    assert [row["occurred_at"] for row in rows] == [later, older]
    assert all(row["received_at"] == now for row in rows)


@pytest.mark.anyio
async def test_refused_and_malformed_batches_log_nothing_of_their_events(
    world: World, new_source: NewSource, caplog: pytest.LogCaptureFixture
) -> None:
    eid = await story_episode(world, new_source)
    cid = uuid.uuid4()
    marker = body(ev(eid, 2, kind="skip", cid=cid, position_ms=48_271))
    with caplog.at_level(logging.DEBUG):
        assert post(world, [marker | {"kind": "pause"}]).status_code == 422
        assert post(world, [marker | {"chapter": True}]).status_code == 422
        assert post(world, [marker], who="").status_code == 404
        assert post(world, [marker | {"episode_id": 999_999}]).status_code == 200
        assert post(world, [marker]).status_code == 200
    logged = "\n".join(r.getMessage() for r in caplog.records)
    for secret in (str(cid), cid.hex, "48271", "pause", marker["occurred_at"]):
        assert str(secret) not in logged, secret


def test_only_ingestion_and_deletion_write_and_signals_and_metrics_read_the_table() -> None:
    """EI-11: only ingestion and account deletion write the table; only the signals CTE
    (signals.py) and the metrics page (metrics.py) read it. No other module names it."""
    users = sorted(
        str(p.relative_to(ROOT))
        for p in (ROOT / "src").rglob("*.py")
        if "app_listen_events" in p.read_text()
    )
    assert users == [
        "src/earbrief/account.py",
        "src/earbrief/listen_events.py",
        "src/earbrief/metrics.py",
        "src/earbrief/signals.py",
    ]
