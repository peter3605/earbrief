"""EAR-B32a tester probes: `POST /account/time-zone` access like its sibling `/account/*` POSTs
(signed out, deleted, sign-in off, no listener, unstarted, same-origin), and the empty or
missing `time_zone` field on both forms."""

from __future__ import annotations

from sqlalchemy import Connection, text

from earbrief import accounts
from earbrief.listeners import DEFAULT_TIME_ZONE, set_time_zone
from earbrief.web.app import SESSION_COOKIE
from test_account_deletion import post_delete
from test_account_pages import GOOD, Env, build, call
from test_account_pages import env as env
from test_accounts import T0, user
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_onboarding import OSite, finish_flow, invite, listener_of
from test_onboarding import site as site

PATH = "/account/time-zone"
DATA = {"time_zone": "Asia/Tokyo"}


def zone_of(conn: Connection, listener: int) -> str | None:
    return conn.execute(
        text("SELECT time_zone FROM listeners WHERE id = :l"), {"l": listener}
    ).scalar_one_or_none()


# ── Access, like the sibling routes ────────────────────────────────────────


def test_sign_in_off_is_404_and_saves_nothing(conn, tmp_path, clock) -> None:
    off = build(conn, tmp_path, None, clock, mailer=None)
    off.login()
    assert call(off.client, "POST", PATH, DATA).status_code == 404
    assert call(off.client, "POST", "/account/topics", {"topics": ["world"]}).status_code == 404
    assert zone_of(conn, off.me) == DEFAULT_TIME_ZONE


def test_signed_out_is_404_and_saves_nothing(env: Env) -> None:
    env.client.cookies.clear()
    assert call(env.client, "POST", PATH, DATA).status_code == 404
    env.client.cookies.set(SESSION_COOKIE, "not-a-real-session")
    assert call(env.client, "POST", PATH, DATA).status_code == 404
    assert zone_of(env.conn, env.me) == DEFAULT_TIME_ZONE


def test_a_user_with_no_listener_is_404(env: Env) -> None:
    bare = user(env.conn, "cy@example.test")
    env.client.cookies.clear()
    env.client.cookies.set(SESSION_COOKIE, accounts.create_session(env.conn, bare, now=T0))
    assert call(env.client, "POST", PATH, DATA).status_code == 404
    assert zone_of(env.conn, env.me) == DEFAULT_TIME_ZONE
    assert zone_of(env.conn, env.them) == DEFAULT_TIME_ZONE


def test_an_unstarted_listener_goes_to_onboarding_and_saves_nothing(env: Env) -> None:
    env.conn.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": env.me})
    r = call(env.client, "POST", PATH, DATA)
    assert r.status_code == 303 and r.headers["location"] == "/onboarding/topics"
    assert zone_of(env.conn, env.me) == DEFAULT_TIME_ZONE


def test_after_deleting_the_account_the_old_session_is_404(env: Env) -> None:
    old = env.client.cookies.get(SESSION_COOKIE)
    assert post_delete(env, headers={"Origin": GOOD}).status_code == 200
    env.client.cookies.clear()
    env.client.cookies.set(SESSION_COOKIE, old)
    assert call(env.client, "POST", PATH, DATA).status_code == 404
    assert call(env.client, "POST", "/account/topics", {"topics": ["world"]}).status_code == 404
    assert zone_of(env.conn, env.them) == DEFAULT_TIME_ZONE


def test_foreign_origin_is_403_site_origin_and_no_origin_save(env: Env) -> None:
    foreign = {"Origin": "https://evil.example.test"}
    assert env.client.post(PATH, data=DATA, headers=foreign).status_code == 403
    assert env.client.post(PATH, data=DATA, headers={"Origin": "null"}).status_code == 403
    assert zone_of(env.conn, env.me) == DEFAULT_TIME_ZONE
    r = env.client.post(PATH, data=DATA, headers={"Origin": GOOD}, follow_redirects=False)
    assert r.status_code == 303 and zone_of(env.conn, env.me) == "Asia/Tokyo"
    r = env.client.post(PATH, data={"time_zone": "UTC"}, follow_redirects=False)
    assert r.status_code == 303 and zone_of(env.conn, env.me) == "UTC"


# ── Empty and missing field ────────────────────────────────────────────────


def test_account_empty_or_missing_zone_is_400_and_changes_nothing(env: Env) -> None:
    set_time_zone(env.conn, env.me, "Asia/Tokyo")
    r = env.client.post(PATH, data={"time_zone": ""}, follow_redirects=False)
    assert r.status_code == 400 and "Pick a time zone from the list." in r.text
    assert zone_of(env.conn, env.me) == "Asia/Tokyo"
    r = env.client.post(PATH, data={"other": "x"}, follow_redirects=False)
    assert r.status_code == 400 and "Pick a time zone from the list." in r.text
    assert zone_of(env.conn, env.me) == "Asia/Tokyo"


def test_onboarding_empty_zone_is_400_and_starts_nothing(site: OSite, conn: Connection) -> None:
    invite(site)
    site.client.post("/onboarding/topics", data={"topics": ["world"]})
    r = site.client.post("/onboarding/about", data={"want": "w", "time_zone": ""})
    assert r.status_code == 400 and "Pick a time zone from the list." in r.text
    lid = listener_of(conn)
    started = conn.execute(
        text("SELECT started_at FROM listeners WHERE id = :l"), {"l": lid}
    ).scalar_one()
    assert started is None


def test_onboarding_missing_field_after_a_rejected_zone_saves_et(
    site: OSite, conn: Connection
) -> None:
    invite(site)
    lid = listener_of(conn)
    # Put a non-default zone in place first, so "saves ET" is distinguishable from "saves nothing".
    set_time_zone(conn, lid, "Asia/Tokyo")
    finish_flow(site, want="x")
    assert zone_of(conn, lid) == DEFAULT_TIME_ZONE
