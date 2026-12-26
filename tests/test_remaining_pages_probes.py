"""EAR-B47, tester's probes: what a listener reads when a page's words come from the code or the
database rather than its template, and what /feedback gives away to a second listener.
"""

from __future__ import annotations

import json
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import preferences, why
from earbrief.jobs import MESSAGES as FIRST_EPISODE_MESSAGES
from earbrief.listeners import PRIMARY
from earbrief.web.app import FEEDBACK_MESSAGES, IMPORT_ERRORS, SESSION_COOKIE
from test_accounts import TOKEN
from test_hidden_items import Scene
from test_remaining_pages import JARGON, Read

HOSTILE = '<script>alert("x")</script>'


@pytest.fixture
def guest(conn: Connection, new_source: NewSource, tmp_path: Path) -> Scene:
    """A second listener, signed in and holding a feed token, with one published episode."""
    return Scene(conn, new_source, tmp_path, "newsletter", "guest")


def jargon(html: str) -> list[str]:
    said = Read(html).words()
    return [said[max(0, m.start() - 60) : m.end() + 40] for m in JARGON.finditer(said)]


def credentials(page: Read) -> set[str | None]:
    """The ``t`` of every form and every link to this site's private pages (None: it has none)."""
    urls = [f["action"] for f in page.forms]
    urls += [h for h in page.links if h.startswith(("/listen/", "/feedback"))]
    assert urls
    return {parse_qs(urlsplit(u).query).get("t", [None])[0] for u in urls}


@pytest.mark.parametrize(
    "sentence",
    [
        *why.TERM_SENTENCES.values(),
        why.EXPLORATION_SENTENCE,
        why.RULE_SENTENCE,
        *FIRST_EPISODE_MESSAGES.values(),
        *(message for _, message in IMPORT_ERRORS.values()),
    ],
)
def test_no_sentence_the_code_puts_on_a_listener_page_says_feed_rss_or_rule(sentence: str) -> None:
    assert not JARGON.search(sentence)


@pytest.mark.parametrize("page", ["listen", "account"])
def test_a_story_chosen_by_what_the_listener_asked_for_is_explained_without_jargon(
    guest: Scene, page: str
) -> None:
    detail = {"terms": {"similarity": 0.4}, "rules": 0.1, "sources": 2}
    guest.conn.execute(
        text("""
            INSERT INTO candidate_outcomes (listener_id, episode_date, story_id, outcome, detail)
            SELECT e.listener_id, e.episode_date, s.story_id, 'picked', CAST(:d AS jsonb)
            FROM segments s JOIN episodes e ON e.id = s.episode_id WHERE s.id = :s
        """),
        {"d": json.dumps(detail), "s": guest.segments[0]},
    )
    html = guest.pages()[page]

    assert why.TERM_SENTENCES["similarity"] in Read(html).words()  # the reasons are on the page
    assert jargon(html) == []


def test_live_states_the_renderer_does_not_draw_say_nothing_of_feeds_or_rules(
    guest: Scene,
) -> None:
    client = guest.site.client
    where = {"e": guest.episode, "t": guest.feed_token}
    for words in ("surprise me", "less transfer rumors"):
        rules = (
            [preferences.Rule(scope=("topic", "transfer_rumors"), action="exclude")]
            if words.startswith("less")
            else []
        )
        preferences.store(
            guest.conn, words, rules, episode_id=guest.episode, listener_id=guest.listener
        )
    replies = [
        client.get("/feedback", params={**where, "m": message}) for message in FEEDBACK_MESSAGES
    ]
    replies += [
        client.get("/account/delete"),
        client.post("/account/delete", data={"confirm": "no"}),
        client.post("/account/rules", data={"text": ""}),
        client.post("/account/rules", data={"text": "x" * (preferences.MAX_TEXT + 1)}),
        client.post("/account/time-zone", data={"time_zone": "Nowhere/None"}),
        client.post("/account/mix/shows"),
        client.post("/signin/confirm", data={"t": "not-a-link"}),
    ]
    assert [r.status_code for r in replies[len(FEEDBACK_MESSAGES) :]] == [200, *[400] * 6]
    for reply in replies:
        assert jargon(reply.text) == [], str(reply.url.path)


def test_a_second_listeners_feedback_page_holds_only_their_own_words_and_token(
    guest: Scene,
) -> None:
    mine = preferences.store(
        guest.conn,
        f"more tactics {HOSTILE}",
        [preferences.Rule(scope=("global", None), action="style", note=HOSTILE)],
        episode_id=guest.episode,
        listener_id=guest.listener,
    )
    theirs = preferences.store(
        guest.conn,
        "primary listener's own words",
        [preferences.Rule(scope=("topic", "primary_secret_topic"), action="exclude")],
        episode_id=None,
        listener_id=PRIMARY,
    )
    client = guest.site.client
    html = guest.pages()["feedback"]
    page = Read(html)

    assert "primary listener" not in html and "primary secret topic" not in html
    assert TOKEN not in html
    assert credentials(page) == {guest.feed_token}
    toggles = [f for f in page.forms if f["action"].startswith("/feedback/rules?")]
    assert [f["hidden"]["preference_id"] for f in toggles] == [str(mine)]
    assert HOSTILE not in html and escape(HOSTILE, quote=False)[:14] in html

    where = {"e": guest.episode, "t": guest.feed_token}
    refused = client.post(
        "/feedback/rules",
        params=where,
        data={"preference_id": theirs, "index": 0, "active": "false"},
    )
    assert refused.status_code == 404
    client.cookies.delete(SESSION_COOKIE)
    for token in (TOKEN, "wrong", ""):
        reply = client.get("/feedback", params={"e": guest.episode, "t": token})
        assert reply.status_code == 404
        assert "Public headline" not in reply.text


def test_a_feedback_page_reached_by_the_session_puts_no_token_anywhere(guest: Scene) -> None:
    html = guest.get("/feedback", params={"e": guest.episode})

    assert credentials(Read(html)) == {None}
    assert guest.feed_token not in html and TOKEN not in html


def test_the_confirm_page_escapes_the_token_and_only_the_form_carries_it(guest: Scene) -> None:
    hostile = f'"{HOSTILE}'
    reply = guest.site.client.get("/signin/confirm", params={"t": hostile})
    page = Read(reply.text)

    assert reply.status_code == 200 and reply.headers["cache-control"] == "no-store"
    assert HOSTILE not in reply.text
    assert [f["hidden"] for f in page.forms if f["action"] == "/signin/confirm"] == [{"t": hostile}]
    assert reply.text.count("alert(") == 1
