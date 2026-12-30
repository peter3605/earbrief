"""EAR-B52: ``PUT /api/v1/me/time-zone`` and ``POST /api/v1/me/shows`` (docs/specs/api.md), and
the plain wording of ``GET /api/v1/rules``."""

from __future__ import annotations

import datetime as dt
import html
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, text

from earbrief import account, accounts, opml, preferences
from earbrief.llm import FakeLLMClient
from earbrief.mailer import FakeMailer
from earbrief.web.app import RULES_LIMIT, create_app
from test_accounts import make_config
from test_api import API, make_user
from test_api_listener import World
from test_api_listener import world as world
from test_import_transactions import Hooked, Listener
from test_your_mix import Embedder, stored

SHOW = "Zanzibar Quarterly Hour"


def export(*names: str) -> str:
    body = "".join(f'<outline type="rss" text="{html.escape(n)}"/>' for n in names)
    return f'<opml version="2.0"><body>{body}</body></opml>'


def start(conn: Connection, listener: int) -> None:
    conn.execute(text("UPDATE listeners SET started_at = now() WHERE id = :l"), {"l": listener})


def zones(conn: Connection) -> dict[int, str]:
    rows = conn.execute(text("SELECT id, time_zone FROM listeners"))
    return {row.id: row.time_zone for row in rows}


def set_zone(world: World, zone: object, **kw: object):
    kw.setdefault("headers", world.hdr())
    return world.client.put(f"{API}/me/time-zone", json={"time_zone": zone}, **kw)  # type: ignore[arg-type]


def upload(world: World, data: str, who: str = "ada"):
    return world.client.post(f"{API}/me/shows", json={"opml": data}, headers=world.hdr(who))


@pytest.fixture
def started(world: World) -> World:
    start(world.conn, world.ada)
    start(world.conn, world.bea)
    world.llm = Embedder()  # type: ignore[assignment]
    world.client.app.state.llm_client = world.llm
    return world


# ── Time zone ──────────────────────────────────────────────────────────────


def test_the_time_zone_is_saved_for_this_listener_only(world: World) -> None:
    before = zones(world.conn)
    r = set_zone(world, "Europe/Lisbon")
    assert r.status_code == 200
    delivery = world.get("/me").json()["listener"]["delivery"]
    assert delivery and r.json() == {"time_zone": "Europe/Lisbon", "delivery": delivery}
    assert zones(world.conn) == before | {world.ada: "Europe/Lisbon"}
    assert world.get("/me").json()["listener"]["time_zone"] == "Europe/Lisbon"


@pytest.mark.parametrize("bad", ["Mars/Olympus", "", "europe/lisbon", "x" * 101, 3, None])
def test_a_bad_time_zone_writes_nothing(world: World, bad: object) -> None:
    before = zones(world.conn)
    r = set_zone(world, bad)
    assert r.status_code == 422
    if isinstance(bad, str) and len(bad) <= 100:
        assert r.json() == {"error": "time_zone"}
    assert zones(world.conn) == before


def test_time_zone_without_a_bearer_or_a_listener(world: World) -> None:
    before = zones(world.conn)
    r = set_zone(world, "Europe/Lisbon", headers={})
    assert (r.status_code, r.json()) == (401, {"error": "unauthenticated"})
    nobody = make_user(world.conn, "nobody@example.test")
    r = set_zone(world, "Europe/Lisbon", headers=world.site.bearer(world.site.token_for(nobody)))
    assert (r.status_code, r.json()) == (404, {"error": "not_found"})
    assert zones(world.conn) == before


# ── Show import ────────────────────────────────────────────────────────────


def test_an_import_adds_the_shows_and_counts_them(started: World) -> None:
    theirs = stored(started.conn, started.bea)
    r = upload(started, export(SHOW, "Second Show"))
    assert (r.status_code, r.json()) == (200, {"added": 2})
    assert stored(started.conn, started.ada)[0][0] == [SHOW, "Second Show"]
    assert stored(started.conn, started.bea) == theirs
    r = upload(started, export(SHOW))
    assert (r.status_code, r.json()) == (200, {"added": 0})


@pytest.mark.parametrize(("data", "code"), [("nope", "opml"), ("", "opml"), (export(), "no_shows")])
def test_a_refused_file_stores_nothing(started: World, data: str, code: str) -> None:
    before = stored(started.conn, started.ada)
    r = upload(started, data)
    assert (r.status_code, r.json()) == (422, {"error": code})
    assert stored(started.conn, started.ada) == before
    assert started.llm.embed_requests == []  # type: ignore[attr-defined]


def test_a_file_over_the_size_in_bytes_is_422(started: World) -> None:
    too_many_bytes = "é" * (opml.MAX_OPML_BYTES // 2 + 1)  # fewer characters than bytes
    assert len(too_many_bytes) < opml.MAX_OPML_BYTES
    assert upload(started, too_many_bytes).status_code == 422
    assert started.llm.embed_requests == []  # type: ignore[attr-defined]


@pytest.mark.parametrize("broken", [Embedder(RuntimeError("down")), None])
def test_without_a_model_it_is_503(started: World, broken: object) -> None:
    started.client.app.state.llm_client = broken
    before = stored(started.conn, started.ada)
    r = upload(started, export(SHOW))
    assert (r.status_code, r.json()) == (503, {"error": "unavailable"})
    assert stored(started.conn, started.ada) == before


def test_a_refusal_keeps_its_place_in_the_limit(started: World) -> None:
    for _ in range(RULES_LIMIT):
        assert upload(started, "nope").status_code == 422
    r = upload(started, export(SHOW))
    assert (r.status_code, r.json()) == (429, {"error": "rate_limited"})
    assert started.llm.embed_requests == []  # type: ignore[attr-defined]
    assert upload(started, export(SHOW), "bea").status_code == 200  # the key is the user


def test_not_started_is_404_and_a_bad_bearer_401(world: World) -> None:
    llm = Embedder()
    world.client.app.state.llm_client = llm
    unstart = text("UPDATE listeners SET started_at = NULL WHERE id = :l")
    world.conn.execute(unstart, {"l": world.ada})
    r = upload(world, export(SHOW))
    assert (r.status_code, r.json()) == (404, {"error": "not_found"})
    start(world.conn, world.ada)
    web = accounts.create_session(world.conn, world.ada_user, now=dt.datetime.now(dt.UTC))
    for headers in ({}, world.site.bearer("nope"), world.site.bearer(web)):
        r = world.client.post(f"{API}/me/shows", json={"opml": export(SHOW)}, headers=headers)
        assert (r.status_code, r.json()) == (401, {"error": "unauthenticated"})
    assert llm.embed_requests == []


def test_a_listener_deleted_during_the_call_is_404(started: World) -> None:
    class Gone(FakeLLMClient):
        async def embed(self, texts, *, model):
            result = await super().embed(texts, model=model)
            account.delete_account(started.conn, started.ada_user, now=dt.datetime.now(dt.UTC))
            return result

    started.client.app.state.llm_client = Gone()
    r = upload(started, export(SHOW))
    assert (r.status_code, r.json()) == (404, {"error": "not_found"})


def test_no_show_title_or_file_is_logged(started: World, caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        assert upload(started, export(SHOW)).status_code == 200
        assert upload(started, f"<html>{SHOW}</html>").status_code == 422
        started.client.app.state.llm_client = Embedder(RuntimeError(SHOW))
        assert upload(started, export("Other " + SHOW)).status_code == 503
    assert "import" in caplog.text and "Zanzibar" not in caplog.text


@pytest.fixture
def listener(engine: Engine):
    made = Listener(engine, "api-import")
    try:
        yield made
    finally:
        made.remove()


def test_no_transaction_is_open_during_the_model_call(
    engine: Engine, listener: Listener, tmp_path: Path
) -> None:
    seen: dict[str, object] = {}

    def look() -> None:
        with engine.begin() as other:
            seen["open"] = other.execute(
                text("""
                    SELECT count(*) FROM pg_stat_activity
                    WHERE datname = current_database() AND pid <> pg_backend_pid()
                      AND xact_start IS NOT NULL
                      AND backend_type = 'client backend'
                """)
            ).scalar_one()
            seen["events"] = other.execute(
                text("SELECT count(*) FROM rate_events WHERE key_hash = :k"), {"k": listener.key}
            ).scalar_one()

    with engine.begin() as conn:
        token = accounts.create_session(
            conn, listener.user, kind="api", now=dt.datetime.now(dt.UTC)
        )
    app = create_app(make_config(tmp_path, FakeMailer()), llm_client=Hooked(look), engine=engine)
    r = TestClient(app, base_url="https://testserver").post(
        f"{API}/me/shows",
        json={"opml": export(SHOW)},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert (r.status_code, r.json()) == (200, {"added": 1})
    assert seen == {"open": 0, "events": 1}


# ── Rules ──────────────────────────────────────────────────────────────────


def test_rules_are_listed_in_plain_words(world: World) -> None:
    preferences.store(
        world.conn,
        "less gossip, more ai",
        [
            preferences.Rule(scope=("topic", "celebrity_gossip"), action="exclude"),
            preferences.Rule(scope=("topic", "ai"), action="multiply_score", factor=2.0),
        ],
        episode_id=None,
        listener_id=world.ada,
    )
    [group] = world.get("/rules").json()["groups"]
    assert [r["text"] for r in group["rules"]] == ["No celebrity gossip", "More ai"]
