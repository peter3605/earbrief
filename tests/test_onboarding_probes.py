"""EAR-58 tester probes: onboarding edge cases beyond tests/test_onboarding.py.

Covers: a forged session cookie and unset sign-in settings (404, not 500); catalog text and a
posted key with markup escaped on the topics page; the real-catalog seed text trimming the typed
"want" before the "don't want"; the parse prompt holding exactly the seed text when an OPML file is
sent; a second submit of step 2 after finishing changing nothing; the copy button hidden without
JavaScript; and the primary listener's profile, rules, arms and token rows byte-for-byte unchanged
by another user's onboarding (EI-4).
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import Connection, text

from earbrief import onboarding, preferences, topics
from earbrief.listeners import PRIMARY
from earbrief.mailer import FakeMailer
from test_accounts import Clock, make_config
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_cold_start import REPLY, SetupLLM
from test_onboarding import (
    OPML,
    ROUTES,
    XSS,
    OSite,
    finish_flow,
    invite,
    listener_of,
    make,
    seed_catalog,
)
from test_onboarding import site as site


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
    site: OSite, conn: Connection
) -> None:
    conn.execute(
        text("UPDATE topics SET name = :n, description = :d WHERE key = 'world'"),
        {"n": "World " + XSS, "d": 'Quote " and ' + XSS},
    )
    invite(site)
    html = site.client.get("/onboarding/topics").text
    assert XSS not in html and "&lt;script&gt;" in html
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


def test_with_an_opml_file_the_parse_prompt_is_exactly_the_seed_text(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    llm = SetupLLM(REPLY)
    site = make(conn, tmp_path, mail, clock, llm)
    invite(site)
    site.client.post("/onboarding/topics", data={"topics": ["tech"]})
    r = site.client.post(
        "/onboarding/about",
        data={"want": "chips", "dont_want": "crypto"},
        files={"subscriptions": ("s.opml", OPML, "text/x-opml")},
    )
    assert r.status_code == 200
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
    assert '<label for="feed-url">Your private feed link</label>' in html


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
