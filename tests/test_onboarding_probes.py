"""EAR-58 tester probes: onboarding edge cases beyond tests/test_onboarding.py.

Covers: a forged session cookie and unset sign-in settings (404, not 500); catalog text and a
posted key with markup escaped on the topics page; the real-catalog seed text trimming the typed
"want" before the "don't want"; the parse prompt holding exactly the seed text when an OPML file is
sent; a second submit after finishing changing nothing; the copy button hidden without
JavaScript; and the primary listener's profile, rules, arms and token rows byte-for-byte unchanged
by another user's onboarding (EI-4).

EAR-B44: the refusals' order; every topic of the real catalog as the page would offer it (card text,
colour, no banned word); a topic with only one display field, or none, falling back by itself; the
preview's blocks in catalog order, all hidden; the ready-time line with jobs on and off; step 2's
app rows, zone line and Done; and a model failure with jobs on. Fix round 1: a page refused for
its zone can be sent again and saves Eastern; a malformed sections file leaves plain cards.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from earbrief import onboarding, preferences, sections, topics
from earbrief.listeners import PRIMARY, create
from earbrief.mailer import FakeMailer
from earbrief.web.app import ONBOARDING_LIMIT
from test_accounts import T0, Clock, make_config
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_cold_start import REPLY, SetupLLM
from test_onboarding import (
    BANNED,
    OPML,
    ROUTES,
    XSS,
    OSite,
    finish_flow,
    invite,
    listener_of,
    make,
    seed_catalog,
    submit,
    use_tries,
    visible_text,
    written,
)
from test_onboarding import site as site
from test_preferences import BrokenLLM


def test_a_forged_session_cookie_is_a_404_everywhere(site: OSite) -> None:
    site.client.cookies.set("earbrief_session", "forged-" + "x" * 40)
    for method, path in ROUTES:
        r = getattr(site.client, method)(path, follow_redirects=False)
        assert r.status_code == 404, (method, path)


def test_unset_salt_or_base_url_turns_onboarding_off_without_a_500(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    seed_catalog(conn)
    for over in ({"listen_salt": None}, {"public_base_url": None}):
        site = OSite(conn, make_config(tmp_path, mail, **over), mail, clock, SetupLLM(REPLY))
        for method, path in ROUTES:
            assert getattr(site.client, method)(path).status_code == 404, (over, method, path)


def test_catalog_text_and_a_posted_key_with_markup_are_escaped(
    site: OSite, conn: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn.execute(
        text("UPDATE topics SET name = :n, description = :d WHERE key = 'world'"),
        {"n": "World " + XSS, "d": 'Quote " and ' + XSS},
    )
    invite(site)
    html = site.client.get("/onboarding/topics").text
    assert XSS not in html and "&lt;script&gt;" in html
    # Without the file's short text the card shows the catalog's description: escaped too.
    with monkeypatch.context() as m:
        m.setattr(onboarding, "topic_cards", lambda: {})
        plain = site.client.get("/onboarding/topics").text
    assert XSS not in plain and "Quote &#34; and &lt;script&gt;" in plain
    r = site.client.post("/onboarding/topics", data={"topics": [XSS, '"><b>x']})
    assert r.status_code == 400 and XSS not in r.text and '"><b>x' not in r.text


def test_real_catalog_seed_text_trims_the_typed_want_before_the_dont_want() -> None:
    chosen = [
        onboarding.OfferedTopic(t.key, t.name, t.description, t.region)
        for t in topics.load_topics()
        if not t.beta and not t.local
    ]
    dont = "q" * 300
    out = onboarding.seed_text(chosen, "z" * 6000, dont)
    assert len(out) <= preferences.MAX_SETUP_TEXT
    assert out.endswith("\n" + dont)  # the "don't want" is kept whole while it fits
    assert all(f"- {t.name}: {t.description}" in out for t in chosen)
    # Whatever room is left goes to the "want": the text is filled to the limit.
    assert len(out) >= preferences.MAX_SETUP_TEXT - 2


def test_with_an_opml_file_the_parse_prompt_is_exactly_the_seed_text(conn: Connection) -> None:
    seed_catalog(conn)
    listener = create(conn, "opml").id
    onboarding.save_topics(conn, listener, ["tech"], now=T0)
    llm = SetupLLM(REPLY)
    submit(conn, listener, llm, want="chips", dont_want="crypto", opml_data=OPML)
    (request,) = llm.requests
    payload = json.loads(request.prompt)
    tech = [t for t in onboarding.onboarding_topics(conn) if t.key == "tech"]
    assert payload["text"] == onboarding.seed_text(tech, "chips", "crypto")
    assert "@" not in request.prompt and "/feed.xml" not in request.prompt


def test_submitting_step_two_again_after_finishing_changes_nothing(
    site: OSite, conn: Connection
) -> None:
    invite(site)
    finish_flow(site)
    listener = listener_of(conn)

    def state() -> tuple[object, ...]:
        return (
            conn.execute(
                text("SELECT count(*) FROM preferences WHERE listener_id = :l"), {"l": listener}
            ).scalar_one(),
            conn.execute(
                text("SELECT token_hash, expires_at FROM feed_tokens WHERE listener_id = :l"),
                {"l": listener},
            ).all(),
            conn.execute(
                text("SELECT started_at FROM listeners WHERE id = :l"), {"l": listener}
            ).scalar_one(),
        )

    before = state()
    r = site.client.post("/onboarding/about", data={"want": "again"}, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, "/account")
    assert state() == before


def test_the_copy_button_is_hidden_until_javascript_shows_it(site: OSite) -> None:
    invite(site)
    html = finish_flow(site)
    assert '<button type="button" id="copy" hidden>Copy</button>' in html
    assert 'readonly value="https://earbrief.example.test/feed.xml?t=' in html
    assert '<label for="feed-url">Your private link</label>' in html


def test_the_primary_listeners_rows_are_unchanged_by_another_users_onboarding(
    site: OSite, conn: Connection
) -> None:
    preferences.store(
        conn, "primary's own words", [], episode_id=None, setup=True, listener_id=PRIMARY
    )
    conn.execute(
        text("""
            INSERT INTO bandit_arms (listener_id, topic, alpha, beta, prior)
            VALUES (:l, 'world', 3, 2, 'stated'), (:l, 'technology', 2, 5, 'adjacent')
            ON CONFLICT DO NOTHING
        """),
        {"l": PRIMARY},
    )

    def snapshot() -> tuple[object, ...]:
        return tuple(
            conn.execute(text(sql), {"l": PRIMARY}).all()
            for sql in (
                "SELECT row_to_json(p)::text FROM profile p WHERE listener_id = :l",
                "SELECT row_to_json(p)::text FROM preferences p WHERE listener_id = :l ORDER BY id",
                "SELECT row_to_json(a)::text FROM bandit_arms a WHERE listener_id = :l "
                "ORDER BY topic",
                "SELECT row_to_json(f)::text FROM feed_tokens f WHERE listener_id = :l "
                "ORDER BY token_hash",
                "SELECT row_to_json(x)::text FROM listeners x WHERE id = :l",
                "SELECT topic_key FROM listener_topics WHERE listener_id = :l",
            )
        )

    before = snapshot()
    invite(site)
    finish_flow(site, ("world", "tech"), want="something else entirely")
    site.client.post("/onboarding/feed-link")
    assert snapshot() == before


# Fix round 1: onboarding.complete with a successful result, with and without a seed.


def _setup_result(conn: Connection, listener: int):  # type: ignore[no-untyped-def]
    import anyio

    from earbrief import profile as profiles
    from earbrief.llm import TokenBudget

    return anyio.run(
        lambda: profiles.interpret_setup(
            SetupLLM(REPLY),
            "seed",
            known_topics=preferences.known_topics(conn),
            arm_topics=profiles.arm_topics(conn, listener_id=listener),
            parse_model="small",
            embed_model="embed",
            budget=TokenBudget(limit=10**6),
        )
    )


def _counts(conn: Connection, listener: int) -> tuple[object, ...]:
    return (
        conn.execute(
            text("SELECT parsed_rules FROM preferences WHERE listener_id = :l"), {"l": listener}
        ).scalar_one(),
        conn.execute(
            text("SELECT count(*) FROM bandit_arms WHERE listener_id = :l"), {"l": listener}
        ).scalar_one(),
        conn.execute(
            text("SELECT seeded_at IS NOT NULL FROM profile WHERE listener_id = :l"),
            {"l": listener},
        ).scalar_one(),
    )


def test_complete_with_a_parsed_and_seeded_result_applies_it_for_that_listener_only(
    site: OSite, conn: Connection
) -> None:
    from test_accounts import T0

    invite(site)
    listener = listener_of(conn)
    primary = _counts_primary(conn)
    result = _setup_result(conn, listener)
    assert result[1] is not None
    token = onboarding.complete(conn, listener, "the seed text", result, now=T0)
    rules, arms, seeded = _counts(conn, listener)
    assert rules and arms > 0 and seeded is True
    assert onboarding.is_started(conn, listener)
    assert site.client.get("/feed.xml", params={"t": token}).status_code == 200
    assert _counts_primary(conn) == primary


def test_complete_with_a_parse_but_no_seed_keeps_the_rules_unseeded(
    site: OSite, conn: Connection
) -> None:
    from test_accounts import T0

    invite(site)
    listener = listener_of(conn)
    parsed, _seed = _setup_result(conn, listener)
    token = onboarding.complete(conn, listener, "the seed text", (parsed, None), now=T0)
    rules, _arms, seeded = _counts(conn, listener)
    assert rules and seeded is False
    assert onboarding.is_started(conn, listener) and token


def _counts_primary(conn: Connection) -> tuple[object, ...]:
    return tuple(
        conn.execute(text(sql), {"l": PRIMARY}).all()
        for sql in (
            "SELECT row_to_json(p)::text FROM profile p WHERE listener_id = :l",
            "SELECT count(*) FROM preferences WHERE listener_id = :l",
            "SELECT count(*) FROM bandit_arms WHERE listener_id = :l",
        )
    )


# ── EAR-B44: sign-up in two steps ───────────────────────────────────────────


def test_refusals_come_in_the_specified_order_and_do_not_spend_a_try(
    site: OSite, conn: Connection
) -> None:
    invite(site)
    before = written(conn)
    # Both wrong: the topic is named first. More bad posts than tries: none of them counts.
    for _ in range(ONBOARDING_LIMIT + 1):
        r = site.client.post("/onboarding/topics", data={"time_zone": "Mars/Olympus"})
        assert r.status_code == 400 and "Pick at least one topic." in r.text
        assert "Pick a time zone from the list." not in r.text
    use_tries(conn, ONBOARDING_LIMIT)
    # Out of tries and a bad zone: still the zone.
    bad_zone = {"topics": ["tech"], "time_zone": "Mars/Olympus"}
    r = site.client.post("/onboarding/topics", data=bad_zone)
    assert r.status_code == 400 and "Pick a time zone from the list." in r.text
    assert site.client.post("/onboarding/topics", data={"topics": ["tech"]}).status_code == 429
    assert written(conn) == before


def test_every_real_topic_has_a_card_and_no_banned_word(site: OSite, conn: Connection) -> None:
    catalog = topics.load_topics()
    assert all(t.about and t.section for t in catalog)
    # Offer all of them, so a topic hidden today is checked before it is shown.
    conn.execute(text("DELETE FROM topics"))
    for position, t in enumerate(catalog):
        conn.execute(
            text("""
                INSERT INTO topics (key, name, description, region, beta, local, position, enabled)
                VALUES (:k, :n, :d, :r, false, false, :p, true)
            """),
            {"k": t.key, "n": t.name, "d": t.description, "r": t.region, "p": position},
        )
    invite(site)
    html = site.client.get("/onboarding/topics").text
    css = (Path(topics.__file__).parent / "web/static/earbrief.css").read_text()
    for t in catalog:
        card = html.split(f'value="{t.key}"')[0].rsplit("<label", 1)[1]
        assert f'class="topic-card section--{t.section}"' in card, t.key
        # Politics and local share the neutral colour (docs/specs/web-layout.md).
        neutral = t.section in ("politics", "local")
        assert (f".section--{t.section} {{" in css) is not neutral, t.section
    assert html.count("topic-card__about") == len(catalog)
    assert not BANNED.search(visible_text(html))


def test_one_topic_without_its_display_fields_falls_back_alone(
    site: OSite, monkeypatch: pytest.MonkeyPatch
) -> None:
    cards = {
        "world": onboarding.TopicCard(None, "world"),
        "tech": onboarding.TopicCard("Short text.", None),
        "ai": onboarding.TopicCard("Full card.", "tech"),
    }
    monkeypatch.setattr(onboarding, "topic_cards", lambda: cards)
    invite(site)
    html = site.client.get("/onboarding/topics").text

    def card(key: str) -> str:
        head, tail = html.split(f'name="topics" value="{key}"')
        return head.rsplit("<label", 1)[1] + tail.split("</label>")[0]

    assert "section--world" in card("world") and "About World news" in card("world")
    assert "section--" not in card("tech") and "Short text." in card("tech")
    assert "section--tech" in card("ai") and "Full card." in card("ai")
    assert "section--" not in card("dc_local") and "About DC local news" in card("dc_local")


def test_the_preview_has_a_hidden_block_per_offered_topic_in_catalog_order(site: OSite) -> None:
    invite(site, topics=["world"])
    html = site.client.get("/onboarding/topics").text
    assert 'value="world" checked' in html
    stack = html.split('<ul class="episode__stack"')[1].split("</ul>")[0]
    blocks = re.findall(r'<li [^>]*data-topic="([a-z_]+)"( hidden)?>', stack)
    assert blocks == [(k, " hidden") for k in ("world", "tech", "ai", "dc_local")]


@pytest.mark.parametrize("on", [True, False])
def test_the_ready_time_line_follows_the_first_episode_setting(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock, on: bool
) -> None:
    site = make(conn, tmp_path, mail, clock, first_episode_jobs=on)
    invite(site)
    html = site.client.get("/onboarding/topics").text
    assert ("usually ready within five minutes." in html) is on
    assert (
        "We\u2019ll make your first episode in the next daily run, "
        "which starts at 5am New York time." in html
    ) is not on
    assert "news decides what makes it in." in html
    # Under the heading, and said once (EAR-B55).
    line = "You can change them any time in Your mix, and changes start with your next episode."
    assert html.count(line) == 1 and html.index(line) < html.index('<aside class="episode"')
    assert "change this any time" not in html
    done = finish_flow(site)
    assert ('data-state="queued"' in done) is on and ('data-state="none"' in done) is not on
    assert ("/onboarding/first-episode" in done) is on  # the poller


def test_step_two_has_whole_row_app_links_the_zone_and_done_in_every_state(
    site: OSite,
) -> None:
    invite(site)
    shown = finish_flow(site, want="x", time_zone="Europe/London")
    again = site.client.get("/onboarding/subscribe").text
    rows = shown.split('<ul class="app-rows">')[1].split("</ul>")[0]
    names = re.findall(r"<li><a href=\"[^\"]+\">([^<]+)</a></li>", rows)
    assert names == ["Apple Podcasts", "Overcast", "Pocket Casts"]
    assert "app-rows" not in again and "Get a new link" in again and "seven days" in again
    for html in (shown, again):
        assert "Where do you want to listen?</h1>" in html and "Step 2 of 2" in html
        assert "Time zone: <strong>London</strong>" in html
        assert '<a href="/account/mix">Change</a>' in html
        assert re.search(r'<a class="[^"]*" href="/account">Done</a>', html)


def test_a_model_failure_with_jobs_on_still_saves_everything_else(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    site = make(conn, tmp_path, mail, clock, BrokenLLM(), first_episode_jobs=True)
    invite(site)
    html = finish_flow(site, ("tech",), want="chips", time_zone="Europe/London")
    chosen, setup, arms, listener, tokens, queued = written(conn)
    assert [r.topic_key for r in chosen] == ["tech"] and len(setup) == 1 and not arms
    assert listener[0].started_at == T0 and listener[0].time_zone == "Europe/London"
    assert tokens[0][0] == 1 and queued[0][0] == 1 and "/feed.xml?t=" in html


@pytest.mark.parametrize("bad", ["Mars/Olympus", "", "<b>x</b>"])
def test_a_page_refused_for_its_zone_can_be_sent_again_and_saves_eastern(
    site: OSite, conn: Connection, bad: str
) -> None:
    invite(site)
    r = site.client.post("/onboarding/topics", data={"topics": ["tech"], "time_zone": bad})
    assert r.status_code == 400 and "<b>x</b>" not in r.text
    # What a browser would send: the one selected option, not the list's first.
    chosen = re.findall(r'<option value="([^"]+)" selected>', r.text)
    assert chosen == ["America/New_York"]
    finish_flow(site, ("tech",), want="", time_zone=chosen[0])
    assert written(conn)[3][0].time_zone == "America/New_York"


@pytest.mark.parametrize("document", ["sections: [", "- not a mapping", "sections: {a: b}"])
def test_a_malformed_sections_file_leaves_plain_cards_and_sign_up_works(
    site: OSite, monkeypatch: pytest.MonkeyPatch, document: str
) -> None:
    parse = sections.parse
    monkeypatch.setattr(sections, "load", lambda: parse(document))
    with pytest.raises(topics.TopicsError) as caught:
        topics.load_topics()
    assert "sections.yaml cannot be read" in str(caught.value) and "\n" not in str(caught.value)
    invite(site)
    r = site.client.get("/onboarding/topics")
    assert r.status_code == 200 and "About World news" in r.text
    assert "topic-card section--" not in r.text
    assert "/feed.xml?t=" in finish_flow(site)
