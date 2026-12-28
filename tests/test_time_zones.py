"""EAR-B32a: each listener's time zone (docs/specs/time-zone-delivery.md, Part A)."""

from __future__ import annotations

import importlib.util
import zoneinfo
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, text

from earbrief import listeners
from earbrief.listeners import (
    DEFAULT_TIME_ZONE,
    TIME_ZONES,
    listener_time_zone,
    set_time_zone,
    valid_time_zone,
)
from test_account_pages import Env, call
from test_account_pages import env as env
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_onboarding import OSite, finish_flow, invite, listener_of
from test_onboarding import site as site

ROOT = Path(__file__).resolve().parent.parent
BAD = [
    "",
    "../../etc",
    "<script>alert(1)</script>",
    "US/Pacific",
    "Mars/Olympus",
    "america/new_york",
]


def zone_of(conn: Connection, listener: int) -> str:
    return conn.execute(
        text("SELECT time_zone FROM listeners WHERE id = :l"), {"l": listener}
    ).scalar_one()


# ── Module ─────────────────────────────────────────────────────────────────


def test_the_zone_list_is_sorted_area_city_names_plus_utc() -> None:
    assert list(TIME_ZONES) == sorted(TIME_ZONES) and len(TIME_ZONES) > 300
    assert {"America/New_York", "Europe/London", "Pacific/Auckland", "UTC"} <= set(TIME_ZONES)
    assert "US/Pacific" not in TIME_ZONES and "EST5EDT" not in TIME_ZONES
    assert all(valid_time_zone(z) for z in TIME_ZONES)
    assert not any(valid_time_zone(z) for z in BAD)


def test_set_and_read_a_zone_by_listener(conn: Connection) -> None:
    a = listeners.create(conn, "ada").id
    b = listeners.create(conn, "bea").id
    assert listener_time_zone(conn, a) == zoneinfo.ZoneInfo(DEFAULT_TIME_ZONE)
    set_time_zone(conn, a, "Asia/Tokyo")
    assert listener_time_zone(conn, a) == zoneinfo.ZoneInfo("Asia/Tokyo")
    assert zone_of(conn, b) == DEFAULT_TIME_ZONE and zone_of(conn, 1) == DEFAULT_TIME_ZONE
    for name in BAD:
        with pytest.raises(ValueError):
            set_time_zone(conn, a, name)
    assert zone_of(conn, a) == "Asia/Tokyo"


# ── Migration 0028 ─────────────────────────────────────────────────────────


def test_migration_0028_adds_the_column_and_existing_rows_get_et(conn: Connection) -> None:
    spec = importlib.util.spec_from_file_location(
        "migration_0028", ROOT / "migrations/versions/0028_listener_time_zone.py"
    )
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    listeners.create(conn, "old")
    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        cols = conn.execute(
            text("SELECT 1 FROM information_schema.columns "
                 "WHERE table_name = 'listeners' AND column_name = 'time_zone'")
        ).all()  # fmt: skip
        assert cols == []
        migration.upgrade()
    rows = conn.execute(text("SELECT id, time_zone FROM listeners")).all()
    assert rows and {z for _, z in rows} == {"America/New_York"}
    assert 1 in {i for i, _ in rows}


# ── Onboarding ─────────────────────────────────────────────────────────────


def step_one(site: OSite) -> str:
    invite(site)
    return site.client.get("/onboarding/topics").text


def test_step_one_has_a_labelled_select_with_et_selected_and_the_script(site: OSite) -> None:
    html = step_one(site)
    assert '<label for="time_zone">Your time zone</label>' in html
    assert '<select id="time_zone" name="time_zone" aria-describedby="time_zone_hint">' in html
    assert (
        '<p class="field__hint" id="time_zone_hint">'
        "We start making your episode at 5am New York time every day.</p>" in html
    )
    assert '<option value="America/New_York" selected>' in html
    assert html.count(" selected>") == 1
    assert "Intl.DateTimeFormat().resolvedOptions().timeZone" in html


def test_posting_a_zone_saves_it(site: OSite, conn: Connection) -> None:
    invite(site)
    finish_flow(site, time_zone="Pacific/Auckland", want="x")
    assert zone_of(conn, listener_of(conn)) == "Pacific/Auckland"


def test_a_missing_field_saves_et(site: OSite, conn: Connection) -> None:
    invite(site)
    finish_flow(site, want="x")
    assert zone_of(conn, listener_of(conn)) == "America/New_York"


@pytest.mark.parametrize("bad", BAD)
def test_an_invalid_zone_re_renders_and_saves_nothing(
    site: OSite, conn: Connection, bad: str
) -> None:
    invite(site)
    form = {"topics": ["world"], "want": "kept words", "time_zone": bad}
    r = site.client.post("/onboarding/topics", data=form)
    assert r.status_code == 400 and 'role="alert"' in r.text
    assert "Pick a time zone from the list." in r.text and "kept words" in r.text
    assert "<script>alert(1)" not in r.text
    lid = listener_of(conn)
    assert zone_of(conn, lid) == "America/New_York"
    assert lid not in [x.id for x in listeners.all_listeners(conn)]  # still not started


# ── Account ────────────────────────────────────────────────────────────────


def test_topics_page_shows_the_current_zone_and_saves_a_change(env: Env) -> None:
    page = env.client.get("/account/mix").text
    assert (
        'action="/account/time-zone"' in page
        and '<option value="America/New_York" selected>' in page
    )
    r = env.client.post(
        "/account/time-zone", data={"time_zone": "Europe/London"}, follow_redirects=False
    )
    assert r.status_code == 303 and r.headers["location"] == "/account/mix?done=zone"
    assert zone_of(env.conn, env.me) == "Europe/London"
    page = env.client.get("/account/mix?done=zone").text
    assert '<option value="Europe/London" selected>' in page and "Saved." in page


@pytest.mark.parametrize("bad", BAD)
def test_an_invalid_zone_is_400_and_saves_nothing(env: Env, bad: str) -> None:
    env.client.post("/account/time-zone", data={"time_zone": "Asia/Tokyo"})
    r = env.client.post("/account/time-zone", data={"time_zone": bad})
    assert r.status_code == 400 and "Pick a time zone from the list." in r.text
    assert "<script>alert(1)" not in r.text
    assert zone_of(env.conn, env.me) == "Asia/Tokyo"


def test_one_listeners_change_never_touches_anothers(env: Env) -> None:
    set_time_zone(env.conn, env.them, "Asia/Kolkata")
    env.client.post("/account/time-zone", data={"time_zone": "Europe/Paris"})
    assert zone_of(env.conn, env.me) == "Europe/Paris"
    assert (
        zone_of(env.conn, env.them) == "Asia/Kolkata" and zone_of(env.conn, 1) == DEFAULT_TIME_ZONE
    )
    env.login("them")
    env.client.post("/account/time-zone", data={"time_zone": "UTC"})
    assert zone_of(env.conn, env.me) == "Europe/Paris" and zone_of(env.conn, env.them) == "UTC"


def test_signed_out_is_404_and_foreign_origin_403(env: Env, conn, tmp_path, clock) -> None:
    data = {"time_zone": "UTC"}
    env.client.cookies.clear()
    assert call(env.client, "POST", "/account/time-zone", data).status_code == 404
    env.login()
    foreign = {"Origin": "https://evil.example.test"}
    assert env.client.post("/account/time-zone", data=data, headers=foreign).status_code == 403
    assert zone_of(env.conn, env.me) == DEFAULT_TIME_ZONE
