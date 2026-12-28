"""EAR-60: the account pages (docs/specs/account-pages.md, decision 0012).

Covers: access for every page and POST (404 with no session or sign-in off, 303 for an unstarted
user); today's episode and the first-episode message; topics; rules (per listener, add, empty, the
rate limit, toggle, another listener's preference); the feed link (shown once, `no-store`, the old
token inside its grace, feed off); `/feedback` and `/listen` by session (own listener only, no `t`
in forms, an invalid `t` always 404, old `?t=` links); the same-origin check; EI-8 logging; and the
service functions.
"""

from __future__ import annotations

import logging
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import account, accounts, feed_tokens, listeners, preferences
from earbrief.llm import OfflineLLMClient
from earbrief.web.app import SESSION_COOKIE, WebConfig
from test_accounts import EMAIL, T0, count, make_config, user
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_multi_listener import owned_by
from test_onboarding import OSite, make, topics_of
from test_player import SPANS
from test_tts import scripted_episode
from test_web import TOKEN, published, timed

OTHER = "bea@example.test"
GOOD = "https://earbrief.example.test"


class Env:
    """A site with two started listeners; ``me`` is signed in, ``them`` has the other session."""

    site: OSite
    audio: WebConfig
    llm: OfflineLLMClient
    me: int
    them: int
    me_user: int
    them_user: int

    @property
    def client(self) -> TestClient:
        return self.site.client

    @property
    def conn(self) -> Connection:
        return self.site.conn

    def login(self, who: str = "me") -> None:
        uid = self.me_user if who == "me" else self.them_user
        self.client.cookies.clear()
        self.client.cookies.set(SESSION_COOKIE, accounts.create_session(self.conn, uid, now=T0))


def build(conn, tmp_path, mail, clock, **over) -> Env:
    env = Env()
    env.audio = make_config(tmp_path, None)
    env.llm = OfflineLLMClient(preferences.RESPONDERS)
    env.site = make(conn, tmp_path, mail, clock, llm=env.llm, **over)
    env.me = listeners.create(conn, "ada").id
    env.them = listeners.create(conn, "bea").id
    for lid in (env.me, env.them):
        conn.execute(text("UPDATE listeners SET started_at = now() WHERE id = :l"), {"l": lid})
        conn.execute(text("INSERT INTO profile (listener_id) VALUES (:l) ON CONFLICT DO NOTHING"),
                     {"l": lid})  # fmt: skip
    env.me_user = user(conn, EMAIL, listener_id=env.me)
    env.them_user = user(conn, OTHER, listener_id=env.them)
    env.login()
    return env


@pytest.fixture
def env(conn, tmp_path, mail, clock) -> Env:
    env = build(conn, tmp_path, mail, clock)
    env.config = (
        env.site.client.app.state.config if hasattr(env.site.client.app.state, "config") else None
    )
    return env


def episode_for(env: Env, listener: int, day: str = "2026-11-06", **kw) -> int:
    import datetime as dt

    return owned_by(
        env.conn,
        published(
            env.conn,
            env.audio,
            dt.date.fromisoformat(day),
            **kw,
        ),
        listener,
    )


# ── Access ─────────────────────────────────────────────────────────────────

GETS = [
    "/account",
    "/account/mix",
    "/account/topics",
    "/account/rules",
    "/account/feed",
    "/account/settings",
]
POSTS = [
    ("/account/topics", {"topics": ["world"]}),
    ("/account/rules", {"text": "less sport"}),
    ("/account/rules/toggle", {"preference_id": 1, "index": 0, "active": "0"}),
    ("/account/feed-link", {}),
    ("/account/mix/shows", {}),
]


def call(client: TestClient, method: str, path: str, data=None):
    return client.request(method, path, data=data, follow_redirects=False)


ALL = [("GET", p, None) for p in GETS] + [("POST", p, d) for p, d in POSTS]


@pytest.mark.parametrize(("method", "path", "data"), ALL)
def test_no_session_is_404(env: Env, method: str, path: str, data) -> None:
    env.client.cookies.clear()
    assert call(env.client, method, path, data).status_code == 404


@pytest.mark.parametrize(("method", "path", "data"), ALL)
def test_sign_in_off_is_404(conn, tmp_path, clock, method: str, path: str, data) -> None:
    off = build(conn, tmp_path, None, clock, mailer=None)
    off.login()
    assert call(off.client, method, path, data).status_code == 404


@pytest.mark.parametrize(("method", "path", "data"), ALL)
def test_an_unstarted_user_goes_to_onboarding(env: Env, method: str, path: str, data) -> None:
    env.conn.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": env.me})
    r = call(env.client, method, path, data)
    assert r.status_code == 303
    assert r.headers["location"] == "/onboarding/topics"


@pytest.mark.parametrize(("method", "path", "data"), [a for a in ALL if a[1] != "/account"])
def test_a_user_with_no_listener_is_404(conn, tmp_path, mail, clock, method, path, data) -> None:
    e = build(conn, tmp_path, mail, clock)
    bare = user(conn, "cy@example.test")
    e.client.cookies.clear()
    e.client.cookies.set(SESSION_COOKIE, accounts.create_session(conn, bare, now=T0))
    assert call(e.client, method, path, data).status_code == 404


def test_the_header_nav_lists_the_account_pages(env: Env) -> None:
    html = env.client.get("/account").text
    nav = html.split("<nav", 1)[1].split("</nav>", 1)[0]
    assert re.findall(r'href="([^"]+)"', nav) == [
        "/account",
        "/account/mix",
        "/account/settings",
    ]
    assert "Sign out" not in html
    settings = env.client.get("/account/settings").text
    assert 'href="/account/feed"' in settings
    assert 'action="/signout"' in settings and "Sign out" in settings


# ── Today's episode ────────────────────────────────────────────────────────


def test_account_shows_the_latest_published_episode_and_never_another_listeners(env: Env) -> None:
    older = episode_for(env, env.me, "2026-11-05")
    newer = episode_for(env, env.me, "2026-11-06")
    theirs = episode_for(env, env.them, "2026-11-07")
    html = env.client.get("/account").text
    assert f"/listen/{newer}/" in html or f"/audio/{newer}" in html
    assert f"/audio/{older}" not in html
    assert f"/audio/{theirs}" not in html and f"/listen/{theirs}" not in html
    assert "t=" not in re.sub(r"[a-z]t=", "", html)


def test_account_without_an_episode_shows_the_first_episode_message(env: Env) -> None:
    html = env.client.get("/account").text
    assert 'role="status"' in html
    assert (
        "We\u2019ll make your first episode in the next daily run, "
        "which starts at 5am New York time."
    ) in html
    env.conn.execute(
        text("INSERT INTO jobs (listener_id, kind, status, created_at) "
             "VALUES (:l, 'first_episode', 'running', now())"),
        {"l": env.me},
    )  # fmt: skip
    assert "Your first episode is being made now." in env.client.get("/account").text


@pytest.mark.anyio
async def test_thumbs_given_on_account_are_stored_for_that_listener(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid = await scripted_episode(conn, new_source, stories=2)
    published(conn, env.audio, episode_id=eid)
    owned_by(conn, eid, env.me)
    timed(conn, eid, SPANS)
    seg = conn.execute(
        text("SELECT id FROM segments WHERE episode_id = :e AND kind = 'story' ORDER BY position"),
        {"e": eid},
    ).scalars().all()  # fmt: skip
    html = env.client.get("/account").text
    assert f'name="segment_id" value="{seg[0]}"' in html
    assert f"/listen/{eid}/rate" in html
    r = env.client.post(f"/listen/{eid}/rate", data={"segment_id": seg[0], "rating": 1},
                        follow_redirects=False)  # fmt: skip
    assert r.status_code < 400
    assert conn.execute(text("SELECT rating FROM segment_ratings WHERE segment_id = :s"),
                        {"s": seg[0]}).scalar_one() == 1  # fmt: skip
    env.login("them")
    assert env.client.post(f"/listen/{eid}/rate", data={"segment_id": seg[1], "rating": 1},
                           follow_redirects=False).status_code == 404  # fmt: skip


# ── Topics ─────────────────────────────────────────────────────────────────


def test_topics_are_saved_and_pre_checked_on_return(env: Env) -> None:
    r = env.client.post("/account/topics", data={"topics": ["world", "ai"]}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/account/mix?done=topics"
    assert topics_of(env.conn, env.me) == ["ai", "world"]
    assert topics_of(env.conn, env.them) == []
    page = env.client.get("/account/mix?done=topics").text
    assert "Saved. Your next episode takes them into account." in page
    checked = re.findall(r'<input[^>]*value="(\w+)"[^>]*checked', page)
    assert sorted(checked) == ["ai", "world"]


def test_no_topic_is_400_and_saves_nothing(env: Env) -> None:
    env.client.post("/account/topics", data={"topics": ["world"]})
    r = env.client.post("/account/topics", data={"topics": ["not_a_topic"]})
    assert r.status_code == 400
    assert 'role="alert"' in r.text and "Pick at least one topic." in r.text
    assert topics_of(env.conn, env.me) == ["world"]


def test_beta_and_disabled_topics_are_absent(env: Env) -> None:
    page = env.client.get("/account/mix").text.split("<select")[0]
    assert "Health" not in page and "Old topic" not in page
    assert "World news" in page


# ── Rules ──────────────────────────────────────────────────────────────────


def submissions(env: Env, listener: int):
    return preferences.submissions(env.conn, listener_id=listener)


def test_add_rules_stores_one_submission_for_this_listener(env: Env) -> None:
    r = env.client.post("/account/rules", data={"text": "less celebrity news"},
                        follow_redirects=False)  # fmt: skip
    assert r.status_code == 303 and r.headers["location"] == "/account/mix?done=words"
    [s] = submissions(env, env.me)
    assert s.text_raw == "less celebrity news" and len(s.rules) == 1
    assert submissions(env, env.them) == []
    assert len(env.llm.requests) == 1
    page = env.client.get("/account/mix?done=words").text
    assert "Added." in page and "less celebrity news" in page
    assert 'aria-checked="true"' in page


def test_rules_are_listed_for_this_listener_only(env: Env) -> None:
    preferences.store(env.conn, "only for bea", [], episode_id=None, listener_id=env.them)
    preferences.store(env.conn, "only for ada", [], episode_id=None, listener_id=env.me)
    page = env.client.get("/account/mix").text
    assert "only for ada" in page and "only for bea" not in page


def test_empty_text_makes_no_model_call(env: Env) -> None:
    r = env.client.post("/account/rules", data={"text": "   "})
    assert r.status_code == 400 and 'role="alert"' in r.text
    assert env.llm.requests == [] and submissions(env, env.me) == []


def test_the_sixth_add_in_an_hour_is_429_with_no_model_call(env: Env) -> None:
    for n in range(5):
        r = env.client.post("/account/rules", data={"text": f"less topic{n}"},
                            follow_redirects=False)  # fmt: skip
        assert r.status_code == 303
    calls = len(env.llm.requests)
    r = env.client.post("/account/rules", data={"text": "less more"})
    assert r.status_code == 429
    assert "Too many tries. Wait an hour and try again." in r.text
    assert len(env.llm.requests) == calls and len(submissions(env, env.me)) == 5


def test_toggle_flips_active_and_another_listeners_preference_is_404(env: Env) -> None:
    pid = preferences.store(
        env.conn, "no gossip", [preferences.Rule(scope=("topic", "gossip"), action="exclude")],
        episode_id=None, listener_id=env.me,
    )  # fmt: skip
    r = env.client.post("/account/rules/toggle",
                        data={"preference_id": pid, "index": 0, "active": "0"},
                        follow_redirects=False)  # fmt: skip
    assert r.status_code == 303 and r.headers["location"] == "/account/mix#words"
    assert submissions(env, env.me)[0].rules[0][1].active is False
    assert 'aria-checked="false"' in env.client.get("/account/mix").text
    env.client.post("/account/rules/toggle", data={"preference_id": pid, "index": 0, "active": "1"})
    assert submissions(env, env.me)[0].rules[0][1].active is True

    env.login("them")
    r = env.client.post("/account/rules/toggle",
                        data={"preference_id": pid, "index": 0, "active": "0"})  # fmt: skip
    assert r.status_code == 404
    assert submissions(env, env.me)[0].rules[0][1].active is True


def test_hostile_rule_text_is_escaped(env: Env) -> None:
    hostile = "<script>alert(1)</script>"
    preferences.store(env.conn, hostile, [], episode_id=None, listener_id=env.me)
    page = env.client.get("/account/mix").text
    assert hostile not in page and "&lt;script&gt;" in page


# ── Feed link ──────────────────────────────────────────────────────────────


def test_a_new_feed_link_is_shown_once_works_and_the_old_one_keeps_working(env: Env) -> None:
    old = feed_tokens.rotate(env.conn, None, T0, listener_id=env.me).token
    assert "feed.xml" not in env.client.get("/account/feed").text
    r = env.client.post("/account/feed-link")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    token = re.search(r"/feed\.xml\?t=([\w-]+)", r.text).group(1)  # type: ignore[union-attr]
    assert token != old
    assert env.client.get("/feed.xml", params={"t": token}).status_code == 200
    assert env.client.get("/feed.xml", params={"t": old}).status_code == 200
    assert token not in env.client.get("/account/feed").text


def test_feed_off_has_no_form_and_the_post_changes_nothing(conn, tmp_path, mail, clock) -> None:
    off = build(conn, tmp_path, mail, clock, feed_token=None)
    before = count(conn, "feed_tokens")
    page = off.client.get("/account/feed")
    assert page.status_code == 200
    assert "/account/feed-link" not in page.text and "feed.xml" not in page.text
    assert "Podcast links are switched off right now." in page.text
    r = off.client.post("/account/feed-link")
    assert "feed.xml" not in r.text
    assert count(conn, "feed_tokens") == before


# ── /feedback and /listen by session ───────────────────────────────────────


@pytest.mark.anyio
async def test_the_session_opens_feedback_and_listen_for_its_own_listener(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid = await scripted_episode(conn, new_source, stories=2)
    published(conn, env.audio, episode_id=eid)
    owned_by(conn, eid, env.me)
    timed(conn, eid, SPANS)
    for path in (f"/feedback?e={eid}", f"/listen/{eid}"):
        r = env.client.get(path)
        assert r.status_code == 200, path
        assert "t=" not in re.sub(r"[a-z_]t=", "", r.text.replace("&amp;", "&")), path
        assert 'name="t"' not in r.text
    seg = conn.execute(
        text("SELECT id FROM segments WHERE episode_id = :e AND kind = 'story' ORDER BY position"),
        {"e": eid},
    ).scalars().all()  # fmt: skip
    r = env.client.post(
        "/feedback/rate",
        params={"e": eid},
        data={"segment_id": seg[0], "rating": -1},
        follow_redirects=False,
    )
    assert r.status_code < 400
    assert "t=" not in r.headers.get("location", "")
    assert conn.execute(text("SELECT rating FROM segment_ratings WHERE segment_id = :s"),
                        {"s": seg[0]}).scalar_one() == -1  # fmt: skip
    r = env.client.post("/feedback", params={"e": eid}, data={"text": "less sport"},
                        follow_redirects=False)  # fmt: skip
    assert r.status_code == 303 and "t=" not in r.headers["location"]
    assert len(submissions(env, env.me)) == 1 and submissions(env, env.them) == []

    env.login("them")
    assert env.client.get(f"/feedback?e={eid}").status_code == 404
    assert env.client.get(f"/listen/{eid}").status_code == 404
    assert env.client.post(f"/listen/{eid}/rate",
                           data={"segment_id": seg[1], "rating": 1}).status_code == 404  # fmt: skip
    assert env.client.post("/feedback", params={"e": eid}, data={"text": "x"}).status_code == 404
    assert len(submissions(env, env.them)) == 0


def test_an_invalid_t_is_404_even_with_a_valid_session(env: Env) -> None:
    eid = episode_for(env, env.me)
    for path in (f"/feedback?e={eid}&t=wrong", f"/listen/{eid}?t=wrong", "/feedback?t=wrong"):
        assert env.client.get(path).status_code == 404, path
    assert env.client.post(f"/listen/{eid}/rate?t=wrong",
                           data={"segment_id": 1, "rating": 1}).status_code == 404  # fmt: skip
    assert env.client.post("/feedback?t=wrong", data={"text": "x"}).status_code == 404


def test_no_session_and_no_t_is_404(env: Env) -> None:
    eid = episode_for(env, env.me)
    env.client.cookies.clear()
    assert env.client.get(f"/feedback?e={eid}").status_code == 404
    assert env.client.get(f"/listen/{eid}").status_code == 404


def test_an_old_token_link_still_works_and_its_forms_carry_t(env: Env) -> None:
    eid = episode_for(env, listeners.PRIMARY)  # TOKEN is the primary listener's
    env.client.cookies.clear()
    r = env.client.get(f"/feedback?e={eid}&t={TOKEN}")
    assert r.status_code == 200
    assert f"t={TOKEN}" in r.text.replace("&amp;", "&")


def test_a_token_decides_even_when_the_session_is_another_listeners(env: Env) -> None:
    theirs = episode_for(env, env.them)
    env.login("them")
    # TOKEN is the primary listener's; the session user's episode is not theirs.
    assert env.client.get(f"/listen/{theirs}?t={TOKEN}").status_code == 404


# ── Same origin ────────────────────────────────────────────────────────────


def test_a_foreign_origin_is_403_and_changes_nothing(env: Env) -> None:
    foreign = {"Origin": "https://evil.example.test"}
    before = count(env.conn, "preferences")
    assert env.client.post("/account/rules", data={"text": "less sport"},
                           headers=foreign).status_code == 403  # fmt: skip
    assert env.client.post("/account/topics", data={"topics": ["world"]},
                           headers=foreign).status_code == 403  # fmt: skip
    tokens = count(env.conn, "feed_tokens")
    assert env.client.post("/account/feed-link", headers=foreign).status_code == 403
    assert count(env.conn, "preferences") == before and topics_of(env.conn, env.me) == []
    assert count(env.conn, "feed_tokens") == tokens
    assert env.llm.requests == []
    eid = episode_for(env, env.me)
    assert env.client.post("/feedback", params={"e": eid}, data={"text": "x"},
                           headers=foreign).status_code == 403  # fmt: skip


def test_the_site_origin_and_no_origin_both_work(env: Env) -> None:
    ok = env.client.post("/account/topics", data={"topics": ["world"]}, headers={"Origin": GOOD},
                         follow_redirects=False)  # fmt: skip
    assert ok.status_code == 303
    assert env.client.post("/account/topics", data={"topics": ["ai"]},
                           follow_redirects=False).status_code == 303  # fmt: skip


# ── Logging (EI-8) ─────────────────────────────────────────────────────────


def test_no_email_token_or_feed_url_is_logged(env: Env, caplog: pytest.LogCaptureFixture) -> None:
    eid = episode_for(env, env.me)
    with caplog.at_level(logging.DEBUG):
        env.client.get("/account")
        env.client.post("/account/topics", data={"topics": ["world"]})
        env.client.post("/account/rules", data={"text": "less secret phrase"})
        token = re.search(r"t=([\w-]+)", env.client.post("/account/feed-link").text).group(1)  # type: ignore[union-attr]
        env.client.get(f"/feedback?e={eid}")
    log = "\n".join(r.getMessage() for r in caplog.records)
    for secret in (EMAIL, OTHER, token, "feed.xml", "secret phrase"):
        assert secret not in log


# ── The service functions ──────────────────────────────────────────────────


def test_service_functions(conn: Connection, env: Env) -> None:
    assert account.latest_episode(conn, env.me) is None
    episode_for(env, env.me, "2026-11-05")
    newest = episode_for(env, env.me, "2026-11-06")
    assert account.latest_episode(conn, env.me).id == newest  # type: ignore[union-attr]
    assert account.latest_episode(conn, env.them) is None

    llm = OfflineLLMClient(preferences.RESPONDERS)
    assert account.add_rules(conn, env.me, "  ", llm=llm, now=T0).status == "empty"
    assert account.add_rules(conn, env.me, "x" * 2001, llm=llm, now=T0).status == "too-long"
    assert llm.requests == []
    assert account.add_rules(conn, env.me, "less sport", llm=llm, now=T0).status == "saved"
    assert account.add_rules(conn, env.me, "less sport", llm=None, now=T0).status == "unparsed"
    groups = account.rules(conn, env.me)
    assert len(groups) == 2 and account.rules(conn, env.them) == []

    pid = groups[-1].id
    account.set_rule(conn, env.me, pid, 0, False)
    with pytest.raises(account.NotFound):
        account.set_rule(conn, env.them, pid, 0, False)
    with pytest.raises(account.NotFound):
        account.set_rule(conn, env.me, pid, 99, False)

    token = account.new_feed_link(conn, env.me, now=T0)
    assert feed_tokens.resolve(conn, token, TOKEN, T0) == env.me


def test_run_calls_the_model_once_even_when_it_raises_a_runtime_error() -> None:
    calls: list[int] = []

    async def boom() -> None:
        calls.append(1)
        raise RuntimeError("provider failed")

    with pytest.raises(RuntimeError, match="provider failed"):
        account._run(boom)
    assert calls == [1]

    async def fine() -> int:
        return 7

    assert account._run(fine) == 7
