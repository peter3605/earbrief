"""Email-in: forwarded newsletters into ``raw_items`` (EAR-B8).

The parsing tests read saved messages in ``tests/fixtures/email/``, one for
each way a newsletter arrives: auto-forwarded (the newsletter's own headers),
forwarded by hand from Gmail (its headers quoted in the body), and an HTML-only
message with encoded headers. The webhook tests post those same bytes to the
real ``POST /email-in`` route against the rolled-back test database, which is
the request the Cloudflare Worker (``email-worker/``, tested with ``node
--test``) makes.
"""

from __future__ import annotations

import datetime as dt
import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import email_in
from earbrief.email_in import EmailInError, html_to_text, parse_message, view_online_link
from earbrief.ingest import content_hash
from earbrief.sources import load_sources
from earbrief.web import create_app
from earbrief.web.app import WebConfig, get_conn, get_tx

FIXTURES = Path(__file__).parent / "fixtures" / "email"
SECRET = secrets.token_urlsafe(32)


def eml(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


# ── Parsing ────────────────────────────────────────────────────────────────


def test_an_auto_forwarded_newsletter_keeps_its_own_headers() -> None:
    item = parse_message(eml("autoforward.eml"))

    assert item.raw_title == "Metro's late-night pilot, composting vote slips, and Fed minutes"
    assert item.author == "Capital Briefing"
    assert item.published_at == dt.datetime(2026, 11, 14, 11, 2, 11, tzinfo=dt.UTC)
    assert item.external_id == "mid:20261114110211.4f2a9c@mail.capitalbriefing.example"
    # The plain part is preferred, decoded from quoted-printable.
    assert item.raw_body is not None
    assert "METRO BOARD APPROVES LATE-NIGHT SERVICE PILOT" in item.raw_body
    assert "until 2 a.m. on Fridays and Saturdays" in item.raw_body
    assert "=\n" not in item.raw_body and "=3D" not in item.raw_body


def test_the_view_in_browser_link_becomes_the_url() -> None:
    item = parse_message(eml("autoforward.eml"))

    assert item.url == "https://capitalbriefing.example/issues/2026-11-14?utm_source=email"


def test_a_hand_forward_from_gmail_is_attributed_to_the_newsletter() -> None:
    item = parse_message(eml("gmail_forward.eml"))

    # The subject and sender are the newsletter's, from the quoted header block,
    # not "Fwd: ..." from Peter.
    assert item.raw_title == "Snow plan, a stadium deal, and a new Circulator route"
    assert item.author == "Capital Briefing"
    assert item.raw_body is not None
    # The forwarder's note and the quoted headers are not part of the story text.
    assert "FYI for the brief" not in item.raw_body
    assert "Forwarded message" not in item.raw_body
    assert "Subject:" not in item.raw_body
    assert item.raw_body.startswith("CAPITAL BRIEFING")
    assert "41,000 tons of salt" in item.raw_body


def test_a_zoneless_gmail_quote_date_falls_back_to_the_forwards_date() -> None:
    # Gmail quotes "Fri, Nov 13, 2026 at 6:01 AM" with no zone; guessing one
    # could move the item across a day boundary, so the forward's own Date wins.
    item = parse_message(eml("gmail_forward.eml"))

    assert item.published_at == dt.datetime(2026, 11, 13, 12, 15, 2, tzinfo=dt.UTC)


def test_a_message_with_no_view_online_link_is_named_by_its_message_id() -> None:
    item = parse_message(eml("gmail_forward.eml"))

    assert item.url == item.external_id == "mid:CAF8x=Q2bN7Lk0t9@mail.gmail.com"


def test_an_html_only_message_is_reduced_to_text() -> None:
    item = parse_message(eml("html_only.eml"))

    # Encoded-word headers decoded, "Fwd:" stripped from an auto-forward too.
    assert item.raw_title == "EU fines chipmaker €1.2bn"
    assert item.author == "The Bytes Letter"
    assert item.url == "https://lettre.example/w/2026-11-12"
    assert item.raw_body is not None
    assert "The Bytes Letter — Nº 212" in item.raw_body
    assert "Café-sized takes on tech & policy." in item.raw_body
    assert "<" not in item.raw_body


def test_script_and_style_never_reach_the_text() -> None:
    text_body, _ = html_to_text(
        "<head><style>p{color:red}</style></head><p>News</p><script>track()</script>"
    )
    assert text_body == "News"


def test_only_an_https_view_online_link_is_taken() -> None:
    assert view_online_link([("http://x.example/a", "View in browser")]) is None
    assert view_online_link([("https://x.example/u", "Unsubscribe")]) is None
    assert view_online_link([("https://x.example/w", "View this email in your browser")]) == (
        "https://x.example/w"
    )


def test_the_content_hash_is_ingests_over_the_stored_text() -> None:
    item = parse_message(eml("autoforward.eml"))

    assert item.content_hash == content_hash(item.raw_title, item.raw_body, item.url)


def test_the_same_bytes_parse_to_the_same_row() -> None:
    assert parse_message(eml("html_only.eml")) == parse_message(eml("html_only.eml"))


def test_a_message_without_a_message_id_is_named_by_its_bytes() -> None:
    raw = b"From: a@example.com\r\nSubject: Hello\r\n\r\nBody text\r\n"

    item = parse_message(raw)

    assert item.external_id.startswith("urn:sha256:")
    assert parse_message(raw).external_id == item.external_id


@pytest.mark.parametrize(
    "raw",
    [b"", b"   \r\n", b"From: a@example.com\r\nSubject:\r\n\r\n\r\n"],
    ids=["empty", "blank", "no-subject-no-body"],
)
def test_a_message_with_nothing_to_store_is_refused(raw: bytes) -> None:
    with pytest.raises(EmailInError):
        parse_message(raw)


def test_the_body_is_capped() -> None:
    raw = b"From: a@example.com\r\nSubject: Long\r\nMessage-ID: <l@x>\r\n\r\n" + b"word " * 50_000

    item = parse_message(raw)

    assert item.raw_body is not None
    assert len(item.raw_body) == email_in.MAX_BODY_CHARS


# ── The allowlist entry ────────────────────────────────────────────────────


def test_the_allowlist_has_the_enabled_email_source_the_webhook_writes_to() -> None:
    (spec,) = [s for s in load_sources() if s.name == email_in.DEFAULT_SOURCE]

    assert spec.kind == "email"
    assert spec.source_class == "newsletter"
    assert spec.url is None
    assert spec.enabled


# ── The webhook ────────────────────────────────────────────────────────────


@pytest.fixture
def config(tmp_path: Path) -> WebConfig:
    return WebConfig(
        feed_token=None, public_base_url=None, audio_dir=tmp_path, email_in_secret=SECRET
    )


@pytest.fixture
def email_source(new_source: NewSource) -> int:
    return new_source(
        email_in.DEFAULT_SOURCE, kind="email", source_class="newsletter", url=None, trust_score=0.7
    )


def client_for(conn: Connection, config: WebConfig) -> TestClient:
    app = create_app(config)

    def _conn() -> Iterator[Connection]:
        yield conn

    app.dependency_overrides[get_conn] = _conn
    app.dependency_overrides[get_tx] = _conn
    return TestClient(app)


@pytest.fixture
def client(conn: Connection, config: WebConfig) -> Iterator[TestClient]:
    with client_for(conn, config) as client:
        yield client


def post(client: TestClient, body: bytes, secret: str | None = SECRET):
    headers = {"content-type": "message/rfc822"}
    if secret is not None:
        headers["authorization"] = f"Bearer {secret}"
    return client.post("/email-in", content=body, headers=headers)


def raw_rows(conn: Connection) -> list[dict]:
    return [
        dict(row)
        for row in conn.execute(
            text("""
                SELECT r.id, s.name, s.kind, r.external_id, r.url, r.raw_title, r.raw_body,
                       r.author, r.published_at, r.content_hash
                FROM raw_items r JOIN sources s ON s.id = r.source_id
                ORDER BY r.id
            """)
        ).mappings()
    ]


def test_a_posted_newsletter_lands_as_a_raw_item_under_the_email_source(
    client: TestClient, conn: Connection, email_source: int
) -> None:
    response = post(client, eml("autoforward.eml"))

    assert response.status_code == 200, response.text
    (row,) = raw_rows(conn)
    assert response.json() == {"raw_item_id": row["id"], "inserted": True}
    expected = parse_message(eml("autoforward.eml"))
    assert row["name"] == email_in.DEFAULT_SOURCE
    assert row["kind"] == "email"
    assert row["external_id"] == expected.external_id
    assert row["url"] == expected.url
    assert row["raw_title"] == expected.raw_title
    assert row["raw_body"] == expected.raw_body
    assert row["author"] == "Capital Briefing"
    assert row["published_at"] == expected.published_at
    assert row["content_hash"] == expected.content_hash


def test_a_posted_newsletter_is_private_to_the_primary_listener(
    client: TestClient, conn: Connection, email_source: int
) -> None:
    """EAR-50: forwarded mail is the primary listener's (listener 1) and no one else's."""
    assert post(client, eml("autoforward.eml")).status_code == 200

    assert conn.execute(text("SELECT listener_id FROM raw_items")).scalar_one() == 1


def test_every_fixture_lands(client: TestClient, conn: Connection, email_source: int) -> None:
    for name in ("autoforward.eml", "gmail_forward.eml", "html_only.eml"):
        assert post(client, eml(name)).status_code == 200, name

    assert len(raw_rows(conn)) == 3


def test_a_redelivered_message_inserts_nothing(
    client: TestClient, conn: Connection, email_source: int
) -> None:
    first = post(client, eml("gmail_forward.eml")).json()
    second = post(client, eml("gmail_forward.eml")).json()

    assert first["inserted"] is True
    assert second == {"raw_item_id": first["raw_item_id"], "inserted": False}
    assert len(raw_rows(conn)) == 1


def test_a_delivery_marks_the_source_alive(
    client: TestClient, conn: Connection, email_source: int
) -> None:
    conn.execute(text("UPDATE sources SET fail_count = 2 WHERE id = :id"), {"id": email_source})

    post(client, eml("html_only.eml"))

    last_ok_at, fail_count = conn.execute(
        text("SELECT last_ok_at, fail_count FROM sources WHERE id = :id"), {"id": email_source}
    ).one()
    assert last_ok_at is not None
    assert fail_count == 0


@pytest.mark.parametrize("secret", [None, "", "wrong", SECRET + "x"])
def test_a_missing_or_wrong_secret_is_a_404_and_stores_nothing(
    client: TestClient, conn: Connection, email_source: int, secret: str | None
) -> None:
    assert post(client, eml("autoforward.eml"), secret=secret).status_code == 404
    assert raw_rows(conn) == []


def test_the_secret_must_be_a_bearer_token(client: TestClient, email_source: int) -> None:
    response = client.post(
        "/email-in", content=eml("autoforward.eml"), headers={"authorization": f"Basic {SECRET}"}
    )
    assert response.status_code == 404


def test_without_a_configured_secret_there_is_no_webhook(
    conn: Connection, tmp_path: Path, email_source: int
) -> None:
    config = WebConfig(feed_token=None, public_base_url=None, audio_dir=tmp_path)

    with client_for(conn, config) as client:
        assert post(client, eml("autoforward.eml"), secret="").status_code == 404
        assert post(client, eml("autoforward.eml"), secret="None").status_code == 404


def test_a_bad_secret_is_refused_before_a_connection_is_opened(config: WebConfig) -> None:
    app = create_app(config)

    def _no_conn() -> Iterator[Connection]:
        raise AssertionError("an unauthenticated request opened a connection")
        yield  # pragma: no cover

    app.dependency_overrides[get_tx] = _no_conn

    with TestClient(app) as client:
        assert post(client, eml("autoforward.eml"), secret="wrong").status_code == 404


def test_an_oversized_message_is_413(
    client: TestClient, conn: Connection, email_source: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(email_in, "MAX_EMAIL_BYTES", 1000)

    assert post(client, eml("autoforward.eml")).status_code == 413
    assert raw_rows(conn) == []


def test_a_message_with_nothing_in_it_is_422(client: TestClient, email_source: int) -> None:
    assert post(client, b"").status_code == 422


def test_without_an_enabled_email_source_the_webhook_is_503(
    client: TestClient, conn: Connection, new_source: NewSource
) -> None:
    # An rss source by the same name is not an email source.
    new_source(email_in.DEFAULT_SOURCE)

    assert post(client, eml("autoforward.eml")).status_code == 503
    assert raw_rows(conn) == []


def test_a_disabled_email_source_takes_nothing(
    client: TestClient, conn: Connection, new_source: NewSource
) -> None:
    new_source(
        email_in.DEFAULT_SOURCE, kind="email", source_class="newsletter", url=None, enabled=False
    )

    assert post(client, eml("autoforward.eml")).status_code == 503


def test_the_source_name_comes_from_config(
    conn: Connection, tmp_path: Path, new_source: NewSource
) -> None:
    new_source("Work newsletters", kind="email", source_class="newsletter", url=None)
    config = WebConfig(
        feed_token=None,
        public_base_url=None,
        audio_dir=tmp_path,
        email_in_secret=SECRET,
        email_in_source="Work newsletters",
    )

    with client_for(conn, config) as client:
        assert post(client, eml("autoforward.eml")).status_code == 200

    (row,) = raw_rows(conn)
    assert row["name"] == "Work newsletters"


def test_config_reads_the_email_in_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EMAIL_IN_SECRET", SECRET)
    monkeypatch.setenv("EMAIL_IN_SOURCE", "Work newsletters")

    config = WebConfig.from_env()

    assert config.email_in_secret == SECRET
    assert config.email_in_source == "Work newsletters"


def test_an_unset_email_in_environment_means_no_webhook_and_the_default_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("EMAIL_IN_SECRET", raising=False)
    monkeypatch.delenv("EMAIL_IN_SOURCE", raising=False)

    config = WebConfig.from_env()

    assert config.email_in_secret is None
    assert config.email_in_source == email_in.DEFAULT_SOURCE
