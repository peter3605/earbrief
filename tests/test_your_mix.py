"""EAR-B46: Your mix (docs/specs/your-mix.md)."""

from __future__ import annotations

import datetime as dt
import html
import logging
import re
from contextlib import nullcontext

import pytest
from sqlalchemy import Connection, text

from earbrief import onboarding, opml, preferences
from earbrief import profile as profiles
from earbrief.llm import FakeLLMClient
from test_account_pages import GOOD, Env, build
from test_accounts import T0
from test_accounts import clock as clock
from test_accounts import mail as mail

MODEL = "test-embed"
SHOW = "Zanzibar Quarterly Hour"


def export(*names: str) -> bytes:
    body = "".join(f'<outline type="rss" text="{html.escape(n)}"/>' for n in names)
    return f'<opml version="2.0"><body>{body}</body></opml>'.encode()


class Embedder(FakeLLMClient):
    """Embeddings only; ``fail`` is what the provider raises."""

    def __init__(self, fail: Exception | None = None) -> None:
        super().__init__()
        self.fail = fail

    async def embed(self, texts, *, model):
        result = await super().embed(texts, model=model)
        if self.fail:
            raise self.fail
        return result


@pytest.fixture
def env(conn, tmp_path, mail, clock) -> Env:
    return build(conn, tmp_path, mail, clock)


def snapshot(conn: Connection, listener: int) -> list[object]:
    """What an import must never touch."""
    queries = [
        "SELECT id, text_raw, parsed_rules::text FROM preferences WHERE listener_id = :l"
        " ORDER BY id",
        "SELECT * FROM bandit_arms WHERE listener_id = :l ORDER BY 1, 2",
        "SELECT learned_embedding::text, seeded_at FROM profile WHERE listener_id = :l",
        "SELECT topic_key FROM listener_topics WHERE listener_id = :l ORDER BY 1",
    ]
    return [conn.execute(text(q), {"l": listener}).all() for q in queries]


def stored(conn: Connection, listener: int) -> list[object]:
    row = text("SELECT interests, embedding::text, seeded_at FROM profile WHERE listener_id = :l")
    return conn.execute(row, {"l": listener}).all()


def set_interests(conn: Connection, listener: int, interests: list[str]) -> None:
    conn.execute(
        text("UPDATE profile SET interests = :i WHERE listener_id = :l"),
        {"i": interests, "l": listener},
    )


def give_history(env: Env, listener: int) -> None:
    set_interests(env.conn, listener, ["rockets"])
    set_seeded_at(env.conn, listener, LONG_AGO)
    preferences.store(
        env.conn,
        "less celebrity news",
        [preferences.Rule(scope=("topic", "celebrity_gossip"), action="exclude")],
        episode_id=None,
        listener_id=listener,
    )
    env.conn.execute(
        text("INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, 'world')"),
        {"l": listener},
    )
    env.conn.execute(
        text("UPDATE profile SET learned_embedding = CAST(:v AS vector) WHERE listener_id = :l"),
        {"v": "[1" + ",0" * 1535 + "]", "l": listener},
    )


def run(env: Env, data: bytes, llm) -> int:
    return onboarding.import_shows(
        lambda: nullcontext(env.conn), env.me, data, llm=llm, embed_model=MODEL
    )


# ── import_shows ───────────────────────────────────────────────────────────


def test_import_adds_shows_and_leaves_everything_else(env: Env, caplog) -> None:
    give_history(env, env.me)
    before, theirs = snapshot(env.conn, env.me), stored(env.conn, env.them)
    llm = Embedder()
    with caplog.at_level(logging.DEBUG):
        assert run(env, export(SHOW, "Rockets Weekly"), llm) == 2
    interests = stored(env.conn, env.me)[0][0]
    assert interests[0] == "rockets" and len(interests) == 3
    assert llm.embed_requests == [interests] and llm.requests == []
    assert snapshot(env.conn, env.me) == before
    assert stored(env.conn, env.them) == theirs
    assert "Zanzibar" not in caplog.text


LONG_AGO = dt.datetime(2026, 1, 2, tzinfo=dt.UTC)


def set_seeded_at(conn: Connection, listener: int, when: dt.datetime | None) -> None:
    conn.execute(
        text("UPDATE profile SET seeded_at = :at WHERE listener_id = :l"),
        {"at": when, "l": listener},
    )


def seeded_at(conn: Connection, listener: int) -> dt.datetime | None:
    query = text("SELECT seeded_at FROM profile WHERE listener_id = :l")
    return conn.execute(query, {"l": listener}).scalar_one()


def test_an_import_keeps_the_setup_date(env: Env) -> None:
    give_history(env, env.me)
    set_seeded_at(env.conn, env.me, LONG_AGO)
    assert run(env, export(SHOW), Embedder()) == 1
    assert seeded_at(env.conn, env.me) == LONG_AGO


def test_an_import_sets_a_missing_setup_date(env: Env) -> None:
    give_history(env, env.me)
    set_seeded_at(env.conn, env.me, None)
    assert run(env, export(SHOW), Embedder()) == 1
    assert seeded_at(env.conn, env.me) is not None


def test_setting_up_again_still_moves_the_setup_date(env: Env) -> None:
    give_history(env, env.me)
    set_seeded_at(env.conn, env.me, LONG_AGO)
    seed = profiles.Seed(vector=[1.0] + [0.0] * 1535, interests=["rockets"], similarity={})
    parsed = preferences.Parsed(rules=[], interest_topics=[])
    profiles.apply_setup(env.conn, "rockets", parsed, seed, listener_id=env.me)
    assert seeded_at(env.conn, env.me) > LONG_AGO


def test_a_repeated_import_makes_no_model_call(env: Env) -> None:
    llm = Embedder()
    assert run(env, export(SHOW), llm) == 1
    after = stored(env.conn, env.me)
    assert run(env, export(SHOW.upper()), llm) == 0
    assert len(llm.embed_requests) == 1
    assert stored(env.conn, env.me) == after


@pytest.mark.parametrize(
    ("data", "llm", "code"),
    [
        (b"not a podcast list " + SHOW.encode(), Embedder(), "opml"),
        (export(SHOW) + b" " * opml.MAX_OPML_BYTES, Embedder(), "opml"),
        (export(), Embedder(), "no-shows"),
        (export(SHOW), None, "unavailable"),
        (export(SHOW), Embedder(RuntimeError(f"refused: {SHOW}")), "unavailable"),
    ],
    ids=["bad", "too-large", "no-shows", "no-client", "model-error"],
)
def test_a_failed_import_stores_nothing(env: Env, caplog, data, llm, code) -> None:
    give_history(env, env.me)
    before = snapshot(env.conn, env.me), stored(env.conn, env.me)
    with caplog.at_level(logging.DEBUG), pytest.raises(onboarding.OnboardingError) as error:
        run(env, data, llm)
    assert error.value.args[0] == code
    assert (snapshot(env.conn, env.me), stored(env.conn, env.me)) == before
    assert "Zanzibar" not in caplog.text


def test_the_cap_keeps_the_oldest(env: Env) -> None:
    old = [f"interest {n}" for n in range(onboarding.MAX_INTERESTS - 1)]
    set_interests(env.conn, env.me, old)
    assert run(env, export("First new", "Second new"), Embedder()) == 1
    interests = stored(env.conn, env.me)[0][0]
    assert interests[:-1] == old and "First new" in interests[-1]
    llm = Embedder()
    assert run(env, export("Third new"), llm) == 0
    assert llm.embed_requests == []


# ── POST /account/mix/shows ────────────────────────────────────────────────


def upload(env: Env, data: bytes, name: str = "shows.opml", **kw):
    files = {"subscriptions": (name, data, "text/xml")}
    return env.client.post("/account/mix/shows", files=files, follow_redirects=False, **kw)


def alert(page: str) -> str:
    found = re.findall(r'role="alert"[^>]*>(.*?)</', page, re.S)
    assert len(found) == 1
    return html.unescape(found[0]).strip()


def test_upload_saves_and_says_so(env: Env) -> None:
    r = upload(env, export(SHOW))
    assert r.status_code == 303 and r.headers["location"] == "/account/mix?done=shows"
    page = env.client.get(r.headers["location"]).text
    assert "Imported. Your next episode takes them into account." in page
    assert SHOW in stored(env.conn, env.me)[0][0][0]
    assert upload(env, export(SHOW)).headers["location"] == "/account/mix?done=shows-known"
    known = env.client.get("/account/mix?done=shows-known").text
    assert "There was nothing new to add from that list." in known
    assert "Imported" not in env.client.get("/account/mix?done=nonsense").text


def test_upload_refusals(env: Env) -> None:
    before = stored(env.conn, env.me)
    empty = upload(env, b"", name="")
    nothing = env.client.post("/account/mix/shows")
    for r in (empty, nothing):
        assert r.status_code == 400 and alert(r.text) == "Choose a file first."
    bad = upload(env, b"nope")
    assert bad.status_code == 400 and "isn\u2019t a podcast list" in alert(bad.text)
    none = upload(env, export())
    assert none.status_code == 400 and "no podcasts" in alert(none.text)
    assert stored(env.conn, env.me) == before


def test_upload_without_a_model_is_503(conn, tmp_path, mail, clock) -> None:
    env = build(conn, tmp_path, mail, clock)
    broken = Embedder(RuntimeError("down"))
    env.llm.embed = broken.embed
    r = upload(env, export(SHOW))
    assert r.status_code == 503 and "Nothing was saved. Try again later." in alert(r.text)
    assert stored(env.conn, env.me)[0][0] == []


def test_upload_is_limited(env: Env) -> None:
    from earbrief.web.app import RULES_LIMIT

    for _ in range(RULES_LIMIT):
        assert upload(env, b"nope").status_code == 400
    before = stored(env.conn, env.me)
    r = upload(env, export(SHOW))
    assert r.status_code == 429 and alert(r.text).startswith("Too many tries.")
    assert stored(env.conn, env.me) == before


@pytest.mark.parametrize("who", ["no-session", "wrong-origin"])
def test_upload_is_refused_before_any_work(env: Env, who: str) -> None:
    calls: list[object] = []

    async def embed(texts, *, model):
        calls.append(texts)
        raise AssertionError("no model call expected")

    env.llm.embed = embed
    before = stored(env.conn, env.me)
    if who == "no-session":
        env.client.cookies.clear()
        assert upload(env, export(SHOW)).status_code == 404
    else:
        r = upload(env, export(SHOW), headers={"Origin": "https://evil.example.test"})
        assert r.status_code == 403
    assert calls == [] and stored(env.conn, env.me) == before


def test_upload_touches_only_the_session_listener(env: Env) -> None:
    theirs = stored(env.conn, env.them), snapshot(env.conn, env.them)
    r = env.client.post(
        "/account/mix/shows",
        data={"listener_id": env.them},
        files={"subscriptions": ("s.opml", export(SHOW), "text/xml")},
        params={"listener_id": env.them},
        headers={"Origin": GOOD},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert (stored(env.conn, env.them), snapshot(env.conn, env.them)) == theirs


# ── Rule.plain ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("scope", "action", "amounts", "plain"),
    [
        (("topic", "celebrity_gossip"), "exclude", {}, "No celebrity gossip"),
        (("entity", "Acme Corp"), "exclude", {}, "No Acme Corp"),
        (("claim_type", "reported_fact"), "exclude", {}, "No reported fact stories"),
        (("topic", "ai"), "multiply_score", {"factor": 2.0}, "More ai"),
        (("claim_type", "opinion"), "multiply_score", {"factor": 0.5}, "Less opinion stories"),
        (
            ("entity", "Acme Corp"),
            "multiply_score",
            {"factor": 1.0},
            "The same amount of Acme Corp",
        ),
        (("global", None), "multiply_score", {"factor": 0.5}, "Less everything"),
        (("global", None), "add_score", {"value": 0.1}, "More everything"),
        (("topic", "ai"), "add_score", {"value": -0.1}, "Less ai"),
        (("global", None), "style", {"note": "keep it short"}, "Keep it short"),
    ],
)
def test_rule_plain(scope, action, amounts, plain) -> None:
    assert preferences.Rule(scope=scope, action=action, **amounts).plain() == plain


# ── The page ───────────────────────────────────────────────────────────────


def visible(page: str) -> str:
    # The zone list is left out: it holds names like America/Scoresbysund.
    page = re.sub(r"(?s)<(script|style|svg|select)\b.*?</\1>", " ", page)
    return html.unescape(re.sub(r"<[^>]*>", " ", page))


def add(env: Env, said: str, rules=(), *, days: float = 0, **kw) -> int:
    pid = preferences.store(env.conn, said, list(rules), episode_id=None, listener_id=env.me, **kw)
    env.conn.execute(
        text("UPDATE preferences SET created_at = :at WHERE id = :i"),
        {"at": T0 - dt.timedelta(days=days), "i": pid},
    )
    return pid


def test_the_page_speaks_plainly(env: Env) -> None:
    gossip = preferences.Rule(scope=("topic", "celebrity_gossip"), action="multiply_score",
                              factor=0.25, active=False)  # fmt: skip
    add(env, "what I want: batteries", [gossip], setup=True, days=40)
    add(env, "surprise me", days=1)
    add(env, "less noise", days=400)
    page = env.client.get("/account/mix").text
    seen = visible(page)
    assert "From sign-up" in seen and "what I want: batteries" not in seen
    assert "We couldn\u2019t turn this into a change. Try saying it another way." in seen
    assert "Less celebrity gossip" in seen
    assert "Yesterday" in seen
    for when in (40, 400):
        day = T0 - dt.timedelta(days=when)
        year = "" if day.year == T0.year else f", {day.year}"
        assert f"{day:%B} {day.day}{year}" in seen
    banned = r"\d{4}-\d\d-\d\d|score|\brules?\b|\bfeed\b|\bRSS\b|0\.25"
    assert not re.search(banned, seen, re.I), seen
    assert seen.count("OPML") == 1
    # The select alone names the zone (and ``visible`` leaves the select out).
    assert "America/New_York" not in seen
    assert seen.index("surprise me") < seen.index("From sign-up") < seen.index("less noise")
    assert 'aria-checked="false"' in page and "setting--off" in page


def test_days_use_the_listeners_zone(env: Env) -> None:
    add(env, "surprise me")
    env.conn.execute(
        text("UPDATE preferences SET created_at = :at WHERE listener_id = :l"),
        {"at": T0.replace(hour=0, minute=30), "l": env.me},
    )
    env.conn.execute(
        text("UPDATE listeners SET time_zone = 'Pacific/Honolulu' WHERE id = :l"), {"l": env.me}
    )
    now_there = T0.astimezone(dt.timezone(dt.timedelta(hours=-10))).date()
    said_there = (
        T0.replace(hour=0, minute=30).astimezone(dt.timezone(dt.timedelta(hours=-10))).date()
    )
    expected = {0: "Today", 1: "Yesterday"}[(now_there - said_there).days]
    assert expected in visible(env.client.get("/account/mix").text)


def test_an_empty_page_says_nothing_yet(env: Env) -> None:
    assert "Nothing yet." in env.client.get("/account/mix").text


def test_typed_words_notes_and_entities_are_inert(env: Env, caplog) -> None:
    hostile = '"><script>alert(1)</script>'
    add(
        env,
        hostile,
        [
            preferences.Rule(scope=("entity", hostile), action="exclude"),
            preferences.Rule(scope=("global", None), action="style", note=hostile),
        ],
    )
    with caplog.at_level(logging.DEBUG):
        page = env.client.get("/account/mix").text
        refused = env.client.post("/account/rules", data={"text": hostile * 200}).text
    for body in (page, refused):
        assert "<script>alert" not in body
    labels = re.findall(r'aria-label="([^"]*)"', page)
    assert sum("alert(1)" in html.unescape(label) for label in labels) == 2
    assert "alert(1)" not in caplog.text


def test_old_addresses_redirect_without_the_query(env: Env) -> None:
    for path in ("/account/topics?saved=1", "/account/rules?added=1"):
        r = env.client.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/account/mix"


def test_another_listeners_preference_is_404(env: Env) -> None:
    rule = preferences.Rule(scope=("topic", "ai"), action="exclude")
    pid = preferences.store(env.conn, "x", [rule], episode_id=None, listener_id=env.them)
    before = snapshot(env.conn, env.them)
    r = env.client.post(
        "/account/rules/toggle", data={"preference_id": pid, "index": 0, "active": "0"}
    )
    assert r.status_code == 404
    assert snapshot(env.conn, env.them) == before


def test_forms_need_no_script(env: Env) -> None:
    add(env, "no ai", [preferences.Rule(scope=("topic", "ai"), action="exclude")])
    page = env.client.get("/account/mix").text
    assert "<script" not in page
    forms = re.findall(r"(?s)<form\b([^>]*)>(.*?)</form>", page)
    actions = {re.search(r'action="([^"]*)"', a).group(1) for a, _ in forms}
    assert actions >= {"/account/topics", "/account/rules", "/account/rules/toggle",
                       "/account/mix/shows", "/account/time-zone"}  # fmt: skip
    for attrs, body in forms:
        assert 'method="post"' in attrs and 'type="submit"' in body


FORMS = [
    ("/account/topics", {"topics": ["world"]}),
    ("/account/rules", {"text": "less sport"}),
    ("/account/time-zone", {"time_zone": "Europe/Paris"}),
]


def everything(conn: Connection, listener: int) -> list[object]:
    zone = text("SELECT time_zone FROM listeners WHERE id = :l")
    return [snapshot(conn, listener), conn.execute(zone, {"l": listener}).all()]


@pytest.mark.parametrize(("path", "data"), FORMS)
def test_a_form_writes_only_to_the_session_listener(env: Env, path: str, data) -> None:
    theirs = everything(env.conn, env.them)
    r = env.client.post(
        path,
        data={**data, "listener_id": env.them},
        params={"listener_id": env.them},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert everything(env.conn, env.them) == theirs


def test_the_time_zone_needs_a_session(env: Env) -> None:
    before = everything(env.conn, env.me)
    env.client.cookies.clear()
    r = env.client.post("/account/time-zone", data={"time_zone": "Europe/Paris"})
    assert r.status_code == 404
    assert everything(env.conn, env.me) == before
