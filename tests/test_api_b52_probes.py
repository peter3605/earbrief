"""EAR-B52, the tester's checks: isolation of the two routes, the browser's cookie, odd input and
the limit shared with the web page."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from earbrief.web.app import RULES_LIMIT
from test_api import API
from test_api_b52 import SHOW, export, set_zone, upload, zones
from test_api_b52 import started as started
from test_api_listener import World
from test_api_listener import world as world
from test_your_mix import stored


def test_one_listeners_calls_never_touch_the_other(started: World) -> None:
    """EI-4: whatever else the body names, only the bearer's own listener changes."""
    before, theirs = zones(started.conn), stored(started.conn, started.ada)
    r = started.client.put(
        f"{API}/me/time-zone",
        json={"time_zone": "Asia/Tokyo", "listener_id": started.ada, "id": started.ada},
        headers=started.hdr("bea"),
    )
    assert r.status_code == 200
    assert zones(started.conn) == before | {started.bea: "Asia/Tokyo"}
    r = started.client.post(
        f"{API}/me/shows",
        json={"opml": export(SHOW), "listener_id": started.ada},
        headers=started.hdr("bea"),
    )
    assert (r.status_code, r.json()) == (200, {"added": 1})
    assert stored(started.conn, started.ada) == theirs
    assert SHOW in stored(started.conn, started.bea)[0][0]


@pytest.mark.parametrize("zone", ["UTC\x00", "../../etc/passwd", " UTC", "UTC\n"])
def test_an_odd_zone_name_is_422_and_writes_nothing(world: World, zone: str) -> None:
    before = zones(world.conn)
    assert set_zone(world, zone).status_code == 422
    assert zones(world.conn) == before


def test_a_revoked_bearer_changes_nothing(started: World) -> None:
    headers = started.hdr()
    before, shows = zones(started.conn), stored(started.conn, started.ada)
    assert started.client.delete(f"{API}/session", headers=headers).status_code == 204
    assert set_zone(started, "Asia/Tokyo", headers=headers).status_code == 401
    r = started.client.post(f"{API}/me/shows", json={"opml": export(SHOW)}, headers=headers)
    assert r.status_code == 401
    assert zones(started.conn) == before
    assert stored(started.conn, started.ada) == shows


def test_the_import_limit_is_counted_under_the_webs_scope(started: World) -> None:
    for _ in range(RULES_LIMIT + 1):
        last = upload(started, "nope")
    assert last.status_code == 429
    scopes = started.conn.execute(
        text("SELECT scope, count(*) FROM rate_events WHERE scope = 'import' GROUP BY scope")
    ).all()
    assert [tuple(s) for s in scopes] == [("import", RULES_LIMIT + 1)]  # the refused one counts too
