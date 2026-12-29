"""Render every web page to static HTML, for screenshots and the accessibility check (EAR-57).

    uv run python scripts/render-pages.py <out-dir>

Builds the app with a TestClient against the database DATABASE_URL names, seeds fake demo rows
inside one transaction, requests every page with valid (made-up) credentials, writes each to
``<out-dir>/<page>.html`` and copies the stylesheet, the fonts and the sample episode to
``<out-dir>/static/``, so the home page can be photographed and its audio played. ``index_off`` is
the home page with sign-in off. It also
writes ``<out-dir>/components.html``, a sheet of every shared part in the real base template
(EAR-B41); it is built here and is never a route. The
transaction is rolled back at the end, so the database is left as it was found. It needs no
provider keys and sends no mail (the mailer is a fake). Not part of the test suite: serve
``<out-dir>`` locally to take screenshots and to run axe-core in a browser.

Every email, name and token below is fake. Nothing prints a token.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import shutil
import sys
import tempfile
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.pool import NullPool

from earbrief import accounts, listeners, preferences
from earbrief.db import database_url
from earbrief.llm import OfflineLLMClient
from earbrief.mailer import FakeMailer
from earbrief.preferences import RESPONDERS
from earbrief.web import create_app
from earbrief.web.app import (
    SESSION_COOKIE,
    TEMPLATES,
    WebConfig,
    get_conn,
    get_transactions,
    get_tx,
)

FEED = "feed-" + "f" * 30
ADMIN = "admin-" + "a" * 30
SALT = "salt-" + "s" * 30
BASE = "https://earbrief.example.test"
NOW = dt.datetime.now(dt.UTC)
STORIES = [
    ("Central bank holds rates as inflation cools", "Reuters"),
    ("Storm closes ferry routes across the strait", "BBC News"),
    ("City council approves a new tram line", "Associated Press"),
]


def seed(conn: Connection) -> dict[str, object]:
    """Fake demo rows: a listener's published episode with stories, a rating, a rule, a waitlist."""
    day = NOW.date()
    episode = conn.execute(
        text("""
            INSERT INTO episodes (episode_date, status, audio_url, duration_ms, published_at)
            VALUES (:day, 'published', :url, 180000, :at) RETURNING id
        """),
        {"day": day, "url": "/audio/0.mp3", "at": NOW},
    ).scalar_one()
    conn.execute(
        text("UPDATE episodes SET audio_url = :url WHERE id = :id"),
        {"url": f"/audio/{episode}.mp3", "id": episode},
    )
    spans = [(0, 4000, "open", None), (4600, 60000, "story", 0), (60600, 110000, "story", 1)]
    spans += [(110600, 170000, "story", 2), (170600, 180000, "signoff", None)]
    segment_ids = []
    # A source per story: a story's section comes from its source's first topic.
    sources = [
        conn.execute(
            text("""
                INSERT INTO sources (name, kind, class, url, topics, trust_score, enabled)
                VALUES (:n, 'rss', 'wire', :u, ARRAY[:t], 0.95, true) RETURNING id
            """),
            {"n": name, "u": f"https://example.invalid/{n}", "t": topic},
        ).scalar_one()
        for n, (name, topic) in enumerate(
            [("Demo Times", "world news"), ("Demo Post", "AI"), ("Demo Ledger", "soccer")]
        )
    ]
    listener = conn.execute(text("SELECT id FROM listeners ORDER BY id LIMIT 1")).scalar_one()
    for position, (start, end, kind, story_index) in enumerate(spans):
        story_id = None
        if story_index is not None:
            title, _outlet = STORIES[story_index]
            raw = conn.execute(
                text("""
                    INSERT INTO raw_items (source_id, external_id, url, raw_title, published_at,
                                           content_hash)
                    VALUES (:s, :e, :u, :t, :at, :h) RETURNING id
                """),
                {
                    "s": sources[story_index],
                    "e": f"demo-{story_index}",
                    "u": f"https://example.invalid/demo/{story_index}",
                    "t": title,
                    "at": NOW,
                    "h": f"demo-hash-{story_index}",
                },
            ).scalar_one()
            vector = (
                "(SELECT array_agg(CASE WHEN g = 1 THEN 1.0 ELSE 0.0 END ORDER BY g)"
                "::real[]::vector FROM generate_series(1, 1536) g)"
            )
            item = conn.execute(
                text(f"""
                    INSERT INTO items (raw_item_id, title, summary, topics, entities, event_type,
                                       claim_type, importance, embedding, model_version)
                    VALUES (:raw, :title, 'A short demo summary.', ARRAY['general'], '[]',
                            'news', 'reported_fact', 3, {vector}, 'demo')
                    RETURNING id
                """),
                {"raw": raw, "title": title},
            ).scalar_one()
            story_id = conn.execute(
                text(f"""
                    INSERT INTO stories (canonical_item_id, first_seen_at, last_seen_at,
                                         max_trust, embedding)
                    VALUES (:item, :at, :at, 0.95, {vector}) RETURNING id
                """),
                {"item": item, "at": NOW},
            ).scalar_one()
            conn.execute(
                text("INSERT INTO story_items (story_id, item_id) VALUES (:s, :i)"),
                {"s": story_id, "i": item},
            )
            # Why it was chosen, as the script stage records it (EAR-B30a). The first story also
            # matches something the listener asked for, so that sentence is on the pages.
            detail = {"terms": {"similarity": 0.4, "importance": 0.3}, "sources": 2}
            if story_index == 0:
                detail["rules"] = 0.1
            conn.execute(
                text("""
                    INSERT INTO candidate_outcomes (listener_id, episode_date, story_id, outcome,
                                                    detail)
                    VALUES (:l, :d, :s, 'picked', CAST(:detail AS jsonb))
                """),
                {"l": listener, "d": day, "s": story_id, "detail": json.dumps(detail)},
            )
        segment_ids.append(
            conn.execute(
                text("""
                    INSERT INTO segments (episode_id, story_id, position, kind, script_text,
                                          start_ms, end_ms)
                    VALUES (:e, :st, :p, :k, 'Demo script text.', :a, :b) RETURNING id
                """),
                {"e": episode, "st": story_id, "p": position, "k": kind, "a": start, "b": end},
            ).scalar_one()
        )
    conn.execute(
        text("INSERT INTO segment_ratings (segment_id, rating) VALUES (:s, 1)"),
        {"s": segment_ids[1]},
    )
    preferences.store(
        conn,
        "less transfer rumors, and explain the why",
        [
            preferences.Rule(scope=("topic", "transfers"), action="exclude"),
            preferences.Rule(scope=("global", None), action="style", note="explain the why"),
        ],
        episode_id=episode,
    )
    for topic, prior, alpha, beta, trials in [
        ("football_tactics", "stated", 5, 2, 3),
        ("energy", "adjacent", 1, 1, 0),
        ("celebrity_gossip", "excluded", 1, 1, 0),
        ("cooking", "other", 1, 4, 1),
    ]:
        conn.execute(
            text("""
                INSERT INTO bandit_arms (topic, alpha, beta, trials, prior, disabled)
                VALUES (:t, :a, :b, :n, :p, :p = 'excluded')
            """),
            {"t": topic, "a": alpha, "b": beta, "n": trials, "p": prior},
        )
    conn.execute(text("DELETE FROM topics"))
    for position, (key, name) in enumerate(
        [
            ("world", "World news"),
            ("tech", "Technology"),
            ("ai", "Artificial intelligence"),
            ("dc_local", "Washington, DC news"),
        ]
    ):
        conn.execute(
            text("""
                INSERT INTO topics (key, name, description, beta, position, enabled, region)
                VALUES (:k, :n, 'demo', false, :p, true, :r)
            """),
            {"k": key, "n": name, "p": position, "r": "dc" if key == "dc_local" else None},
        )
    me = accounts.add_user(
        conn, "demo.listener@example.test", status="active", listener_id=listener, now=NOW
    )
    # A signed-in user whose listener is not started yet, for the onboarding pages.
    new = listeners.create(conn, "demo-onboarding")
    conn.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": new.id})
    conn.execute(text("INSERT INTO profile (listener_id) VALUES (:l)"), {"l": new.id})
    onboarding_user = accounts.add_user(
        conn, "demo.new@example.test", status="active", listener_id=new.id, now=NOW
    )
    conn.execute(
        text("INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, 'world')"),
        {"l": new.id},
    )
    # A second unstarted one with no saved choices: step 1 with nothing picked.
    fresh = listeners.create(conn, "demo-fresh")
    conn.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": fresh.id})
    conn.execute(text("INSERT INTO profile (listener_id) VALUES (:l)"), {"l": fresh.id})
    fresh_user = accounts.add_user(
        conn, "demo.fresh@example.test", status="active", listener_id=fresh.id, now=NOW
    )
    # A started listener who is not the primary one: the only kind that may delete an account.
    leaving = listeners.create(conn, "demo-leaving")
    conn.execute(text("UPDATE listeners SET started_at = now() WHERE id = :l"), {"l": leaving.id})
    leaving_user = accounts.add_user(
        conn, "demo.leaving@example.test", status="active", listener_id=leaving.id, now=NOW
    )
    accounts.join_waitlist(conn, "waiting.one@example.test", ["tech", "world"], now=NOW)
    accounts.join_waitlist(conn, "waiting.two@example.test", ["ai"], now=NOW)
    accounts.join_waitlist(conn, "invited.person@example.test", ["tech"], now=NOW)
    accounts.invite_next(conn, 1, cap=10, now=NOW)
    return {
        "episode": episode,
        "leaving_listener": leaving.id,
        "session": accounts.create_session(conn, me, now=NOW),
        "onboarding_session": accounts.create_session(conn, onboarding_user, now=NOW),
        "leaving_session": accounts.create_session(conn, leaving_user, now=NOW),
        "fresh_session": accounts.create_session(conn, fresh_user, now=NOW),
    }


#: Every component in docs/specs/web-layout.md, in every state (EAR-B41).
COMPONENTS = """{% extends "base.html" %}
{% from "_account_nav.html" import account_nav %}
{% block title %}Components{% endblock %}
{% block wordmark %}<a class="wordmark" href="/">Earbrief</a>{% endblock %}
{% block nav %}{{ account_nav("topics") }}{% endblock %}
{% block page_class %}page--player{% endblock %}
{% block styles %}<link rel="stylesheet" href="/static/player.css">{% endblock %}
{% block content %}
  <h1>Components</h1>

  <h2>Buttons</h2>
  <div class="cluster">
    <button type="button">Default</button>
    <button type="button" class="button--primary">Primary</button>
    <button type="button" class="button--quiet">Quiet</button>
    <button type="button" class="button--danger">Danger</button>
    <a class="button" href="#main">Link button</a>
    <button type="button" class="button--primary button--large">Large</button>
    <button type="button" disabled>Disabled</button>
    <a class="button" aria-disabled="true">Disabled link</a>
  </div>
  <div class="site-footer">
    <div class="legal-links cluster">
    <a class="button button--signal" href="#main">Signal</a>
    <button type="button" class="button--signal" disabled>Signal, disabled</button>
    </div>
  </div>

  <h2>Fields</h2>
  <div class="field">
    <label for="c-text">Text</label>
    <span class="field__hint" id="c-hint">A hint under the label.</span>
    <input id="c-text" type="text" aria-describedby="c-hint">
  </div>
  <div class="field field--large">
    <label for="c-email">Large email</label>
    <input id="c-email" type="email" placeholder="you@example.test">
  </div>
  <div class="field"><label for="c-number">Number</label><input id="c-number" type="number"></div>
  <div class="field"><label for="c-area">Text area</label><textarea id="c-area"></textarea></div>
  <div class="field">
    <label for="c-select">Select</label>
    <select id="c-select"><option>First</option><option>Second</option></select>
  </div>
  <div class="field"><label for="c-file">File</label><input id="c-file" type="file"></div>
  <fieldset>
    <legend>Choices</legend>
    <label><input type="checkbox" checked> Checked box</label>
    <label><input type="checkbox"> Unchecked box</label>
    <label><input type="radio" name="c-radio" checked> Chosen</label>
    <label><input type="radio" name="c-radio"> Not chosen</label>
  </fieldset>

  <h2>Switches</h2>
  <label><input type="checkbox" role="switch" class="switch" checked> Checkbox, on</label>
  <label><input type="checkbox" role="switch" class="switch"> Checkbox, off</label>
  <label><input type="checkbox" role="switch" class="switch" checked disabled> On, disabled</label>
  <label><input type="checkbox" role="switch" class="switch" disabled> Off, disabled</label>
  <div class="cluster">
    {% for checked, disabled, name in [
        ("true", false, "Button, on"), ("false", false, "Button, off"),
        ("true", true, "Button, on, disabled"), ("false", true, "Button, off, disabled")] %}
      <button type="button" role="switch" class="switch" aria-checked="{{ checked }}"
        {% if disabled %}disabled{% endif %}>
        <span class="visually-hidden">{{ name }}</span></button>
    {% endfor %}
  </div>

  <h2>Sections and tags</h2>
  {% for name, label in [
      ("world", "World"), ("business", "Business"), ("tech", "Technology"),
      ("science", "Science"), ("sports", "Sports"),
      ("politics", "Unknown name"), ("", "No name")] %}
    <div class="section{% if name %} section--{{ name }}{% endif %} card">
      <h3>{{ label }}</h3>
      <p><a href="#main">A link</a> and <span class="muted">secondary text</span>.</p>
    </div>
    <p><span class="tag section{% if name %} section--{{ name }}{% endif %}">
      {{ label }}</span></p>
  {% endfor %}

  <h2>Panel and card</h2>
  <div class="cluster">
    <div class="panel"><h3>Panel</h3><p>A quiet block with <code>code</code>.</p></div>
    <div class="card"><h3>Card</h3><p class="muted">Secondary text.</p></div>
  </div>

  <h2>Notices</h2>
  <p class="notice" role="status">Information, with <a href="#main">a link</a>.</p>
  <p class="notice notice--ok" role="status">Saved.</p>
  <p class="notice notice--warn" role="status">A warning.</p>
  <p class="notice notice--error" role="alert">Something went wrong.</p>

  <h2>Table and disclosure</h2>
  <div class="table-wrap" role="region" aria-label="Example table" tabindex="0">
    <table>
      <thead><tr><th>Name</th><th class="num">Count</th></tr></thead>
      <tbody>
        <tr><td>Enabled</td><td class="num">12</td></tr>
        <tr class="disabled"><td>Disabled</td><td class="num">3</td></tr>
      </tbody>
    </table>
  </div>
  <details open><summary>Open disclosure</summary><p>Its contents.</p></details>
  <details><summary>Closed disclosure</summary><p>Hidden contents.</p></details>

  <h2>Thumbs and chapters</h2>
  <ol class="chapters" aria-label="Chapters">
    <li class="section section--world">
      <details class="why" open>
        <summary class="queue__row" aria-current="true">
          <span class="queue__title">Current story</span> <time class="queue__length">1:00</time>
        </summary>
        <div class="queue__more">
          <p>Backed by 1 source</p>
          <div class="thumbs">
            <button type="button" aria-pressed="true">More like this</button>
            <button type="button" aria-pressed="false">Less like this</button>
          </div>
        </div>
      </details>
    </li>
    <li class="section">
      <div class="queue__row">
        <span class="queue__title">A chapter with nothing to open</span>
        <time class="queue__length">0:30</time>
      </div>
    </li>
  </ol>
{% endblock %}
"""


def _today_variants(seeded: dict) -> list[tuple[str, str, list]]:
    """``(page name, session, changes to the demo rows first)`` for /account's other states."""
    episode = {"e": seeded["episode"]}
    return [
        (
            "account_queued",  # a started listener with no published episode yet
            seeded["leaving_session"],
            [
                (
                    "INSERT INTO jobs (listener_id, kind) VALUES (:l, 'first_episode')",
                    {"l": seeded["leaving_listener"]},
                )
            ],
        ),
        (
            "account_plain",  # no sections and no reasons
            seeded["session"],
            [
                (
                    "UPDATE sources SET topics = '{}' WHERE id IN (SELECT r.source_id"
                    " FROM raw_items r JOIN items i ON i.raw_item_id = r.id"
                    " JOIN story_items si ON si.item_id = i.id"
                    " JOIN segments s ON s.story_id = si.story_id WHERE s.episode_id = :e)",
                    episode,
                ),
                (
                    "DELETE FROM candidate_outcomes WHERE story_id IN"
                    " (SELECT story_id FROM segments WHERE episode_id = :e)",
                    episode,
                ),
                (
                    "DELETE FROM story_items WHERE story_id IN"
                    " (SELECT story_id FROM segments WHERE episode_id = :e)",
                    episode,
                ),
            ],
        ),
        (
            "account_no_chapters",
            seeded["session"],
            [("UPDATE segments SET start_ms = NULL, end_ms = NULL WHERE episode_id = :e", episode)],
        ),
    ]


#: A made-up podcast export, for Your mix after an import.
OPML = (
    b'<opml version="2.0"><body><outline type="rss" text="Demo Science Hour"'
    b' xmlUrl="https://example.invalid/science.xml"/></body></opml>'
)


def _mix_pages(conn: Connection, client: TestClient, seeded: dict) -> Iterator[tuple[str, object]]:
    """``(page name, response)`` for /account/mix: empty, filled, refused and after an import."""
    client.cookies.clear()
    client.cookies.update({SESSION_COOKIE: seeded["leaving_session"]})
    yield "account_mix_empty", client.get("/account/mix")

    listener = conn.execute(text("SELECT id FROM listeners ORDER BY id LIMIT 1")).scalar_one()
    for key in ("world", "ai"):
        conn.execute(
            text(
                "INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, :k)"
                " ON CONFLICT DO NOTHING"
            ),
            {"l": listener, "k": key},
        )
    signup = preferences.store(
        conn,
        "What I want: more about batteries",
        [preferences.Rule(scope=("topic", "batteries"), action="multiply_score", factor=1.5)],
        episode_id=None,
        setup=True,
        listener_id=listener,
    )
    unparsed = preferences.store(
        conn, "surprise me now and then", [], episode_id=None, listener_id=listener
    )
    preferences.store(
        conn,
        "less celebrity news",
        [
            preferences.Rule(scope=("topic", "celebrity_gossip"), action="exclude"),
            preferences.Rule(
                scope=("claim_type", "speculation"),
                action="multiply_score",
                factor=0.5,
                active=False,
            ),
        ],
        episode_id=None,
        listener_id=listener,
    )
    for preference, days in ((signup, 40), (unparsed, 1)):
        conn.execute(
            text("UPDATE preferences SET created_at = :at WHERE id = :id"),
            {"at": NOW - dt.timedelta(days=days), "id": preference},
        )
    client.cookies.clear()
    client.cookies.update({SESSION_COOKIE: seeded["session"]})
    yield "account_mix", client.get("/account/mix")
    yield "account_mix_error", client.post("/account/topics")
    files = {"subscriptions": ("shows.opml", OPML, "text/xml")}
    yield "account_mix_imported", client.post("/account/mix/shows", files=files)


def render(out: Path) -> list[Path]:
    engine = create_engine(database_url(), poolclass=NullPool, hide_parameters=True)
    written: list[Path] = []
    with engine.connect() as conn, tempfile.TemporaryDirectory() as audio:
        transaction = conn.begin()
        try:
            seeded = seed(conn)
            config = WebConfig(
                feed_token=FEED,
                public_base_url=BASE,
                audio_dir=Path(audio),
                listen_salt=SALT,
                admin_token=ADMIN,
                mailer=FakeMailer(),
                first_episode_jobs=True,
            )
            # Offline answers: nothing here may reach a provider.
            app = create_app(config, llm_client=OfflineLLMClient(RESPONDERS))

            def _conn() -> Iterator[Connection]:
                yield conn

            app.dependency_overrides[get_conn] = _conn
            app.dependency_overrides[get_tx] = _conn
            # The import opens its own short transactions (EAR-B57): they must be this one too.
            app.dependency_overrides[get_transactions] = lambda: lambda: nullcontext(conn)
            episode = seeded["episode"]
            onboarding = {SESSION_COOKIE: seeded["onboarding_session"]}
            mine = {SESSION_COOKIE: seeded["session"]}
            pages = {
                "index": ("GET", "/", {}),
                "how_it_works": ("GET", "/how-it-works", {}),
                "privacy": ("GET", "/privacy", {}),
                "terms": ("GET", "/terms", {}),
                "signin": ("GET", "/signin", {}),
                "signin_error": ("POST", "/signin", {"data": {"email": "not-an-email"}}),
                "signin_sent": (
                    "POST",
                    "/signin",
                    {"data": {"email": "demo.listener@example.test"}},
                ),
                "signin_confirm": ("GET", "/signin/confirm", {"params": {"t": "demo-link"}}),
                "signin_notice": ("GET", "/account", {}),
                "waitlist": ("GET", "/waitlist", {}),
                "waitlist_error": ("POST", "/waitlist", {"data": {"email": "not-an-email"}}),
                "waitlist_done": (
                    "POST",
                    "/waitlist",
                    {"data": {"email": "new.person@example.test", "topics": ["tech"]}},
                ),
                "account": ("GET", "/account", {"cookies": {SESSION_COOKIE: seeded["session"]}}),
                "account_settings": ("GET", "/account/settings", {"cookies": mine}),
                "account_feed": ("GET", "/account/feed", {"cookies": mine}),
                "account_feed_link": ("POST", "/account/feed-link", {"cookies": mine}),
                "account_delete": (
                    "GET",
                    "/account/delete",
                    {"cookies": {SESSION_COOKIE: seeded["leaving_session"]}},
                ),
                # Onboarding: step 1 as a new user sees it (nothing, then some topics, picked)
                # and refused, then step 2, whose first response issues a made-up user's token.
                "onboarding_topics_empty": (
                    "GET",
                    "/onboarding/topics",
                    {"cookies": {SESSION_COOKIE: seeded["fresh_session"]}},
                ),
                "onboarding_topics": ("GET", "/onboarding/topics", {"cookies": onboarding}),
                "onboarding_topics_error": (
                    "POST",
                    "/onboarding/topics",
                    {"cookies": onboarding, "data": {"want": "football"}},
                ),
                "onboarding_subscribe": (
                    "POST",
                    "/onboarding/topics",
                    {"cookies": onboarding, "data": {"topics": ["world", "tech"]}},
                ),
                "onboarding_subscribe_again": (
                    "GET",
                    "/onboarding/subscribe",
                    {"cookies": onboarding},
                ),
                "feedback": ("GET", "/feedback", {"params": {"e": episode, "t": FEED}}),
                "player": ("GET", f"/listen/{episode}", {"params": {"t": FEED}}),
                "admin": ("GET", "/admin", {"params": {"t": ADMIN}}),
                "metrics": ("GET", "/admin/metrics", {"params": {"t": ADMIN}}),
                "admin_listeners": ("GET", "/admin/listeners", {"params": {"t": ADMIN}}),
                "setup": ("GET", "/setup", {"params": {"t": ADMIN}}),
            }
            out.mkdir(parents=True, exist_ok=True)
            with TestClient(app, base_url="https://testserver") as client:
                for name, (method, path, options) in pages.items():
                    cookies = options.pop("cookies", None)
                    client.cookies.clear()
                    if cookies:
                        client.cookies.update(cookies)
                    response = client.request(method, path, **options)
                    target = out / f"{name}.html"
                    target.write_text(response.text, encoding="utf-8")
                    written.append(target)
                    print(f"{name}: {response.status_code}")
                # Today with less to show (EAR-B45). Each change stays for the ones after it and
                # is rolled back with the rest.
                for name, cookie, changes in _today_variants(seeded):
                    for statement, values in changes:
                        conn.execute(text(statement), values)
                    client.cookies.clear()
                    client.cookies.update({SESSION_COOKIE: cookie})
                    response = client.get("/account")
                    target = out / f"{name}.html"
                    target.write_text(response.text, encoding="utf-8")
                    written.append(target)
                    print(f"{name}: {response.status_code}")
                for name, response in _mix_pages(conn, client, seeded):
                    target = out / f"{name}.html"
                    target.write_text(response.text, encoding="utf-8")
                    written.append(target)
                    print(f"{name}: {response.status_code}")
                # Last: it removes the user it signs in as.
                client.cookies.clear()
                client.cookies.update({SESSION_COOKIE: seeded["leaving_session"]})
                response = client.post("/account/delete", data={"confirm": "delete"})
                target = out / "account_deleted.html"
                target.write_text(response.text, encoding="utf-8")
                written.append(target)
                print(f"account_deleted: {response.status_code}")
            # Step 2 with podcast links switched off: a new link is issued but none is shown.
            no_feed = create_app(dataclasses.replace(config, feed_token=None))
            no_feed.dependency_overrides.update(app.dependency_overrides)
            with TestClient(no_feed, base_url="https://testserver") as client:
                client.cookies.update(onboarding)
                response = client.post("/onboarding/feed-link")
                target = out / "onboarding_subscribe_off.html"
                target.write_text(response.text, encoding="utf-8")
                written.append(target)
                print(f"onboarding_subscribe_off: {response.status_code}")
                client.cookies.clear()
                client.cookies.update(mine)
                response = client.get("/account/feed")
                target = out / "account_feed_off.html"
                target.write_text(response.text, encoding="utf-8")
                written.append(target)
                print(f"account_feed_off: {response.status_code}")
            # The home page as it is with sign-in off (no salt, no mailer): no form, no link.
            off = create_app(dataclasses.replace(config, listen_salt=None, mailer=None))
            with TestClient(off, base_url="https://testserver") as client:
                response = client.get("/")
                target = out / "index_off.html"
                target.write_text(response.text, encoding="utf-8")
                written.append(target)
                print(f"index_off: {response.status_code}")
                response = client.get("/signin")
                target = out / "signin_off.html"
                target.write_text(response.text, encoding="utf-8")
                written.append(target)
                print(f"signin_off: {response.status_code}")
        finally:
            transaction.rollback()
    sheet = out / "components.html"
    sheet.write_text(TEMPLATES.env.from_string(COMPONENTS).render(), encoding="utf-8")
    written.append(sheet)
    static = Path(__file__).resolve().parent.parent / "src/earbrief/web/static"
    (out / "static").mkdir(parents=True, exist_ok=True)
    for sheet in sorted(static.glob("*.css")):
        shutil.copyfile(sheet, out / "static" / sheet.name)
        written.append(out / "static" / sheet.name)
    shutil.copytree(static / "fonts", out / "static/fonts", dirs_exist_ok=True)
    shutil.copytree(static / "sample", out / "static/sample", dirs_exist_ok=True)
    # The demo episode's audio, so a served copy of the player pages has something to play.
    (out / "audio").mkdir(exist_ok=True)
    shutil.copyfile(static / "sample/episode.mp3", out / f"audio/{seeded['episode']}.mp3")
    written.append(out / f"audio/{seeded['episode']}.mp3")
    written += sorted((out / "static/fonts").iterdir())
    written += sorted((out / "static/sample").iterdir())
    return written


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    if not database_url().endswith("/earbrief_loop"):
        print(
            "render-pages: refusing to run: DATABASE_URL is not the loop database", file=sys.stderr
        )
        return 2
    for path in render(Path(sys.argv[1])):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
