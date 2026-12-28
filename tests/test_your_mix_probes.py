"""EAR-B46, the tester's probes of Your mix (docs/specs/your-mix.md).

Covers: exports whose XML names an encoding we cannot read; an upload over the size cap through the
route; plain wording in every message and error state; the switch submitted exactly as rendered;
what an error keeps; the import limit apart from the words limit; calendar days in the listener's
zone; logs through the routes (EI-8); and the setup date, which an import keeps and a real setup
(``/setup``, sign-up) moves.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from earbrief import onboarding, opml, preferences, profile, script
from earbrief.listeners import PRIMARY
from earbrief.web.app import MIX_MESSAGES, RULES_LIMIT
from test_account_pages import Env
from test_accounts import T0
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_cold_start import REPLY, SetupLLM, client_for
from test_cold_start import make_config as make_setup_config
from test_onboarding import topics_of
from test_opml import upload as setup_upload
from test_your_mix import (
    LONG_AGO,
    SHOW,
    Embedder,
    add,
    alert,
    export,
    give_history,
    seeded_at,
    set_seeded_at,
    snapshot,
    stored,
    upload,
    visible,
)
from test_your_mix import env as env

BANNED = re.compile(r"\d{4}-\d\d-\d\d|score|\brules?\b|\bfeeds?\b|\bRSS\b", re.I)


@pytest.mark.parametrize("encoding", ["no-such-encoding", "shift_jis", "gbk"])
def test_an_export_in_an_unreadable_encoding_is_a_bad_file(env: Env, encoding: str) -> None:
    give_history(env, env.me)
    before = snapshot(env.conn, env.me), stored(env.conn, env.me)
    r = upload(env, f'<?xml version="1.0" encoding="{encoding}"?>'.encode() + export(SHOW))
    assert r.status_code == 400
    assert "isn\u2019t a podcast list we can read" in alert(r.text)
    assert (snapshot(env.conn, env.me), stored(env.conn, env.me)) == before


def test_an_upload_over_the_cap_is_refused_with_no_model_call(env: Env) -> None:
    embedder = Embedder()
    env.llm.embed = embedder.embed
    before = stored(env.conn, env.me)
    r = upload(env, export(SHOW) + b" " * opml.MAX_OPML_BYTES)
    assert r.status_code == 400 and "Nothing was saved." in alert(r.text)
    assert embedder.embed_requests == [] and stored(env.conn, env.me) == before


def test_every_message_and_error_speaks_plainly(env: Env) -> None:
    for done, message in MIX_MESSAGES.items():
        page = env.client.get(f"/account/mix?done={done}").text
        assert message in visible(page) and page.count('role="status"') == 1
        assert not BANNED.search(visible(page)), done
    post = env.client.post
    refused = [
        post("/account/topics"),
        post("/account/time-zone", data={"time_zone": "Mars/Base"}),
        post("/account/rules", data={"text": "  "}),
        post("/account/rules", data={"text": "x" * (preferences.MAX_TEXT + 1)}),
        post("/account/mix/shows"),
        upload(env, b"nope"),
        upload(env, export()),
    ]
    env.llm.embed = Embedder(RuntimeError("down")).embed
    refused.append(upload(env, export(SHOW)))
    assert [r.status_code for r in refused] == [400] * 7 + [503]
    for r in refused:
        assert alert(r.text) and not BANNED.search(visible(r.text)), alert(r.text)


def test_the_switch_works_as_rendered(env: Env) -> None:
    rules = [
        preferences.Rule(scope=("topic", "ai"), action="exclude"),
        preferences.Rule(scope=("topic", "sport"), action="exclude"),
    ]
    add(env, "no ai or sport", rules)

    def switches() -> list[tuple[str, str, dict]]:
        page = env.client.get("/account/mix").text
        form = r'(?s)<form method="post" action="/account/rules/toggle">(.*?)</form>'
        found = re.findall(form, page)
        return [
            (
                re.search(r'aria-label="([^"]*)"', f)[1],
                re.search(r'aria-checked="([^"]*)"', f)[1],
                dict(re.findall(r'name="(\w+)" value="([^"]*)"', f)),
            )
            for f in found
        ]

    assert [s[:2] for s in switches()] == [("No ai", "true"), ("No sport", "true")]
    for want in ("false", "true"):
        r = env.client.post("/account/rules/toggle", data=switches()[1][2], follow_redirects=False)
        assert r.status_code == 303
        assert [s[:2] for s in switches()] == [("No ai", "true"), ("No sport", want)]


def test_an_error_keeps_typed_words_and_shows_saved_topics(env: Env) -> None:
    env.client.post("/account/topics", data={"topics": ["world"]})
    long = "less sport " * preferences.MAX_TEXT
    page = env.client.post("/account/rules", data={"text": long}).text
    assert "less sport less sport" in re.search(r'<input type="text"[^>]*>', page)[0]
    assert re.findall(r'value="(\w+)" checked', page) == ["world"]
    page = env.client.post("/account/topics").text
    assert re.findall(r'value="(\w+)" checked', page) == []
    assert topics_of(env.conn, env.me) == ["world"]


def test_the_import_limit_is_apart_from_the_words_limit(env: Env) -> None:
    for _ in range(RULES_LIMIT + 1):
        last = upload(env, b"nope")
    assert last.status_code == 429
    r = env.client.post("/account/rules", data={"text": "less sport"}, follow_redirects=False)
    assert r.status_code == 303


@pytest.mark.parametrize(
    ("zone", "day"), [("America/New_York", "October 2"), ("Asia/Tokyo", "October 3")]
)
def test_the_date_is_the_listeners_calendar_day(env: Env, zone: str, day: str) -> None:
    pid = add(env, "surprise me")
    env.conn.execute(
        text("UPDATE preferences SET created_at = :at WHERE id = :i"),
        {"at": dt.datetime(2026, 10, 3, 3, 0, tzinfo=dt.UTC), "i": pid},
    )
    env.conn.execute(
        text("UPDATE listeners SET time_zone = :z WHERE id = :l"), {"z": zone, "l": env.me}
    )
    assert re.search(rf"\b{day}\b(?!,)", visible(env.client.get("/account/mix").text))


def test_the_routes_log_no_typed_words_or_titles(env: Env, caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        env.client.post("/account/rules", data={"text": "less quetzalcoatl news"})
        env.client.post("/account/rules", data={"text": "quetzalcoatl " * preferences.MAX_TEXT})
        upload(env, export(SHOW))
        upload(env, export(SHOW))
        upload(env, b"<opml>" + SHOW.encode())
        env.llm.embed = Embedder(RuntimeError(f"refused: {SHOW} two")).embed
        upload(env, export(SHOW + " two"))
    assert "import: added 1 of 1 shows" in caplog.text
    assert "quetzalcoatl" not in caplog.text and "Zanzibar" not in caplog.text


def test_an_import_does_not_restart_exploration(env: Env) -> None:
    give_history(env, env.me)
    day = T0.date()

    def slots() -> int:
        loaded = profile.load(env.conn, listener_id=env.me)
        return script._exploration(env.conn, day, loaded, [], listener_id=env.me)[1]

    settled = slots()
    for name in (SHOW, SHOW + " two"):
        assert upload(env, export(name)).headers["location"].endswith("done=shows")
        assert seeded_at(env.conn, env.me) == LONG_AGO
        assert slots() == settled
    # The check can fail: a listener who has just set up explores more.
    set_seeded_at(env.conn, env.me, T0)
    assert slots() > settled


def test_answering_setup_again_moves_the_date(conn: Connection, tmp_path: Path) -> None:
    for _ in range(2):  # SetupLLM answers one parse, so each answer gets its own.
        with client_for(conn, make_setup_config(tmp_path), SetupLLM(REPLY)) as client:
            set_seeded_at(conn, PRIMARY, LONG_AGO)
            assert "m=seeded" in setup_upload(client, None)
    moved = seeded_at(conn, PRIMARY)
    assert moved is not None and moved > LONG_AGO


def test_finishing_sign_up_sets_the_date(env: Env) -> None:
    set_seeded_at(env.conn, env.me, LONG_AGO)
    env.conn.execute(
        text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": env.me}
    )  # a started listener is not seeded again
    parsed = preferences.Parsed(rules=[], interests=["rockets"], interest_topics=[])
    seed = profile.Seed(["rockets"], [1.0] + [0.0] * 1535, {})
    onboarding.complete(env.conn, env.me, "rockets", (parsed, seed), now=T0)
    moved = seeded_at(env.conn, env.me)
    assert moved is not None and moved > LONG_AGO
