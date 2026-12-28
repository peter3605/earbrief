"""EAR-62: the /privacy and /terms pages, the footer on every page, and the AI disclosure.

Covers each required claim in ``docs/specs/legal-pages.md`` by a distinctive phrase, the contact
setting (unset and escaped), the footer links on all eight pages, that the legal pages touch no
database, and the disclosure in the stored open: first, once on a rerun and on the reframe path,
and never in the script prompt or the judge payload.
"""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import accounts, opening
from earbrief.audio_cleanup import CACHE_KEEP_DAYS
from earbrief.judge import CRITERIA, JudgeConfig
from earbrief.llm import FakeLLMClient
from earbrief.web import create_app
from earbrief.web.app import FEED_LIMIT, WebConfig, get_conn, get_tx
from test_player import ADMIN, SPANS
from test_script import (
    CONFIG,
    DAY_OPEN,
    DAY_TEMPLATE,
    STORIES_AT_420,
    Items,
    answer,
    items,
    reframed,
    run,
    segments,
    spoil,
)
from test_tts import scripted_episode
from test_web import BASE, TOKEN, client_for, published, timed

__all__ = ["items"]

pytestmark = pytest.mark.anyio

PLACEHOLDER = "A contact address will be added here before launch."

PRIVACY_CLAIMS = {
    "email address": "your email address, to sign you in and to send you sign-in links",
    "interests as typed": "stored as you typed them",
    "ratings and episodes": "thumbs up or down on stories, and which stories each episode had",
    "listening hashes": "keyed hashes of your IP address and",
    "no raw values": "never store the raw values",
    "feed token hash": "we store only a hash of its token",
    "openai receives": "OpenAI receives your typed preferences, interests and style notes",
    "openai gets subscriptions": "the shows in any subscriptions you upload",
    "openai not email": "We do not send it your email address",
    "openai not ratings": "or your ratings",
    "aws": "AWS hosts the app, the database and the audio (us-east-1)",
    "waitlist": "If you join the waitlist: your email address and the topics you tick",
    "time zone": "your time zone",
    "apple": "the account ID Apple gives us",
    "app listening": "when you start, finish, skip or stop a story",
    "form abuse": "keyed hashes of the email address and IP address used",
    "cookie": "One cookie, which keeps you signed in. It lasts 30 days",
    "no ads": "No ads, no analytics services",
    "no selling": "do not sell or share your data with anyone else",
    "retention": "Database backups are deleted within 100 days",
    "audio retention": "We keep the audio of your latest 50 episodes",
    "clip retention": "The recorded clips we make them from are deleted within 8 days of their "
    "last use, unless an unfinished episode still needs them",
    "clips after deletion": "A recorded clip that also appears in someone else's episode stays, "
    "and any other leftover clips are deleted within 8 days of their last use",
    "deletion": "You can delete your account from your account page",
    "ai": "Episodes are written and read by AI",
    "what deletion leaves": "What is left does not identify you",
    "new episodes": "Every new episode says so at the start",
}
TERMS_CLAIMS = {
    "free and invite-only": "free and invite-only",
    "capped": "Places are capped",
    "may change or stop": "the service may change or stop",
    "may be wrong": "They can be wrong and are not advice",
    "ai-written summaries": "AI-written summaries of other outlets' reporting",
    "sources": "link to the sources, which belong to their publishers",
    "feed link personal": "Don't share it or republish it",
    "closed for abuse": "An account may be closed for abuse",
    "no warranty": "no warranty",
    "minimum age": "You must be 13 or older",
    "liability": "is not liable for any loss that comes from using it",
    "liability limits": "rights the law does not let you give up",
}


def flat(page: str) -> str:
    """The page's text on one line, so a phrase may span a line break in the template."""
    return re.sub(r"\s+", " ", page)


@pytest.fixture
def config(tmp_path: Path) -> WebConfig:
    return WebConfig(feed_token=TOKEN, public_base_url=BASE, audio_dir=tmp_path, admin_token=ADMIN)


@pytest.fixture
def client(conn: Connection, config: WebConfig) -> Iterator[TestClient]:
    with client_for(conn, config) as client:
        yield client


@pytest.mark.parametrize("route", ["/privacy", "/terms"])
def test_the_legal_pages_are_public_and_in_effect_with_a_fixed_date(
    client: TestClient, route: str
) -> None:
    page = client.get(route)

    assert page.status_code == 200
    assert "draft" not in page.text.lower()
    assert "not yet in effect" not in page.text
    assert "Last updated: 22 December 2026" in page.text


@pytest.mark.parametrize("claim", PRIVACY_CLAIMS)
def test_the_privacy_page_makes_each_required_claim(client: TestClient, claim: str) -> None:
    assert PRIVACY_CLAIMS[claim] in flat(client.get("/privacy").text)


def test_the_periods_on_the_privacy_page_match_the_code(client: TestClient) -> None:
    text = flat(client.get("/privacy").text)

    assert f"your latest {FEED_LIMIT} episodes" in text
    assert f"It lasts {accounts.SESSION_TTL.days} days" in text
    # The cleanup runs once a day, so a clip can outlive its keep period by one day.
    assert text.count(f"within {CACHE_KEEP_DAYS + 1} days of their last use") == 2


def test_the_privacy_page_does_not_offer_newsletter_forwarding(client: TestClient) -> None:
    # Only the primary listener can forward one (email_in.py), so listeners are not told they can.
    assert "newsletter" not in flat(client.get("/privacy").text).lower()


@pytest.mark.parametrize("claim", TERMS_CLAIMS)
def test_the_terms_page_makes_each_required_claim(client: TestClient, claim: str) -> None:
    assert TERMS_CLAIMS[claim].lower() in flat(client.get("/terms").text).lower()


@pytest.mark.parametrize("route", ["/privacy", "/terms"])
def test_the_contact_is_a_placeholder_unset_and_escaped_when_set(
    config: WebConfig, conn: Connection, route: str
) -> None:
    with client_for(conn, config) as unset:
        assert PLACEHOLDER in unset.get(route).text

    hostile = "a<script>x</script>@example.test"
    with client_for(conn, dataclasses.replace(config, legal_contact_email=hostile)) as client:
        page = client.get(route).text
    assert PLACEHOLDER not in page
    assert "a&lt;script&gt;x&lt;/script&gt;@example.test" in page
    assert "<script>x</script>" not in page

    with client_for(
        conn, dataclasses.replace(config, legal_contact_email="hello@example.test")
    ) as client:
        assert "hello@example.test" in client.get(route).text


def test_the_contact_setting_is_read_from_the_environment(monkeypatch) -> None:
    monkeypatch.delenv("LEGAL_CONTACT_EMAIL", raising=False)
    assert WebConfig.from_env().legal_contact_email is None
    monkeypatch.setenv("LEGAL_CONTACT_EMAIL", "hello@example.test")
    assert WebConfig.from_env().legal_contact_email == "hello@example.test"


async def test_every_html_page_links_to_privacy_and_terms(
    conn: Connection, new_source: NewSource, config: WebConfig, client: TestClient
) -> None:
    episode = await scripted_episode(conn, new_source, stories=2)
    published(conn, config, episode_id=episode)
    timed(conn, episode, SPANS)
    pages = [
        "/",
        f"/feedback?e={episode}&t={TOKEN}",
        f"/listen/{episode}?t={TOKEN}",
        f"/setup?t={ADMIN}",
        f"/admin?t={ADMIN}",
        f"/admin/metrics?t={ADMIN}",
        "/privacy",
        "/terms",
    ]
    for route in pages:
        response = client.get(route)
        assert response.status_code == 200, route
        assert 'href="/privacy"' in response.text, route
        assert 'href="/terms"' in response.text, route


def test_the_legal_pages_read_no_listener_data(conn: Connection, config: WebConfig) -> None:
    # EI-5: with every database dependency refusing, the pages still render, so they read nothing.
    for name, rules in {"ada": "no ada-secret-rule", "bob": "no bob-secret"}.items():
        listener = conn.execute(
            text("INSERT INTO listeners (name) VALUES (:n) RETURNING id"), {"n": name}
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO preferences (text_raw, parsed_rules, listener_id) "
                "VALUES (:t, '[]', :l)"
            ),
            {"t": rules, "l": listener},
        )
    app = create_app(config)

    def refuse() -> Iterator[Connection]:
        raise AssertionError("a legal page opened a database connection")
        yield conn  # pragma: no cover

    app.dependency_overrides[get_conn] = refuse
    app.dependency_overrides[get_tx] = refuse
    with TestClient(app) as client:
        for route in ("/privacy", "/terms"):
            page = client.get(route)
            assert page.status_code == 200
            assert "secret" not in page.text


# ── The AI disclosure ──────────────────────────────────────────────────────


def open_text(conn: Connection) -> str:
    return segments(conn)[0]["script_text"]


async def test_the_open_is_the_disclosure_then_the_models_open(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420)

    await run(conn, FakeLLMClient([answer()]))

    assert open_text(conn) == f"{opening.AI_DISCLOSURE} {DAY_OPEN}"
    assert opening.AI_DISCLOSURE == "This briefing is written and read by AI."


async def test_a_failing_open_is_the_disclosure_then_the_template(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420)

    await run(conn, FakeLLMClient([answer(open="Hello.")]))

    assert open_text(conn) == f"{opening.AI_DISCLOSURE} {DAY_TEMPLATE}"


async def test_the_disclosure_counts_toward_the_opens_spoken_length(
    conn: Connection, items: Items
) -> None:
    from earbrief.grounding import spoken_seconds

    items.many(STORIES_AT_420)

    await run(conn, FakeLLMClient([answer()]))

    row = segments(conn)[0]
    assert row["est_seconds"] == spoken_seconds(row["script_text"])
    assert row["est_seconds"] > spoken_seconds(DAY_OPEN)


async def test_a_rerun_of_the_same_date_has_the_disclosure_once(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420)

    await run(conn, FakeLLMClient([answer()]))
    await run(conn, FakeLLMClient([answer()]))

    assert open_text(conn) == f"{opening.AI_DISCLOSURE} {DAY_OPEN}"
    assert open_text(conn).count(opening.AI_DISCLOSURE) == 1


async def test_the_reframe_path_has_the_disclosure_once(conn: Connection, items: Items) -> None:
    items.many(STORIES_AT_420 + 2)

    report = await run(
        conn, FakeLLMClient([answer(spoil(0)), answer(spoil(0)), answer(), reframed])
    )

    assert report.reframed
    assert open_text(conn).startswith(f"{opening.AI_DISCLOSURE} Today: ")
    assert open_text(conn).count(opening.AI_DISCLOSURE) == 1


def test_disclosed_adds_it_once() -> None:
    once = opening.disclosed("Good morning.")
    assert once == f"{opening.AI_DISCLOSURE} Good morning."
    assert opening.disclosed(once) == once


async def test_the_script_prompt_and_the_judge_payload_never_carry_the_disclosure(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420 + 2)
    judged = dataclasses.replace(CONFIG, judge=JudgeConfig(model="small"))
    good = json.dumps(dict.fromkeys(CRITERIA, 5) | {"notes": "Good."})
    client = FakeLLMClient([answer(spoil(0)), answer(spoil(0)), answer(), reframed, good])

    await run(conn, client, config=judged)

    assert len(client.requests) == 5
    for request in client.requests:
        assert opening.AI_DISCLOSURE not in f"{request.system}\n{request.prompt}"
    assert open_text(conn).startswith(opening.AI_DISCLOSURE)


# ── Added by the tester (EAR-62) ───────────────────────────────────────────

#: Required claims in the spec's privacy table that the parametrized test above does not assert.
MORE_PRIVACY_CLAIMS = {
    "interests you choose": "The topics and interests you choose",
    "kept while the account exists": "Your data is kept while your account exists",
    "delete by writing": "if you cannot sign in, write to the contact address",
}


@pytest.mark.parametrize("claim", MORE_PRIVACY_CLAIMS)
def test_the_privacy_page_makes_the_remaining_required_claims(
    client: TestClient, claim: str
) -> None:
    assert MORE_PRIVACY_CLAIMS[claim] in flat(client.get("/privacy").text)


def test_a_set_contact_is_the_deletion_address(conn: Connection, config: WebConfig) -> None:
    configured = dataclasses.replace(config, legal_contact_email="hello@example.test")
    with client_for(conn, configured) as client:
        page = flat(client.get("/privacy").text)
    deletion = page.split("Deleting your data", 1)[1].split("<h2>", 1)[0]
    assert 'if you cannot sign in, write to <a href="mailto:hello@example.test">' in deletion


def test_a_quote_in_the_contact_cannot_leave_the_href(conn: Connection, config: WebConfig) -> None:
    hostile = 'x@example.test" onclick="alert(1)'
    with client_for(conn, dataclasses.replace(config, legal_contact_email=hostile)) as client:
        for route in ("/privacy", "/terms"):
            page = client.get(route).text
            assert 'onclick="alert(1)' not in page, route
            assert "x@example.test&#34; onclick=&#34;alert(1)" in page, route


def test_the_legal_pages_need_no_credential_and_ignore_a_wrong_one(client: TestClient) -> None:
    for route in ("/privacy", "/terms"):
        assert client.get(route).status_code == 200
        assert client.get(f"{route}?t=wrong").status_code == 200


async def test_a_model_open_that_already_starts_with_the_disclosure_gets_it_once(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420)
    said = f"{opening.AI_DISCLOSURE} {DAY_OPEN}"

    await run(conn, FakeLLMClient([answer(open=said)]))

    assert open_text(conn) == said
    assert open_text(conn).count(opening.AI_DISCLOSURE) == 1


async def test_a_rerun_with_a_failing_open_still_has_the_disclosure_once(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420)

    await run(conn, FakeLLMClient([answer()]))
    await run(conn, FakeLLMClient([answer(open="Hello.")]))

    opens = [r["script_text"] for r in segments(conn) if r["kind"] == "open"]
    assert len(opens) == 1
    assert opens[0].startswith(f"{opening.AI_DISCLOSURE} ")
    assert opens[0].count(opening.AI_DISCLOSURE) == 1


# ── Access logs (EI-8, fix round 1) ────────────────────────────────────────


def _access_line(client: TestClient, url: str, headers: dict[str, str]) -> str:
    import logging

    seen: list[str] = []

    class Grab(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            seen.append(record.getMessage())

    access = logging.getLogger("uvicorn.access")
    handler = Grab()
    access.addHandler(handler)
    old = access.level
    access.setLevel(logging.INFO)
    try:
        status = client.get(url, headers=headers).status_code
        # TestClient bypasses uvicorn, so emit the record uvicorn would write for this request.
        access.info('%s - "%s %s HTTP/%s" %d', "203.0.113.7:5000", "GET", url, "1.1", status)
    finally:
        access.removeHandler(handler)
        access.setLevel(old)
    return seen[-1]


@pytest.mark.parametrize("url", [f"/feed.xml?t={TOKEN}", "/audio/3.mp3?s=sigvalue123&x=1"])
def test_the_access_log_has_no_credential_or_client_address(client: TestClient, url: str) -> None:
    line = _access_line(client, url, {"X-Forwarded-For": "198.51.100.9"})

    for secret in (TOKEN, "sigvalue123", "203.0.113.7", "198.51.100.9"):
        assert secret not in line
    assert url.split("?")[0] in line and "REDACTED" in line
    assert re.search(r" \d{3}$", line)


def test_the_access_log_filter_is_installed_by_the_entry_point() -> None:
    import logging

    from earbrief.web import __main__ as entry
    from earbrief.web import media

    access = logging.getLogger("uvicorn.access")
    saved = list(access.filters)
    access.filters.clear()
    try:
        entry.media.install_log_redaction()
        installed = any(isinstance(f, media.RedactSignature) for f in access.filters)
    finally:
        access.filters[:] = saved
    assert installed


# ── Added by the tester, round 2 ───────────────────────────────────────────


def test_the_web_entry_point_installs_the_filter_before_serving(monkeypatch) -> None:
    """``web`` (the box's ``command: ["web"]``) runs ``main()``; the filter is on before uvicorn."""
    import logging

    from earbrief.web import __main__ as entry
    from earbrief.web import media

    access = logging.getLogger("uvicorn.access")
    saved = list(access.filters)
    installed_at_run: list[bool] = []

    def fake_run(*args: object, **kwargs: object) -> None:
        installed_at_run.append(any(isinstance(f, media.RedactSignature) for f in access.filters))

    monkeypatch.setattr(entry.uvicorn, "run", fake_run)
    access.filters.clear()
    try:
        entry.main()
    finally:
        access.filters[:] = saved
    assert installed_at_run == [True]


def test_every_credential_value_in_a_logged_path_is_redacted() -> None:
    import logging

    from earbrief.web.media import RedactSignature

    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("198.51.100.9:443", "GET", "/setup?t=AAA&m=ok&t=BBB&s=CCC&at=keep", "1.1", 404),
        None,
    )
    RedactSignature().filter(record)
    line = record.getMessage()
    assert line == '- - "GET /setup?t=REDACTED&m=ok&t=REDACTED&s=REDACTED&at=keep HTTP/1.1" 404'


def test_a_percent_encoded_credential_name_is_redacted_in_the_access_log() -> None:
    import logging

    from earbrief.web import media

    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4:5", "GET", "/feed.xml?%74=secrettok&%73=sig&m=keep", "1.1", 200), None,
    )  # fmt: skip

    media.RedactSignature().filter(record)

    line = record.getMessage()
    assert "secrettok" not in line and "sig&" not in line and "=sig" not in line
    assert "%74=REDACTED" in line and "%73=REDACTED" in line and "m=keep" in line


# ── Added by the tester, round 4 (resumed run) ─────────────────────────────


def test_the_retention_section_states_only_the_confirmed_periods(client: TestClient) -> None:
    page = flat(client.get("/privacy").text)
    section = page.split("How long we keep it", 1)[1].split("<h2>", 1)[0]
    section = re.sub(r"<[^>]*>", " ", section)  # the words only, not the closing </h2>

    assert "Database backups are deleted within 100 days" in section
    assert "within 8 days of their last use, unless an unfinished episode" in section
    assert re.findall(r"\d+", section) == [str(FEED_LIMIT), str(CACHE_KEEP_DAYS + 1), "100"]


def test_the_box_sets_the_contact_address_for_web_only() -> None:
    # Peter chose the address in EAR-63; the code itself still has no default (tested above).
    compose = yaml.safe_load(
        (Path(__file__).parent.parent / "box" / "docker-compose.box.yml").read_text()
    )
    set_for = {
        name: service["environment"]["LEGAL_CONTACT_EMAIL"]
        for name, service in compose["services"].items()
        if "LEGAL_CONTACT_EMAIL" in service.get("environment", {})
    }

    assert set_for == {"web": "peterho.dev@gmail.com"}
