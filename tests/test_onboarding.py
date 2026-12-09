"""EAR-58: onboarding, pick topics, say it in your own words, subscribe (docs/specs/onboarding.md).

Covers: migration 0025 over existing rows; the service functions (topics offered, saving, the seed
text and its length with the real catalog, the app links); the whole flow end to end with a
scripted model (invite, sign-in, topics, about with an OPML file, the feed link, the feed, the
started listener, the rules and arms); the topic rules (beta, local, disabled, region never
pre-checked); failures that never block (parse, embed, bad OPML, the rate limit); the redirects;
the feed link shown once, `no-store`, the rotation and the feed being off; access (404s, a second
user, the primary listener untouched); and escaping.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from earbrief import accounts, feed_tokens, onboarding, preferences, topics
from earbrief.listeners import PRIMARY, all_listeners
from earbrief.mailer import FakeMailer
from earbrief.web import create_app
from earbrief.web.app import WebConfig, get_conn, get_now, get_tx
from test_accounts import EMAIL, T0, Clock, Site, count, make_config
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_cold_start import REPLY, STATEMENTS, SetupLLM
from test_preferences import BrokenLLM
from test_waitlist import waitlisted

ROOT = Path(__file__).resolve().parent.parent
XSS = "<script>alert(1)</script>"
OPML = (
    b'<?xml version="1.0"?><opml version="2.0"><body>'
    b'<outline text="Tactics Weekly" type="rss" xmlUrl="https://example.test/a.xml" '
    b'description="Football tactics"/></body></opml>'
)


def hostile_opml(title: str) -> bytes:
    return (
        b'<?xml version="1.0"?><opml version="2.0"><body><outline type="rss" '
        b'xmlUrl="https://example.test/a.xml" text="'
        + title.encode().replace(b"<", b"&lt;")
        + b'"/>'
        b"</body></opml>"
    )


class OSite(Site):
    """The accounts ``Site`` with a model client of the test's choosing."""

    def __init__(self, conn: Connection, config: WebConfig, mail: FakeMailer, clock: Clock, llm):
        self.conn, self.mail, self.clock = conn, mail, clock
        app = create_app(config, llm_client=llm)

        def _conn() -> Iterator[Connection]:
            yield conn

        app.dependency_overrides[get_conn] = _conn
        app.dependency_overrides[get_tx] = _conn
        app.dependency_overrides[get_now] = clock
        self.client = TestClient(app, base_url="https://testserver")


def seed_catalog(conn: Connection) -> None:
    conn.execute(text("DELETE FROM topics"))
    rows = [
        ("world", "World news", None, False, False, True),
        ("tech", "Technology", None, False, False, True),
        ("ai", "Artificial intelligence", None, False, False, True),
        ("dc_local", "DC local news", "dc", False, False, True),
        ("health", "Health", None, True, False, True),
        ("dc_traffic_weather", "DC traffic", "dc", False, True, True),
        ("old", "Old topic", None, False, False, False),
    ]
    for position, (key, name, region, beta, local, enabled) in enumerate(rows):
        conn.execute(
            text("""
                INSERT INTO topics (key, name, description, region, beta, local, position, enabled)
                VALUES (:k, :n, :d, :r, :b, :l, :p, :e)
            """),
            {"k": key, "n": name, "d": f"About {name}", "r": region, "b": beta, "l": local,
             "p": position, "e": enabled},
        )  # fmt: skip


def make(conn, tmp_path, mail, clock, llm=None, **over) -> OSite:
    seed_catalog(conn)
    return OSite(conn, make_config(tmp_path, mail, **over), mail, clock, llm or SetupLLM(REPLY))


def invite(site: OSite, email: str = EMAIL, topics: list[str] | None = None) -> str:
    """Invite ``email`` and sign them in with the invite link; return the session cookie."""
    waitlisted(site.conn, email, topics=topics)
    [inv] = accounts.invite_next(site.conn, 1, cap=10, now=T0)
    site.client.cookies.clear()
    r = site.client.post("/signin/confirm", data={"t": inv.token}, follow_redirects=False)
    assert r.status_code == 303
    return r.headers["location"]


def listener_of(conn: Connection, email: str = EMAIL) -> int:
    return conn.execute(
        text("SELECT listener_id FROM users WHERE email = :e"), {"e": email}
    ).scalar_one()


def topics_of(conn: Connection, listener: int) -> list[str]:
    return sorted(
        conn.execute(
            text("SELECT topic_key FROM listener_topics WHERE listener_id = :l"), {"l": listener}
        ).scalars()
    )


def finish_flow(site: OSite, picks=("world", "dc_local"), **form) -> str:
    """Topics then about; return the subscribe page's HTML."""
    r = site.client.post("/onboarding/topics", data={"topics": list(picks)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/onboarding/about"
    r = site.client.post("/onboarding/about", data=form or {"want": "football tactics"})
    assert r.status_code == 200
    return r.text


def feed_token_of(html: str) -> str:
    return html.split("/feed.xml?t=")[1].split('"')[0]


@pytest.fixture
def site(conn, tmp_path, mail, clock) -> OSite:
    return make(conn, tmp_path, mail, clock)


# ── Migration 0025 ──────────────────────────────────────────────────────────


def test_migration_0025_upgrades_and_downgrades_over_existing_rows(
    site: OSite, conn: Connection
) -> None:
    invite(site)
    site.client.post("/onboarding/topics", data={"topics": ["world"]})
    spec = importlib.util.spec_from_file_location(
        "migration_0025", ROOT / "migrations/versions/0025_listener_topics.py"
    )
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    def exists() -> bool:
        return bool(
            conn.execute(
                text("SELECT to_regclass('public.listener_topics') IS NOT NULL")
            ).scalar_one()
        )

    users, listeners = count(conn, "users"), count(conn, "listeners")
    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert not exists()
        migration.upgrade()
    assert exists() and count(conn, "users") == users and count(conn, "listeners") == listeners


# ── Service functions ───────────────────────────────────────────────────────


def test_onboarding_topics_leaves_out_beta_local_and_disabled(conn: Connection) -> None:
    seed_catalog(conn)
    offered = onboarding.onboarding_topics(conn)
    assert [t.key for t in offered] == ["world", "tech", "ai", "dc_local"]
    assert offered[-1].region == "dc" and offered[0].description == "About World news"


def test_save_topics_filters_dedupes_orders_and_replaces(conn: Connection) -> None:
    seed_catalog(conn)
    listener = conn.execute(text("SELECT id FROM listeners ORDER BY id LIMIT 1")).scalar_one()
    saved = onboarding.save_topics(
        conn, listener, ["tech", "world", "tech", "health", "dc_traffic_weather", "old", "zz"],
        now=T0,
    )  # fmt: skip
    assert saved == ["world", "tech"] and topics_of(conn, listener) == ["tech", "world"]
    assert onboarding.save_topics(conn, listener, ["ai"], now=T0) == ["ai"]
    assert topics_of(conn, listener) == ["ai"]
    with pytest.raises(onboarding.OnboardingError, match="no-topics"):
        onboarding.save_topics(conn, listener, ["health", "old"], now=T0)
    assert topics_of(conn, listener) == ["ai"]


def offered(*keys: str) -> list[onboarding.OfferedTopic]:
    return [onboarding.OfferedTopic(k, k.title(), f"About {k}.", None) for k in keys]


def test_seed_text_opens_with_a_line_per_topic_then_the_typed_text() -> None:
    out = onboarding.seed_text(offered("a", "b"), "  more tactics ", " no gossip ")
    want_part = out.split(preferences.SETUP_DONT_WANT)[0]
    assert want_part.startswith(f"{preferences.SETUP_WANT}\n- A: About a.\n- B: About b.\n\n")
    assert "more tactics" in want_part and out.endswith("\nno gossip")


def test_seed_text_is_never_empty_with_nothing_typed() -> None:
    out = onboarding.seed_text(offered("a"), "", "")
    assert "- A: About a." in out and out.strip()
    assert "\n\n\n" not in out


def test_seed_text_trims_the_typed_want_first_then_the_dont_want() -> None:
    topic_lines = offered("a")
    limit = preferences.MAX_SETUP_TEXT
    out = onboarding.seed_text(topic_lines, "w" * limit, "d" * 50)
    assert len(out) <= limit and out.endswith("d" * 50) and "w" in out
    out = onboarding.seed_text(topic_lines, "w" * 100, "d" * limit)
    assert len(out) <= limit and "w" not in out.split(preferences.SETUP_DONT_WANT)[0].split("-")[-1]
    assert "- A: About a." in out and "d" * 100 in out


def test_seed_text_with_the_whole_real_catalog_fits_with_the_typed_text_trimmed() -> None:
    chosen = [
        onboarding.OfferedTopic(t.key, t.name, t.description, t.region)
        for t in topics.load_topics()
        if not t.beta and not t.local
    ]
    assert len(chosen) >= 10
    lines = [f"- {t.name}: {t.description}" for t in chosen]
    out = onboarding.seed_text(chosen, "x" * 6000, "y" * 6000)
    assert len(out) <= preferences.MAX_SETUP_TEXT
    assert all(line in out for line in lines)
    assert len(onboarding.seed_text(chosen, "", "")) < 3000


def test_app_links_use_the_specified_formats() -> None:
    url = "https://earbrief.example.test/feed.xml?t=abc_-D"
    assert dict(onboarding.app_links(url)) == {
        "Apple Podcasts": "podcast://earbrief.example.test/feed.xml?t=abc_-D",
        "Overcast": "overcast://x-callback-url/add?url="
        "https%3A%2F%2Fearbrief.example.test%2Ffeed.xml%3Ft%3Dabc_-D",
        "Pocket Casts": "pktc://subscribe/earbrief.example.test/feed.xml?t=abc_-D",
    }


# ── The whole flow ──────────────────────────────────────────────────────────


def test_invite_to_feed_end_to_end(site: OSite, conn: Connection) -> None:
    primary_before = (
        conn.execute(text("SELECT count(*) FROM bandit_arms WHERE listener_id = 1")).scalar_one(),
        conn.execute(text("SELECT count(*) FROM preferences WHERE listener_id = 1")).scalar_one(),
        conn.execute(text("SELECT embedding IS NULL FROM profile WHERE listener_id = 1")).first(),
    )
    assert invite(site) == "/onboarding/topics"
    listener = listener_of(conn)
    assert listener not in [x.id for x in all_listeners(conn)]
    assert site.client.get("/account", follow_redirects=False).headers["location"] == (
        "/onboarding/topics"
    )

    r = site.client.get("/onboarding/topics")
    assert r.status_code == 200 and "Step 1 of 3" in r.text
    r = site.client.post(
        "/onboarding/topics", data={"topics": ["world", "dc_local"]}, follow_redirects=False
    )
    assert (r.status_code, r.headers["location"]) == (303, "/onboarding/about")
    assert topics_of(conn, listener) == ["dc_local", "world"]

    r = site.client.post(
        "/onboarding/about",
        data={"want": "football tactics", "dont_want": "gossip"},
        files={"subscriptions": ("subs.opml", OPML, "text/x-opml")},
    )
    assert r.status_code == 200 and "Step 3 of 3" in r.text
    assert r.headers["cache-control"] == "no-store"
    token = feed_token_of(r.text)
    assert f"https://earbrief.example.test/feed.xml?t={token}" in r.text
    assert 'id="copy"' in r.text and "This link is yours alone" in r.text
    assert 'href="podcast://earbrief.example.test/feed.xml?t=' in r.text
    assert "overcast://x-callback-url/add?url=https%3A%2F%2F" in r.text
    assert 'href="pktc://subscribe/earbrief.example.test/feed.xml?t=' in r.text

    assert site.client.get("/feed.xml", params={"t": token}).status_code == 200
    assert listener in [x.id for x in all_listeners(conn)]
    assert (
        conn.execute(
            text("SELECT started_at FROM listeners WHERE id = :l"), {"l": listener}
        ).scalar_one()
        == T0
    )
    assert (
        conn.execute(
            text("SELECT listener_id FROM feed_tokens WHERE token_hash = :h"),
            {"h": feed_tokens.token_hash(token)},
        ).scalar_one()
        == listener
    )
    assert topics_of(conn, listener) == ["dc_local", "world"]
    rules = conn.execute(
        text("SELECT count(*) FROM preferences WHERE listener_id = :l AND kind = 'setup'"),
        {"l": listener},
    ).scalar_one()
    assert rules == 1
    arms = conn.execute(
        text("SELECT count(*) FROM bandit_arms WHERE listener_id = :l"), {"l": listener}
    ).scalar_one()
    assert arms > 0
    assert conn.execute(
        text("SELECT embedding IS NOT NULL FROM profile WHERE listener_id = :l"), {"l": listener}
    ).scalar_one()
    # Nothing was written for any other listener.
    assert (
        conn.execute(text("SELECT count(*) FROM bandit_arms WHERE listener_id = 1")).scalar_one(),
        conn.execute(text("SELECT count(*) FROM preferences WHERE listener_id = 1")).scalar_one(),
        conn.execute(text("SELECT embedding IS NULL FROM profile WHERE listener_id = 1")).first(),
    ) == primary_before
    others = conn.execute(
        text("SELECT DISTINCT listener_id FROM bandit_arms WHERE listener_id <> :l"),
        {"l": listener},
    ).scalars()
    assert set(others) <= {PRIMARY}
    # Done: the started user now goes to /account.
    assert site.client.get("/account").status_code == 200


def test_the_model_sees_only_the_seed_text_and_the_opml_statements(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    llm = SetupLLM(REPLY)
    site = make(conn, tmp_path, mail, clock, llm)
    invite(site)
    finish_flow(site, ("world", "tech"), want="tactics", dont_want="gossip")  # no file
    (request,) = llm.requests
    payload = json.loads(request.prompt)
    expected = onboarding.seed_text(onboarding.onboarding_topics(conn)[:2], "tactics", "gossip")
    assert payload["text"] == expected
    assert "- World news: About World news" in payload["text"] and payload["setup"] is True
    (embedded,) = llm.embed_requests
    assert embedded[: len(STATEMENTS)] == STATEMENTS  # the parsed statements, no raw email or token
    assert not any("@" in e or "earbrief.example" in e for e in embedded)


def test_opml_show_statements_join_the_embedded_statements(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    llm = SetupLLM(REPLY)
    site = make(conn, tmp_path, mail, clock, llm)
    invite(site)
    site.client.post("/onboarding/topics", data={"topics": ["world"]})
    r = site.client.post(
        "/onboarding/about",
        data={"want": "tactics"},
        files={"subscriptions": ("s.opml", OPML, "text/x-opml")},
    )
    assert r.status_code == 200
    (embedded,) = llm.embed_requests
    assert any("Tactics Weekly" in e for e in embedded)


# ── Topics offered ──────────────────────────────────────────────────────────


def test_beta_local_and_disabled_topics_are_not_shown_and_not_accepted(
    site: OSite, conn: Connection
) -> None:
    invite(site)
    html = site.client.get("/onboarding/topics").text
    for hidden in ("health", "dc_traffic_weather", "old"):
        assert f'value="{hidden}"' not in html
    r = site.client.post(
        "/onboarding/topics",
        data={"topics": ["health", "dc_traffic_weather", "old", "nope"]},
    )
    assert (
        r.status_code == 400 and 'role="alert"' in r.text and "Pick at least one topic." in r.text
    )
    assert topics_of(conn, listener_of(conn)) == []
    r = site.client.post(
        "/onboarding/topics", data={"topics": ["health", "tech"]}, follow_redirects=False
    )
    assert r.status_code == 303 and topics_of(conn, listener_of(conn)) == ["tech"]


def test_region_topics_sit_in_their_own_fieldset_and_are_never_prechecked(
    site: OSite,
) -> None:
    invite(site, topics=["world", "dc_local"])
    html = site.client.get("/onboarding/topics").text
    assert "Local to Washington, DC" in html
    main, _, region = html.partition("Local to Washington, DC")
    assert 'value="world" checked' in main and 'value="tech" checked' not in main
    assert 'value="dc_local"' in region and "checked" not in region.split("</fieldset>")[0]


def test_a_region_topic_is_prechecked_on_return_only_because_it_was_chosen(
    site: OSite,
) -> None:
    invite(site)
    site.client.post("/onboarding/topics", data={"topics": ["dc_local", "ai"]})
    html = site.client.get("/onboarding/topics").text
    assert 'value="dc_local" checked' in html and 'value="ai" checked' in html
    assert 'value="world" checked' not in html


def test_no_topic_re_renders_with_the_posted_boxes(site: OSite) -> None:
    invite(site)
    r = site.client.post("/onboarding/topics", data={})
    assert r.status_code == 400 and 'role="alert"' in r.text


# ── Failures never block ────────────────────────────────────────────────────


def test_a_failed_parse_still_ends_on_the_subscribe_page_with_a_started_listener(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    site = make(conn, tmp_path, mail, clock, BrokenLLM())
    invite(site)
    html = finish_flow(site)
    listener = listener_of(conn)
    assert "/feed.xml?t=" in html and listener in [x.id for x in all_listeners(conn)]
    row = conn.execute(
        text("SELECT text_raw, parsed_rules FROM preferences WHERE listener_id = :l"),
        {"l": listener},
    ).one()
    assert "- World news: About World news" in row.text_raw and row.parsed_rules == []
    assert (
        conn.execute(
            text("SELECT count(*) FROM bandit_arms WHERE listener_id = :l"), {"l": listener}
        ).scalar_one()
        == 0
    )


def test_a_failed_embed_keeps_the_rules_and_still_finishes(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    class NoEmbed(SetupLLM):
        async def embed(self, texts, *, model):  # type: ignore[no-untyped-def]
            raise ConnectionError("embeddings down")

    site = make(conn, tmp_path, mail, clock, NoEmbed(REPLY))
    invite(site)
    html = finish_flow(site)
    listener = listener_of(conn)
    assert "/feed.xml?t=" in html and listener in [x.id for x in all_listeners(conn)]
    row = conn.execute(
        text("SELECT parsed_rules FROM preferences WHERE listener_id = :l"), {"l": listener}
    ).one()
    assert row.parsed_rules
    assert conn.execute(
        text("SELECT seeded_at IS NULL FROM profile WHERE listener_id = :l"), {"l": listener}
    ).scalar_one()


def test_no_model_configured_still_finishes(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock, monkeypatch
) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    seed_catalog(conn)
    config = make_config(tmp_path, mail)
    site = OSite(conn, config, mail, clock, None)
    invite(site)
    assert "/feed.xml?t=" in finish_flow(site)


def test_a_bad_opml_is_a_400_with_the_text_kept_and_no_model_call(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    llm = SetupLLM(REPLY)
    site = make(conn, tmp_path, mail, clock, llm)
    invite(site)
    site.client.post("/onboarding/topics", data={"topics": ["world"]})
    r = site.client.post(
        "/onboarding/about",
        data={"want": "my words here", "dont_want": "and these"},
        files={"subscriptions": ("s.opml", b"<html>nope</html>", "text/xml")},
    )
    assert r.status_code == 400 and 'role="alert"' in r.text
    assert "That file isn&#39;t an OPML export." in r.text or "isn't an OPML" in r.text
    assert "my words here" in r.text and "and these" in r.text
    assert llm.calls == 0
    assert listener_of(conn) not in [x.id for x in all_listeners(conn)]


def test_more_than_five_submits_an_hour_is_a_429_with_no_model_call(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    llm = SetupLLM(REPLY)
    site = make(conn, tmp_path, mail, clock, llm)
    invite(site)
    site.client.post("/onboarding/topics", data={"topics": ["world"]})
    bad = {"subscriptions": ("s.opml", b"nope", "text/xml")}
    for _ in range(5):
        assert site.client.post("/onboarding/about", files=bad).status_code == 400
    r = site.client.post("/onboarding/about", data={"want": "kept words"}, files=bad)
    assert r.status_code == 429 and 'role="alert"' in r.text
    assert "Too many tries. Wait an hour and try again." in r.text and "kept words" in r.text
    assert llm.calls == 0
    site.clock.now = T0 + dt.timedelta(hours=1, minutes=1)
    assert site.client.post("/onboarding/about", data={"want": "ok"}).status_code == 200
    assert llm.requests


# ── Redirects ───────────────────────────────────────────────────────────────


def test_redirects_between_onboarding_and_the_account(site: OSite, conn: Connection) -> None:
    assert invite(site) == "/onboarding/topics"
    # No saved topics: step 2 goes back to step 1, and so does subscribe.
    r = site.client.get("/onboarding/about", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, "/onboarding/topics")
    r = site.client.get("/onboarding/subscribe", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, "/onboarding/topics")
    r = site.client.post("/onboarding/feed-link", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, "/onboarding/topics")
    r = site.client.post("/onboarding/about", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, "/onboarding/topics")
    finish_flow(site)
    for method, path in (
        ("get", "/onboarding/topics"),
        ("post", "/onboarding/topics"),
        ("get", "/onboarding/about"),
        ("post", "/onboarding/about"),
    ):
        r = getattr(site.client, method)(path, follow_redirects=False)
        assert (r.status_code, r.headers["location"]) == (303, "/account"), (method, path)
    # A sign-in link for the started user still lands on /account.
    token = site.request_link()
    r = site.client.post("/signin/confirm", data={"t": token}, follow_redirects=False)
    assert r.headers["location"] == "/account"


# ── The feed link ───────────────────────────────────────────────────────────


def test_every_response_that_shows_a_token_is_no_store_and_no_referrer(site: OSite) -> None:
    invite(site)
    for path in ("/onboarding/topics",):
        assert site.client.get(path).headers["cache-control"] == "no-store"
    site.client.post("/onboarding/topics", data={"topics": ["world"]})
    r = site.client.get("/onboarding/about")
    assert r.headers["cache-control"] == "no-store"
    r = site.client.post("/onboarding/about", data={"want": "x"})
    assert "/feed.xml?t=" in r.text and r.headers["cache-control"] == "no-store"
    assert '<meta name="referrer" content="no-referrer">' in r.text
    r = site.client.post("/onboarding/feed-link")
    assert "/feed.xml?t=" in r.text and r.headers["cache-control"] == "no-store"


def test_a_later_visit_shows_no_url_and_a_new_link_replaces_the_old_after_its_grace(
    site: OSite, conn: Connection
) -> None:
    invite(site)
    first = feed_token_of(finish_flow(site))
    r = site.client.get("/onboarding/subscribe")
    assert r.status_code == 200 and "/feed.xml" not in r.text and first not in r.text
    assert 'action="/onboarding/feed-link"' in r.text and "button--danger" in r.text
    r = site.client.post("/onboarding/feed-link")
    second = feed_token_of(r.text)
    assert second != first and r.headers["cache-control"] == "no-store"
    assert site.client.get("/feed.xml", params={"t": second}).status_code == 200
    # The old token keeps working for feed_tokens.GRACE (7 days), then 404s.
    assert site.client.get("/feed.xml", params={"t": first}).status_code == 200
    site.clock.now = T0 + feed_tokens.GRACE + dt.timedelta(minutes=1)
    assert site.client.get("/feed.xml", params={"t": first}).status_code == 404
    assert site.client.get("/feed.xml", params={"t": second}).status_code == 200


def test_with_the_feed_off_the_listener_still_starts_and_no_url_is_shown(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    site = make(conn, tmp_path, mail, clock, feed_token=None)
    invite(site)
    html = finish_flow(site)
    assert "/feed.xml" not in html and "podcast://" not in html and "overcast://" not in html
    assert "Feeds are switched off right now" in html and 'role="status"' in html
    listener = listener_of(conn)
    assert listener in [x.id for x in all_listeners(conn)]
    assert (
        conn.execute(
            text("SELECT count(*) FROM feed_tokens WHERE listener_id = :l"), {"l": listener}
        ).scalar_one()
        == 1
    )


# ── Access (EI-4) ───────────────────────────────────────────────────────────

ROUTES = (
    ("get", "/onboarding/topics"),
    ("post", "/onboarding/topics"),
    ("get", "/onboarding/about"),
    ("post", "/onboarding/about"),
    ("get", "/onboarding/subscribe"),
    ("post", "/onboarding/feed-link"),
)


def test_no_session_an_expired_session_or_no_listener_is_a_404_everywhere(
    site: OSite, conn: Connection
) -> None:
    for method, path in ROUTES:
        r = getattr(site.client, method)(path, follow_redirects=False)
        assert r.status_code == 404 and "Not found" in r.text, (method, path)
    # A signed-in admin with no listener.
    accounts.add_user(conn, "admin@x.test", status="active", is_admin=True, now=T0)
    admin = site.sign_in("admin@x.test")
    assert admin
    for method, path in ROUTES:
        assert getattr(site.client, method)(path, follow_redirects=False).status_code == 404
    invite(site)
    assert site.client.get("/onboarding/topics").status_code == 200
    site.clock.now = T0 + accounts.SESSION_TTL + dt.timedelta(days=1)
    for method, path in ROUTES:
        assert getattr(site.client, method)(path, follow_redirects=False).status_code == 404


def test_sign_in_off_makes_every_onboarding_route_a_404(
    conn: Connection, tmp_path: Path, clock: Clock
) -> None:
    seed_catalog(conn)
    site = OSite(conn, make_config(tmp_path, None), FakeMailer(), clock, SetupLLM(REPLY))
    for method, path in ROUTES:
        assert getattr(site.client, method)(path).status_code == 404


def test_a_second_user_never_reads_or_changes_the_first_users_listener(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    llm = SetupLLM(REPLY)
    site = make(conn, tmp_path, mail, clock, llm)
    invite(site, "a@x.test")
    a_token = feed_token_of(finish_flow(site, ("world",), want="a typed words"))
    a_listener = listener_of(conn, "a@x.test")
    snapshot = (
        topics_of(conn, a_listener),
        conn.execute(
            text("SELECT text_raw FROM preferences WHERE listener_id = :l"), {"l": a_listener}
        )
        .scalars()
        .all(),
        conn.execute(
            text("SELECT topic, alpha, beta FROM bandit_arms WHERE listener_id = :l ORDER BY 1"),
            {"l": a_listener},
        ).all(),
        conn.execute(
            text("SELECT count(*) FROM feed_tokens WHERE listener_id = :l"), {"l": a_listener}
        ).scalar_one(),
    )
    primary = (
        conn.execute(text("SELECT count(*) FROM bandit_arms WHERE listener_id = 1")).scalar_one(),
        conn.execute(text("SELECT count(*) FROM preferences WHERE listener_id = 1")).scalar_one(),
    )
    # B is invited, signs in, and onboards with different answers.
    site.client.cookies.clear()
    invite(site, "b@x.test")
    r = site.client.get("/onboarding/topics")
    assert "a typed words" not in r.text
    assert 'value="world" checked' not in r.text  # A's choice is not B's
    b_html = finish_flow(site, ("tech", "ai"), want="b typed words")
    b_listener = listener_of(conn, "b@x.test")
    assert b_listener != a_listener
    assert feed_token_of(b_html) != a_token
    assert topics_of(conn, b_listener) == ["ai", "tech"]
    after = (
        topics_of(conn, a_listener),
        conn.execute(
            text("SELECT text_raw FROM preferences WHERE listener_id = :l"), {"l": a_listener}
        )
        .scalars()
        .all(),
        conn.execute(
            text("SELECT topic, alpha, beta FROM bandit_arms WHERE listener_id = :l ORDER BY 1"),
            {"l": a_listener},
        ).all(),
        conn.execute(
            text("SELECT count(*) FROM feed_tokens WHERE listener_id = :l"), {"l": a_listener}
        ).scalar_one(),
    )
    assert after == snapshot
    assert (
        conn.execute(text("SELECT count(*) FROM bandit_arms WHERE listener_id = 1")).scalar_one(),
        conn.execute(text("SELECT count(*) FROM preferences WHERE listener_id = 1")).scalar_one(),
    ) == primary
    # B's feed-link POST rotates only B's token: A's token is untouched.
    site.client.post("/onboarding/feed-link")
    assert site.client.get("/feed.xml", params={"t": a_token}).status_code == 200
    assert (
        conn.execute(
            text("SELECT count(*) FROM feed_tokens WHERE listener_id = :l AND expires_at IS NULL"),
            {"l": a_listener},
        ).scalar_one()
        == 1
    )


def test_no_route_takes_a_listener_from_the_request(site: OSite, conn: Connection) -> None:
    invite(site)
    mine = listener_of(conn)
    for name in ("listener", "listener_id", "name", "l"):
        r = site.client.post(f"/onboarding/topics?{name}=1", data={"topics": ["world"], name: "1"})
        assert r.status_code in (200, 303)
    assert topics_of(conn, 1) == [] and topics_of(conn, mine) == ["world"]


# ── Escaping and logs ───────────────────────────────────────────────────────


def test_typed_text_and_opml_titles_come_back_escaped(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    llm = SetupLLM(REPLY)
    site = make(conn, tmp_path, mail, clock, llm)
    invite(site)
    site.client.post("/onboarding/topics", data={"topics": ["world"]})
    # The re-rendered form (a bad file keeps the typed text).
    r = site.client.post(
        "/onboarding/about",
        data={"want": XSS, "dont_want": XSS},
        files={"subscriptions": ("s.opml", b"not opml " + XSS.encode(), "text/xml")},
    )
    assert r.status_code == 400 and XSS not in r.text and "&lt;script&gt;" in r.text
    # An OPML title with markup, then the finished flow.
    r = site.client.post(
        "/onboarding/about",
        data={"want": XSS},
        files={"subscriptions": ("s.opml", hostile_opml(XSS), "text/xml")},
    )
    assert (
        r.status_code == 200
        and XSS not in r.text
        and "<script>alert" not in r.text.split("<script>")[0]
    )


def test_no_log_line_holds_typed_text_a_token_or_an_email(
    conn: Connection,
    tmp_path: Path,
    mail: FakeMailer,
    clock: Clock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    site = make(conn, tmp_path, mail, clock, BrokenLLM())
    invite(site, "secret.person@x.test")
    html = finish_flow(site, want="very private words")
    token = feed_token_of(html)
    assert "/feed.xml" in html
    site.client.post("/onboarding/feed-link")
    for needle in (token, "very private words", "secret.person@x.test", "worldwide"):
        assert needle not in caplog.text, needle


# Fix round 1: the two rules that used to sit in the routes.


def test_complete_with_no_result_keeps_the_text_with_no_rules_and_starts_the_listener(
    site: OSite, conn: Connection
) -> None:
    invite(site)
    listener = listener_of(conn)
    token = onboarding.complete(conn, listener, "my seed text", None, now=T0)
    assert token and onboarding.is_started(conn, listener)
    rows = conn.execute(
        text("SELECT text_raw, parsed_rules FROM preferences WHERE listener_id = :l"),
        {"l": listener},
    ).all()
    assert [(r.text_raw, r.parsed_rules) for r in rows] == [("my seed text", [])]
    assert (
        conn.execute(
            text("SELECT listener_id FROM feed_tokens WHERE token_hash = :h"),
            {"h": feed_tokens.token_hash(token)},
        ).scalar_one()
        == listener
    )


def test_prechecked_never_holds_a_region_topic_from_the_waitlist(
    site: OSite, conn: Connection
) -> None:
    invite(site, topics=["world", "dc_local", "health", "old"])
    listener, user = (
        listener_of(conn),
        conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": EMAIL}).scalar_one(),
    )
    assert onboarding.prechecked(conn, user, listener) == {"world"}
    onboarding.save_topics(conn, listener, ["dc_local", "ai"], now=T0)
    assert onboarding.prechecked(conn, user, listener) == {"dc_local", "ai"}
