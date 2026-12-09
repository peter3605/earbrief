"""Render every web page to static HTML, for screenshots and the accessibility check (EAR-57).

    uv run python scripts/render-pages.py <out-dir>

Builds the app with a TestClient against the database DATABASE_URL names, seeds fake demo rows
inside one transaction, requests every page with valid (made-up) credentials, writes each to
``<out-dir>/<page>.html`` and copies the stylesheet to ``<out-dir>/static/earbrief.css``. The
transaction is rolled back at the end, so the database is left as it was found. It needs no
provider keys and sends no mail (the mailer is a fake). Not part of the test suite: serve
``<out-dir>`` locally to take screenshots and to run axe-core in a browser.

Every email, name and token below is fake. Nothing prints a token.
"""

from __future__ import annotations

import datetime as dt
import shutil
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.pool import NullPool

from earbrief import accounts, listeners, preferences
from earbrief.db import database_url
from earbrief.mailer import FakeMailer
from earbrief.web import create_app
from earbrief.web.app import SESSION_COOKIE, WebConfig, get_conn, get_tx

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
    source = conn.execute(
        text("""
            INSERT INTO sources (name, kind, class, url, trust_score, enabled)
            VALUES ('Demo Wire', 'rss', 'wire', 'https://example.invalid/feed', 0.95, true)
            RETURNING id
        """)
    ).scalar_one()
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
                    "s": source,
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
    listener = conn.execute(text("SELECT id FROM listeners ORDER BY id LIMIT 1")).scalar_one()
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
        "session": accounts.create_session(conn, me, now=NOW),
        "onboarding_session": accounts.create_session(conn, onboarding_user, now=NOW),
        "leaving_session": accounts.create_session(conn, leaving_user, now=NOW),
    }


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
            )
            app = create_app(config)

            def _conn() -> Iterator[Connection]:
                yield conn

            app.dependency_overrides[get_conn] = _conn
            app.dependency_overrides[get_tx] = _conn
            episode = seeded["episode"]
            onboarding = {SESSION_COOKIE: seeded["onboarding_session"]}
            mine = {SESSION_COOKIE: seeded["session"]}
            pages = {
                "index": ("GET", "/", {}),
                "how_it_works": ("GET", "/how-it-works", {}),
                "privacy": ("GET", "/privacy", {}),
                "terms": ("GET", "/terms", {}),
                "signin": ("GET", "/signin", {}),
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
                "account_topics": ("GET", "/account/topics", {"cookies": mine}),
                "account_rules": ("GET", "/account/rules", {"cookies": mine}),
                "account_feed": ("GET", "/account/feed", {"cookies": mine}),
                "account_feed_link": ("POST", "/account/feed-link", {"cookies": mine}),
                "account_delete": (
                    "GET",
                    "/account/delete",
                    {"cookies": {SESSION_COOKIE: seeded["leaving_session"]}},
                ),
                # Onboarding: the third page is the response that issues a made-up user's token.
                "onboarding_topics": ("GET", "/onboarding/topics", {"cookies": onboarding}),
                "onboarding_about": ("GET", "/onboarding/about", {"cookies": onboarding}),
                "onboarding_subscribe": (
                    "POST",
                    "/onboarding/about",
                    {"cookies": onboarding, "data": {"want": "football"}},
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
        finally:
            transaction.rollback()
    css = Path(__file__).resolve().parent.parent / "src/earbrief/web/static/earbrief.css"
    (out / "static").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(css, out / "static/earbrief.css")
    written.append(out / "static/earbrief.css")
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
