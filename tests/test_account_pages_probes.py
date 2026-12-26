"""EAR-60 tester probes: the account pages' edges the implementer's tests leave open.

The same-origin check on every session POST (``/feedback/rules``, ``/feedback/rate``,
``/listen/<id>/rate`` and the rule toggle, not only the add forms) and on Origin variants; token
POSTs untouched by it; an invalid or empty ``t`` beside a valid session on every feedback POST;
EI-4 on the session's ``/feedback`` rule toggle and ratings; a session for a started listener with
a real, signed episode still opening none of ``/feed.xml``, ``/audio``, ``/chapters`` and
``/admin``; and session-reached pages carrying no ``t`` anywhere, with media signing on.
"""

from __future__ import annotations

import re

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import listeners, preferences
from test_account_pages import Env, build, episode_for
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_multi_listener import owned_by
from test_player import SPANS
from test_tts import scripted_episode
from test_web import TOKEN, published, timed

KEY = "k" * 43
FOREIGN = [
    "https://evil.example.test",
    "null",
    "http://earbrief.example.test",
    "https://earbrief.example.test:8443",
    "https://evil.earbrief.example.test",
    "https://earbrief.example.test.evil.test",
]


@pytest.fixture
def env(conn, tmp_path, mail, clock) -> Env:
    return build(conn, tmp_path, mail, clock, media_signing_key=KEY)


async def rated_episode(env: Env, conn: Connection, new_source: NewSource, listener: int):
    eid = await scripted_episode(conn, new_source, stories=2)
    published(conn, env.audio, episode_id=eid)
    owned_by(conn, eid, listener)
    timed(conn, eid, SPANS)
    seg = conn.execute(
        text("SELECT id FROM segments WHERE episode_id = :e AND kind = 'story' ORDER BY position"),
        {"e": eid},
    ).scalars().all()  # fmt: skip
    return eid, seg


def ratings(conn: Connection, segment_id: int) -> list[int]:
    return list(
        conn.execute(
            text("SELECT rating FROM segment_ratings WHERE segment_id = :s"), {"s": segment_id}
        ).scalars()
    )


def gossip_rule(env: Env, listener: int) -> int:
    return preferences.store(
        env.conn, "no gossip", [preferences.Rule(scope=("topic", "gossip"), action="exclude")],
        episode_id=None, listener_id=listener,
    )  # fmt: skip


def active(env: Env, listener: int) -> bool:
    return preferences.submissions(env.conn, listener_id=listener)[0].rules[0][1].active


def carries_t(html: str) -> bool:
    """A ``t`` query parameter or form field anywhere in the page."""
    html = html.replace("&amp;", "&")
    return bool(re.search(r"[?&]t=|name=\"t\"|name='t'", html))


# ── Same origin on every session POST ──────────────────────────────────────


@pytest.mark.anyio
@pytest.mark.parametrize("origin", FOREIGN)
async def test_every_session_post_refuses_a_foreign_origin(
    env: Env, conn: Connection, new_source: NewSource, origin: str
) -> None:
    eid, seg = await rated_episode(env, conn, new_source, env.me)
    pid = gossip_rule(env, env.me)
    h = {"Origin": origin}
    c = env.client
    posts = [
        c.post(f"/listen/{eid}/rate", data={"segment_id": seg[0], "rating": 1}, headers=h),
        c.post(f"/listen/{eid}/rate", data={"segment_id": seg[0], "rating": 1},
               headers={**h, "Accept": "application/json"}),
        c.post("/feedback/rate", params={"e": eid}, data={"segment_id": seg[0], "rating": 1},
               headers=h),
        c.post("/feedback/rules", params={"e": eid},
               data={"preference_id": pid, "index": 0, "active": "false"}, headers=h),
        c.post("/feedback", params={"e": eid}, data={"text": "less sport"}, headers=h),
        c.post("/account/rules/toggle", data={"preference_id": pid, "index": 0, "active": "0"},
               headers=h),
        c.post("/account/rules", data={"text": "less sport"}, headers=h),
        c.post("/account/topics", data={"topics": ["world"]}, headers=h),
        c.post("/account/feed-link", headers=h),
    ]  # fmt: skip
    assert [r.status_code for r in posts] == [403] * len(posts)
    assert ratings(conn, seg[0]) == []
    assert active(env, env.me) is True
    assert len(preferences.submissions(conn, listener_id=env.me)) == 1
    assert env.llm.requests == []


@pytest.mark.anyio
async def test_session_rating_and_toggle_work_with_the_sites_origin(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid, seg = await rated_episode(env, conn, new_source, env.me)
    pid = gossip_rule(env, env.me)
    h = {"Origin": "https://EARBRIEF.example.test:443"}
    r = env.client.post(f"/listen/{eid}/rate", data={"segment_id": seg[0], "rating": 1},
                        headers={**h, "Accept": "application/json"})  # fmt: skip
    assert r.status_code == 200 and r.json() == {"segment_id": seg[0], "rating": 1}
    assert ratings(conn, seg[0]) == [1]
    r = env.client.post("/feedback/rules", params={"e": eid},
                        data={"preference_id": pid, "index": 0, "active": "false"},
                        follow_redirects=False)  # fmt: skip
    assert r.status_code == 303 and not carries_t(r.headers["location"])
    assert active(env, env.me) is False


@pytest.mark.anyio
async def test_a_token_post_is_not_held_to_the_origin_check(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid, seg = await rated_episode(env, conn, new_source, listeners.PRIMARY)
    env.client.cookies.clear()
    r = env.client.post("/feedback/rate", params={"e": eid, "t": TOKEN},
                        data={"segment_id": seg[0], "rating": -1},
                        headers={"Origin": "https://evil.example.test"},
                        follow_redirects=False)  # fmt: skip
    assert r.status_code == 303 and f"t={TOKEN}" in r.headers["location"]
    assert ratings(conn, seg[0]) == [-1]


# ── A present t always decides ─────────────────────────────────────────────


@pytest.mark.anyio
@pytest.mark.parametrize("bad", ["wrong", ""])
async def test_an_invalid_or_empty_t_beside_a_valid_session_is_404_on_every_route(
    env: Env, conn: Connection, new_source: NewSource, bad: str
) -> None:
    eid, seg = await rated_episode(env, conn, new_source, env.me)
    pid = gossip_rule(env, env.me)
    c = env.client
    q = {"e": eid, "t": bad}
    responses = [
        c.get("/feedback", params=q),
        c.get(f"/listen/{eid}", params={"t": bad}),
        c.post(f"/listen/{eid}/rate", params={"t": bad}, data={"segment_id": seg[0], "rating": 1}),
        c.post("/feedback/rate", params=q, data={"segment_id": seg[0], "rating": 1}),
        c.post("/feedback/rules", params=q,
               data={"preference_id": pid, "index": 0, "active": "false"}),
        c.post("/feedback", params=q, data={"text": "less sport"}),
    ]  # fmt: skip
    assert [r.status_code for r in responses] == [404] * len(responses)
    assert ratings(conn, seg[0]) == [] and active(env, env.me) is True
    assert len(preferences.submissions(conn, listener_id=env.me)) == 1


# ── EI-4 through the session's /feedback ───────────────────────────────────


@pytest.mark.anyio
async def test_a_session_cannot_toggle_or_rate_another_listeners_rows_via_feedback(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    mine, my_seg = await rated_episode(env, conn, new_source, env.me)
    theirs = episode_for(env, env.them, "2026-11-07")
    their_pid = gossip_rule(env, env.them)
    # Their preference through my own episode's page: 404, unchanged.
    form = {"preference_id": their_pid, "index": 0, "active": "false"}
    r = env.client.post("/feedback/rules", params={"e": mine}, data=form)
    assert r.status_code == 404 and active(env, env.them) is True
    # Their episode by id: 404 on every route, and nothing of theirs is shown.
    for r in (
        env.client.get("/feedback", params={"e": theirs}),
        env.client.post("/feedback/rate", params={"e": theirs},
                        data={"segment_id": my_seg[0], "rating": 1}),
        env.client.post("/feedback", params={"e": theirs}, data={"text": "x"}),
    ):  # fmt: skip
        assert r.status_code == 404 and "no gossip" not in r.text
    # My segment rated against their episode id is refused too.
    assert ratings(conn, my_seg[0]) == []
    assert preferences.submissions(conn, listener_id=env.them)[0].text_raw == "no gossip"
    assert len(preferences.submissions(conn, listener_id=env.me)) == 0


def test_an_unstarted_listeners_session_opens_no_feedback_page(conn, tmp_path, mail, clock) -> None:
    e = build(conn, tmp_path, mail, clock)
    eid = episode_for(e, e.me)
    assert e.client.get("/feedback", params={"e": eid}).status_code == 200
    conn.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": e.me})
    assert e.client.get("/feedback", params={"e": eid}).status_code == 404
    assert e.client.get(f"/listen/{eid}").status_code == 404


def test_with_sign_in_off_a_session_opens_no_feedback_page(conn, tmp_path, clock) -> None:
    off = build(conn, tmp_path, None, clock, mailer=None)
    eid = episode_for(off, off.me)
    assert off.client.get("/feedback", params={"e": eid}).status_code == 404
    assert off.client.get(f"/listen/{eid}").status_code == 404


# ── A session never opens the token and signed routes ──────────────────────


@pytest.mark.anyio
async def test_a_started_listeners_session_opens_no_feed_audio_chapters_or_admin(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid, _ = await rated_episode(env, conn, new_source, env.me)
    assert env.client.get("/account").status_code == 200  # the session is good
    for path in ("/feed.xml", f"/audio/{eid}.mp3", f"/chapters/{eid}.json", "/admin",
                 "/admin/metrics"):  # fmt: skip
        assert env.client.get(path).status_code == 404, path


# ── Session pages carry no t ───────────────────────────────────────────────


@pytest.mark.anyio
async def test_session_pages_and_redirects_carry_no_t_with_signed_media(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid, seg = await rated_episode(env, conn, new_source, env.me)
    for path in ("/account", f"/listen/{eid}", f"/feedback?e={eid}", "/account/rules",
                 "/account/topics", "/account/feed", "/account/settings"):  # fmt: skip
        r = env.client.get(path)
        assert r.status_code == 200, path
        assert not carries_t(r.text), path
    html = env.client.get("/account").text
    assert f"/audio/{eid}.mp3?s=" in html.replace("&amp;", "&")
    r = env.client.post(f"/listen/{eid}/rate", data={"segment_id": seg[0], "rating": 1},
                        follow_redirects=False)  # fmt: skip
    assert r.status_code == 303
    assert r.headers["location"] == f"/listen/{eid}#chapter-{seg[0]}"
    # The token-reached page still carries it, for the old show-notes links.
    owned_by(conn, eid, listeners.PRIMARY)
    env.client.cookies.clear()
    assert carries_t(env.client.get(f"/listen/{eid}", params={"t": TOKEN}).text)


def test_the_account_page_escapes_a_hostile_email(conn, tmp_path, mail, clock) -> None:
    e = build(conn, tmp_path, mail, clock)
    conn.execute(
        text("UPDATE users SET email = :m WHERE id = :u"),
        {"m": '"><script>x()</script>@example.test', "u": e.me_user},
    )
    html = e.client.get("/account/settings").text
    assert "<script>x()" not in html and "&lt;script&gt;" in html


# ── Fix round 1: the model call runs once when it raises ───────────────────


@pytest.mark.anyio
async def test_run_calls_the_model_once_when_it_raises_in_a_request_worker_thread() -> None:
    """The path a request takes (sync route in a worker thread, as ``POST /feedback``). The old
    ``_run`` caught the call's own ``RuntimeError`` here and ran it a second time."""
    import anyio.to_thread

    from earbrief import account

    calls: list[int] = []

    async def boom() -> None:
        calls.append(1)
        raise RuntimeError("provider failed")

    def in_worker() -> str:
        try:
            account._run(boom)
        except RuntimeError as exc:
            return str(exc)
        return "no error"

    assert await anyio.to_thread.run_sync(in_worker) == "provider failed"
    assert calls == [1]

    async def fine() -> int:
        return 7

    assert await anyio.to_thread.run_sync(lambda: account._run(fine)) == 7
