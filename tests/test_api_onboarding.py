"""EAR-B26c: onboarding over the JSON API, and ``onboarding.submit_about`` (docs/specs/api.md).

Covers: the about route (the happy path with a feed URL that serves, a started listener and a saved
zone; the first-episode job only with ``FIRST_EPISODE_JOBS``; each error code: ``already_started``,
``topics_needed``, ``time_zone`` without using a try, ``opml`` with no model call, the sixth submit
in an hour, an over-long field; the feed off; ``no-store``; two racing submits); the first-episode
route and listener isolation (EI-4); the 404 for a bad credential on both routes; a JSON ``true``
rating; logs (EI-8); the schema; and the service function (each ``OnboardingError`` writes nothing,
a model failure still finishes). The web page's own tests are in ``test_onboarding.py``.
"""

from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from earbrief import jobs, listeners, onboarding, opml
from earbrief.web import media
from test_api import API, B26A_PATHS, B26B_PATHS, B26C_PATHS, B28A_PATHS, B52_PATHS, EMAIL
from test_api_listener import World, build
from test_cold_start import REPLY, SetupLLM
from test_onboarding import OPML
from test_preferences import BrokenLLM
from test_web import BASE

ZONE = "America/Los_Angeles"
TYPED = "Zq9TYPEDmarkerZq9"
OPML_MARK = "Zq9OPMLmarkerZq9"


@pytest.fixture
def world(conn: Connection, tmp_path: Path) -> World:
    return fresh(conn, tmp_path)


def fresh(conn: Connection, tmp_path: Path, **over: object) -> World:
    """Ada is signed in with topics chosen and not started; Bea is started."""
    world = build(conn, tmp_path, **over)
    conn.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": world.ada})
    onboarding.save_topics(conn, world.ada, ["world", "tech"], now=dt.datetime.now(dt.UTC))
    world.site.client.app.state.llm_client = world.llm = SetupLLM(REPLY)  # type: ignore[assignment]
    return world


def submit(world: World, who: str = "ada", **body: object):
    return world.client.post(f"{API}/onboarding/about", json=body, headers=world.hdr(who))


def started(conn: Connection, listener: int) -> bool:
    return onboarding.is_started(conn, listener)


def count(conn: Connection, sql: str, listener: int) -> int:
    return conn.execute(text(sql), {"l": listener}).scalar_one()


SETUPS = "SELECT count(*) FROM preferences WHERE listener_id = :l AND kind = 'setup'"
JOBS = "SELECT count(*) FROM jobs WHERE listener_id = :l"


# ── The about route ────────────────────────────────────────────────────────


def test_the_happy_path_returns_a_feed_url_that_serves_and_starts_the_listener(
    world: World,
) -> None:
    r = submit(
        world, want="more football", dont_want="less gossip", time_zone=ZONE, opml=OPML.decode()
    )
    assert r.status_code == 201 and r.headers["cache-control"] == "no-store"
    url = r.json()["feed_url"]
    assert url.startswith(BASE + "/feed.xml?t=")
    assert world.client.get("/feed.xml", params={"t": url.split("t=")[1]}).status_code == 200
    assert started(world.conn, world.ada)
    assert listeners.listener_time_zone(world.conn, world.ada).key == ZONE
    assert count(world.conn, SETUPS, world.ada) == 1
    assert world.llm.requests and world.llm.embed_requests
    assert "Tactics Weekly" in " ".join(" ".join(t) for t in world.llm.embed_requests)
    assert world.get("/me").json()["listener"]["started"] is True


def test_an_empty_body_uses_the_default_zone_and_no_job_without_the_setting(world: World) -> None:
    assert submit(world).status_code == 201
    assert listeners.listener_time_zone(world.conn, world.ada).key == listeners.DEFAULT_TIME_ZONE
    assert count(world.conn, JOBS, world.ada) == 0


def test_with_first_episode_jobs_exactly_one_job_is_queued(
    conn: Connection, tmp_path: Path
) -> None:
    world = fresh(conn, tmp_path, first_episode_jobs=True)
    assert submit(world).status_code == 201
    assert count(conn, JOBS, world.ada) == 1
    assert world.get("/onboarding/first-episode").json()["state"] == "queued"


def test_a_started_listener_gets_409_already_started(world: World) -> None:
    assert submit(world).status_code == 201
    llm_calls = world.llm.calls
    r = submit(world)
    assert (r.status_code, r.json()) == (409, {"error": "already_started"})
    assert world.llm.calls == llm_calls
    started_bea = submit(world, "bea")
    assert (started_bea.status_code, started_bea.json()) == (409, {"error": "already_started"})


def test_no_chosen_topics_gets_409_topics_needed(world: World) -> None:
    world.conn.execute(text("DELETE FROM listener_topics WHERE listener_id = :l"), {"l": world.ada})
    r = submit(world, want="x")
    assert (r.status_code, r.json()) == (409, {"error": "topics_needed"})
    assert world.llm.calls == 0 and not started(world.conn, world.ada)


def test_a_bad_zone_is_422_and_uses_no_try(world: World) -> None:
    for bad in ("Mars/Base", "", "x" * 101):
        r = submit(world, time_zone=bad)
        assert r.status_code == 422, bad
    assert submit(world, time_zone="Mars/Base").json() == {"error": "time_zone"}
    assert world.llm.calls == 0 and not started(world.conn, world.ada)
    assert world.conn.execute(text("SELECT count(*) FROM rate_events")).scalar_one() == 0
    assert submit(world, time_zone=ZONE).status_code == 201


def test_a_bad_opml_is_422_with_no_model_call_and_nothing_written(world: World) -> None:
    r = submit(world, opml="<html>nope</html>")
    assert (r.status_code, r.json()) == (422, {"error": "opml"})
    assert world.llm.calls == 0 and not started(world.conn, world.ada)
    assert count(world.conn, SETUPS, world.ada) == 0
    assert listeners.listener_time_zone(world.conn, world.ada).key == listeners.DEFAULT_TIME_ZONE


def test_the_sixth_submit_in_an_hour_is_429_with_no_model_call(world: World) -> None:
    for _ in range(5):
        assert submit(world, opml="nope").status_code == 422  # each one used a try
    r = submit(world)
    assert (r.status_code, r.json()) == (429, {"error": "rate_limited"})
    assert world.llm.calls == 0 and not started(world.conn, world.ada)
    world.site.clock.now += dt.timedelta(hours=1, minutes=1)
    assert submit(world).status_code == 201


def test_a_field_over_its_limit_is_422(world: World) -> None:
    too_many_bytes = "é" * (opml.MAX_OPML_BYTES // 2 + 1)  # fewer characters than bytes
    assert len(too_many_bytes) < opml.MAX_OPML_BYTES
    for body in (
        {"want": "x" * 2001},
        {"dont_want": "x" * 2001},
        {"opml": too_many_bytes},
        {"want": 5},
    ):
        assert submit(world, **body).status_code == 422, list(body)
    assert submit(world, want="x" * 2000, dont_want="y" * 2000).status_code == 201


def test_with_the_feed_off_feed_url_is_null_and_the_listener_still_starts(
    conn: Connection, tmp_path: Path
) -> None:
    world = fresh(conn, tmp_path, feed_token=None)
    r = submit(world)
    assert r.status_code == 201 and r.json() == {"feed_url": None}
    assert started(conn, world.ada)


def test_a_model_failure_still_starts_the_listener(world: World) -> None:
    world.site.client.app.state.llm_client = BrokenLLM()
    r = submit(world, want="football")
    assert r.status_code == 201 and r.json()["feed_url"]
    assert started(world.conn, world.ada) and count(world.conn, SETUPS, world.ada) == 1


def test_two_racing_submits_write_one_setup_and_one_job_and_both_get_201(
    conn: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = fresh(conn, tmp_path, first_episode_jobs=True)
    first = submit(world)
    # The second request got past the started check before the first committed.
    monkeypatch.setattr(onboarding, "is_started", lambda *a, **k: False)
    second = submit(world)
    assert first.status_code == second.status_code == 201
    assert first.json()["feed_url"] != second.json()["feed_url"]
    assert count(conn, SETUPS, world.ada) == 1 and count(conn, JOBS, world.ada) == 1
    token = second.json()["feed_url"].split("t=")[1]
    assert world.client.get("/feed.xml", params={"t": token}).status_code == 200


# ── The first-episode route ────────────────────────────────────────────────


def test_first_episode_answers_the_state_and_message_for_the_bearers_own_listener(
    world: World,
) -> None:
    r = world.get("/onboarding/first-episode")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json() == {"state": "none", "message": jobs.message("none", False)}
    for listener, status in ((world.ada, "running"), (world.bea, "published")):
        world.conn.execute(
            text(
                "INSERT INTO jobs (listener_id, kind, status, created_at)"
                " VALUES (:l, 'first_episode', :s, now())"
            ),
            {"l": listener, "s": status},
        )
    ada = world.get("/onboarding/first-episode").json()
    bea = world.get("/onboarding/first-episode", "bea").json()
    assert ada == {"state": "running", "message": jobs.message("running", False)}
    assert bea == {"state": "published", "message": jobs.message("published", False)}


ROUTES = [
    ("POST", "/onboarding/about", {}),
    ("GET", "/onboarding/first-episode", None),
]


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_a_bad_credential_is_a_401(world: World, method: str, path: str, body: object) -> None:
    web_token = world.conn.execute(text("SELECT 1")).scalar_one() and None
    from earbrief import accounts

    web_token = accounts.create_session(
        world.conn, world.ada_user, kind="web", now=world.site.clock.now
    )
    for headers in (
        {},
        world.site.bearer("not-a-token"),
        world.site.bearer(web_token),
        {"Authorization": "Basic abc"},
    ):
        r = world.client.request(method, API + path, json=body, headers=headers)
        assert (r.status_code, r.json()) == (401, {"error": "unauthenticated"}), headers
        assert r.headers["www-authenticate"] == "Bearer"
    assert not started(world.conn, world.ada)


def test_sign_in_off_makes_both_routes_404(conn: Connection, tmp_path: Path) -> None:
    world = fresh(conn, tmp_path, listen_salt=None)
    for method, path, body in ROUTES:
        r = world.client.request(method, API + path, json=body, headers=world.hdr())
        assert r.status_code == 404


def test_a_user_with_no_listener_is_a_404(world: World) -> None:
    world.conn.execute(
        text("UPDATE users SET listener_id = NULL WHERE id = :u"), {"u": world.ada_user}
    )
    for method, path, body in ROUTES:
        r = world.client.request(method, API + path, json=body, headers=world.hdr())
        assert r.status_code == 404


def test_one_listener_cannot_onboard_another(world: World) -> None:
    """The request carries no listener id: Bea's submit only ever touches Bea's listener."""
    other = world.conn.execute(
        text("SELECT started_at FROM listeners WHERE id = :l"), {"l": world.ada}
    ).scalar_one()
    assert other is None
    assert submit(world, "bea").status_code == 409
    assert not started(world.conn, world.ada) and count(world.conn, SETUPS, world.ada) == 0


# ── Strict ratings (carried from B26b) ─────────────────────────────────────


def test_a_json_true_rating_is_422_and_stores_nothing(world: World) -> None:
    for value in (True, False, 1.0, "1"):
        r = world.client.put(
            f"{API}/episodes/1/segments/1/rating", json={"rating": value}, headers=world.hdr()
        )
        assert r.status_code == 422, value
    assert world.conn.execute(text("SELECT count(*) FROM segment_ratings")).scalar_one() == 0


# ── Logs (EI-8) ────────────────────────────────────────────────────────────


def test_no_token_typed_text_or_opml_is_logged(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    media.install_log_redaction()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    marker_opml = OPML.decode().replace("Tactics Weekly", OPML_MARK)
    with caplog.at_level(logging.DEBUG):
        bad = submit(world, want=TYPED, opml="<html>" + OPML_MARK + "</html>")
        assert bad.status_code == 422
        world.site.client.app.state.llm_client = BrokenLLM()
        r = submit(world, want=TYPED, dont_want=TYPED, opml=marker_opml)
        url = r.json()["feed_url"]
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d', "203.0.113.7:5000", "GET", url, "1.1", 200
        )
        world.get("/onboarding/first-episode")
    logged = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "onboarding: OPML upload refused" in logged  # the lines were captured
    for secret in (world.ada_token, url.split("t=")[1], TYPED, OPML_MARK, EMAIL):
        assert secret not in logged
    assert "Authorization" not in logged and "Bearer" not in logged


# ── The schema ─────────────────────────────────────────────────────────────


def test_the_schema_holds_every_b26a_b_and_c_path(world: World) -> None:
    paths = world.client.get(f"{API}/openapi.json").json()["paths"]
    for path, ops in B26C_PATHS.items():
        assert set(paths[path]) == ops, path
    assert set(paths) == set(B26A_PATHS) | set(B26B_PATHS) | set(B26C_PATHS) | set(
        B28A_PATHS
    ) | set(B52_PATHS)


# ── The service ────────────────────────────────────────────────────────────

NOW = dt.datetime(2026, 11, 6, 12, tzinfo=dt.UTC)


def about(conn: Connection, listener: int, llm=None, **over: object) -> str:
    args: dict[str, object] = {
        "want": "football",
        "dont_want": "",
        "opml_data": None,
        "time_zone": ZONE,
        "llm": llm,
        "parse_model": "small",
        "embed_model": "embed",
        "first_episode_jobs": True,
        "now": NOW,
    }
    return onboarding.submit_about(conn, listener, **(args | over))  # type: ignore[arg-type]


def untouched(conn: Connection, listener: int) -> None:
    assert not started(conn, listener)
    assert count(conn, SETUPS, listener) == 0 and count(conn, JOBS, listener) == 0
    assert listeners.listener_time_zone(conn, listener).key == listeners.DEFAULT_TIME_ZONE
    assert count(conn, "SELECT count(*) FROM feed_tokens WHERE listener_id = :l", listener) == 0


@pytest.mark.parametrize(
    ("over", "code"),
    [
        ({"time_zone": "Mars/Base"}, "time-zone"),
        ({"opml_data": b"<html>nope</html>"}, "opml"),
        ({"opml_data": b"x" * (opml.MAX_OPML_BYTES + 1)}, "opml"),
        ({}, "no-topics"),
    ],
)
def test_submit_about_raises_each_error_and_writes_nothing(
    world: World, over: dict[str, object], code: str
) -> None:
    llm = SetupLLM(REPLY)
    if code == "no-topics":
        world.conn.execute(
            text("DELETE FROM listener_topics WHERE listener_id = :l"), {"l": world.ada}
        )
    with pytest.raises(onboarding.OnboardingError) as caught:
        about(world.conn, world.ada, llm, **over)
    assert caught.value.args[0] == code
    assert llm.calls == 0
    untouched(world.conn, world.ada)


@pytest.mark.parametrize("failure", ["no client", "raises"])
def test_submit_about_with_no_model_still_finishes_with_the_text_and_no_rules(
    world: World, failure: str
) -> None:
    token = about(world.conn, world.ada, None if failure == "no client" else BrokenLLM())
    assert token and started(world.conn, world.ada)
    row = world.conn.execute(
        text("SELECT text_raw, parsed_rules FROM preferences WHERE listener_id = :l"),
        {"l": world.ada},
    ).one()
    assert "football" in row.text_raw and row.parsed_rules == []
    assert count(world.conn, JOBS, world.ada) == 1


def test_submit_about_queues_no_job_when_the_setting_is_off(world: World) -> None:
    about(world.conn, world.ada, SetupLLM(REPLY), first_episode_jobs=False)
    assert count(world.conn, JOBS, world.ada) == 0 and started(world.conn, world.ada)
