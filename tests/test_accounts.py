"""EAR-54: accounts, sign-in links, sessions and the mailer (docs/specs/accounts.md).

Covers: migration 0022 (upgrade and downgrade over rows, the email check at the database); the
service functions (links stored only as hashes, single use in one conditional UPDATE, expiry,
session renewal, rate windows); the routes (one mail per known user, the same page for unknown,
waitlisted and deleted, GET confirm not spending the link, the cookie's attributes, 400s, 404s,
429s, a MailError); sign-in off when a setting is unset; that a session cookie opens none of the
token routes; that no log record holds an email, token or hash; and SmtpMailer / from_env.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import logging
import re
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from typing import ClassVar

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import Connection, event, text
from sqlalchemy.exc import IntegrityError

from earbrief import accounts, mailer
from earbrief.mailer import FakeMailer, MailError, SmtpMailer
from earbrief.web import create_app, media
from earbrief.web.app import WebConfig, get_conn, get_now, get_transactions, get_tx
from test_web import BASE, TOKEN

ROOT = Path(__file__).resolve().parent.parent
SALT = "s" * 32
T0 = dt.datetime(2026, 12, 2, 12, 0, tzinfo=dt.UTC)
EMAIL = "ada@example.test"
LINK = re.compile(r"https://\S+/signin/confirm\?t=([\w-]+)")


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> dt.datetime:
        return self.now


class Site:
    def __init__(self, conn: Connection, config: WebConfig, mail: FakeMailer, clock: Clock):
        self.conn, self.mail, self.clock = conn, mail, clock
        app = create_app(config)

        def _conn() -> Iterator[Connection]:
            yield conn

        app.dependency_overrides[get_conn] = _conn
        app.dependency_overrides[get_tx] = _conn
        app.dependency_overrides[get_transactions] = lambda: lambda: nullcontext(conn)
        app.dependency_overrides[get_now] = clock
        self.client = TestClient(app, base_url="https://testserver")

    def request_link(self, email: str = EMAIL) -> str:
        before = len(self.mail.sent)
        assert self.client.post("/signin", data={"email": email}).status_code == 200
        assert len(self.mail.sent) == before + 1
        return LINK.search(self.mail.sent[-1][2]).group(1)  # type: ignore[union-attr]

    def sign_in(self, email: str = EMAIL) -> str:
        token = self.request_link(email)
        r = self.client.post("/signin/confirm", data={"t": token}, follow_redirects=False)
        assert r.status_code == 303
        return self.client.cookies["earbrief_session"]


def make_config(tmp_path: Path, mail: FakeMailer | None, **over: object) -> WebConfig:
    fields: dict[str, object] = {
        "feed_token": TOKEN,
        "public_base_url": BASE,
        "audio_dir": tmp_path,
        "listen_salt": SALT,
        "admin_token": "adm-" + "x" * 40,
        "mailer": mail,
    }
    fields.update(over)
    return WebConfig(**fields)  # type: ignore[arg-type]


@pytest.fixture
def mail() -> FakeMailer:
    return FakeMailer()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def site(conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock) -> Site:
    return Site(conn, make_config(tmp_path, mail), mail, clock)


def user(conn: Connection, email: str = EMAIL, status: str = "active", **kw: object) -> int:
    return accounts.add_user(conn, email, status=status, now=T0, **kw)  # type: ignore[arg-type]


def count(conn: Connection, table: str) -> int:
    return conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


# ── Migration 0022 ──────────────────────────────────────────────────────────


def test_migration_0022_upgrades_and_downgrades_over_existing_rows(conn: Connection) -> None:
    user(conn)
    spec = importlib.util.spec_from_file_location(
        "migration_0022", ROOT / "migrations/versions/0022_accounts.py"
    )
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    names = {"users", "signin_links", "sessions", "rate_events"}

    def tables() -> set[str]:
        return set(
            conn.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
            ).scalars()
        )

    listeners_before = count(conn, "listeners")
    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert not names & tables()
        migration.upgrade()

    assert names <= tables()
    assert count(conn, "listeners") == listeners_before


@pytest.mark.parametrize("email", ["Ada@Example.test", " ada@example.test", "ada@example.test "])
def test_the_users_email_check_refuses_mixed_case_and_spaces(conn: Connection, email: str) -> None:
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(text("INSERT INTO users (email, status) VALUES (:e, 'active')"), {"e": email})


# ── Service functions ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Ada@Example.TEST ", "ada@example.test"),
        ("a@b", "a@b"),
        ("", None),
        ("no-at-sign", None),
        ("a@@b", None),
        ("@b", None),
        ("a@", None),
        ("a b@c", None),
        ("a@b@c", None),
        ("a" * 250 + "@b.co", None),
        (None, None),
    ],
)
def test_normalize_email(raw: str | None, expected: str | None) -> None:
    assert accounts.normalize_email(raw) == expected


def test_add_user_sets_activated_at_only_when_active_and_refuses_a_taken_email(
    conn: Connection,
) -> None:
    a = user(conn, "a@x.test", "active")
    w = user(conn, "w@x.test", "waitlisted")
    rows = {r.id: r.activated_at for r in conn.execute(text("SELECT id, activated_at FROM users"))}
    assert rows[a] == T0 and rows[w] is None
    with pytest.raises(accounts.AccountError):
        user(conn, "a@x.test")


def test_a_link_is_stored_as_the_sha256_of_its_token_and_expires_in_15_minutes(
    conn: Connection,
) -> None:
    uid = user(conn)
    token = accounts.request_signin(conn, EMAIL, now=T0)
    assert token
    row = conn.execute(text("SELECT * FROM signin_links")).one()
    assert bytes(row.token_hash) == hashlib.sha256(token.encode()).digest()
    assert token.encode() not in bytes(row.token_hash)
    assert (row.user_id, row.purpose, row.expires_at) == (
        uid,
        "signin",
        T0 + dt.timedelta(minutes=15),
    )


def test_request_signin_gives_nothing_for_unknown_waitlisted_or_deleted(conn: Connection) -> None:
    user(conn, "w@x.test", "waitlisted")
    user(conn, "d@x.test", "deleted")
    for email in ("nobody@x.test", "w@x.test", "d@x.test"):
        assert accounts.request_signin(conn, email, now=T0) is None
    assert count(conn, "signin_links") == 0


def test_a_link_is_used_once_expires_and_needs_a_live_user(conn: Connection) -> None:
    uid = user(conn)
    token = accounts.request_signin(conn, EMAIL, now=T0)
    assert token
    assert accounts.consume_link(conn, token, now=T0) == uid
    assert accounts.consume_link(conn, token, now=T0) is None

    late = accounts.request_signin(conn, EMAIL, now=T0)
    assert late
    over = T0 + dt.timedelta(minutes=15, seconds=1)
    assert accounts.consume_link(conn, late, now=over) is None

    ok = accounts.request_signin(conn, EMAIL, now=T0)
    assert ok
    assert accounts.consume_link(conn, ok, now=T0 + dt.timedelta(minutes=14, seconds=59)) == uid

    gone = accounts.request_signin(conn, EMAIL, now=T0)
    assert gone
    conn.execute(text("UPDATE users SET status = 'deleted'"))
    assert accounts.consume_link(conn, gone, now=T0) is None
    assert accounts.consume_link(conn, "random-token", now=T0) is None


def test_consume_link_is_one_conditional_update_returning(conn: Connection) -> None:
    # Racing requests are serialized by the row lock on that one UPDATE; the loser's WHERE
    # (used_at IS NULL) no longer matches, so at most one wins.
    user(conn)
    token = accounts.request_signin(conn, EMAIL, now=T0)
    assert token
    statements: list[str] = []

    def record(_c, _cur, statement, *_a) -> None:  # type: ignore[no-untyped-def]
        statements.append(statement)

    event.listen(conn, "before_cursor_execute", record)
    try:
        accounts.consume_link(conn, token, now=T0)
    finally:
        event.remove(conn, "before_cursor_execute", record)

    assert len(statements) == 1
    sql = " ".join(statements[0].split()).upper()
    assert sql.startswith("UPDATE SIGNIN_LINKS") and "USED_AT IS NULL" in sql
    assert "RETURNING" in sql


def test_sessions_store_a_hash_renew_after_an_hour_and_end(conn: Connection) -> None:
    uid = user(conn)
    token = accounts.create_session(conn, uid, now=T0)
    row = conn.execute(text("SELECT * FROM sessions")).one()
    assert bytes(row.token_hash) == hashlib.sha256(token.encode()).digest()
    assert row.expires_at == T0 + dt.timedelta(days=30) and row.kind == "web"

    soon = T0 + dt.timedelta(minutes=59)
    seen = accounts.resolve_session(conn, token, now=soon)
    assert seen and seen.email == EMAIL and not seen.renewed
    assert conn.execute(text("SELECT last_seen_at FROM sessions")).scalar_one() == T0

    later = T0 + dt.timedelta(hours=1, seconds=1)
    renewed = accounts.resolve_session(conn, token, now=later)
    assert renewed and renewed.renewed
    stored = conn.execute(text("SELECT last_seen_at, expires_at FROM sessions")).one()
    assert stored == (later, later + dt.timedelta(days=30))

    accounts.end_session(conn, "unknown")
    accounts.end_session(conn, token)
    assert accounts.resolve_session(conn, token, now=later) is None


def test_a_session_ends_at_expiry_and_for_a_waitlisted_or_deleted_user(conn: Connection) -> None:
    uid = user(conn)
    token = accounts.create_session(conn, uid, now=T0)
    assert accounts.resolve_session(conn, token, now=T0 + dt.timedelta(days=30, seconds=1)) is None
    for status in ("waitlisted", "deleted"):
        conn.execute(text("UPDATE users SET status = :s"), {"s": status})
        assert accounts.resolve_session(conn, token, now=T0) is None
    # EAR-55: an invited user counts only while the invite is live (invited_at is set by inviting).
    conn.execute(text("UPDATE users SET status = 'invited', invited_at = :t"), {"t": T0})
    assert accounts.resolve_session(conn, token, now=T0) is not None


def test_allow_counts_per_key_inside_the_window(conn: Connection) -> None:
    hour = dt.timedelta(hours=1)
    args = {"limit": 2, "window": hour}
    assert [accounts.allow(conn, "s", "k", now=T0, **args) for _ in range(3)] == [True, True, False]
    assert accounts.allow(conn, "s", "other", now=T0, **args)
    assert accounts.allow(conn, "s", "k", now=T0 + hour, **args)
    # the old events of every key in the scope were deleted, "other" too (spec: per scope)
    assert count(conn, "rate_events") == 1


# ── Routes ──────────────────────────────────────────────────────────────────


def test_signin_mails_one_link_and_stores_only_its_hash(site: Site, conn: Connection) -> None:
    user(conn)
    r = site.client.post("/signin", data={"email": "  Ada@Example.TEST "})
    assert r.status_code == 200
    assert len(site.mail.sent) == 1
    to, subject, body = site.mail.sent[0]
    assert (to, subject) == (EMAIL, "Your Earbrief sign-in link")
    match = LINK.search(body)
    assert match and f"{BASE}/signin/confirm?t={match.group(1)}" in body
    assert "once" in body and "15 minutes" in body
    token = match.group(1)
    stored = conn.execute(text("SELECT token_hash FROM signin_links")).scalar_one()
    assert bytes(stored) == hashlib.sha256(token.encode()).digest()
    assert token.encode() != bytes(stored)


def test_unknown_waitlisted_and_deleted_get_the_same_page_and_no_mail(
    site: Site, conn: Connection
) -> None:
    user(conn)
    user(conn, "w@x.test", "waitlisted")
    user(conn, "d@x.test", "deleted")
    known = site.client.post("/signin", data={"email": EMAIL})
    site.mail.sent.clear()
    for email in ("nobody@x.test", "w@x.test", "d@x.test"):
        r = site.client.post("/signin", data={"email": email})
        assert (r.status_code, r.text) == (known.status_code, known.text)
    assert site.mail.sent == []


def test_an_email_that_does_not_normalize_gets_400(site: Site) -> None:
    r = site.client.post("/signin", data={"email": "not an email"})
    assert r.status_code == 400 and "valid email" in r.text
    assert site.mail.sent == []


def test_get_confirm_does_not_use_the_link(site: Site, conn: Connection) -> None:
    user(conn)
    token = site.request_link()
    page = site.client.get("/signin/confirm", params={"t": token})
    assert page.status_code == 200
    assert f'name="t" value="{token}"' in page.text and 'method="post"' in page.text
    assert count(conn, "sessions") == 0
    r = site.client.post("/signin/confirm", data={"t": token}, follow_redirects=False)
    assert r.status_code == 303


def test_confirm_sets_the_session_cookie_and_redirects_to_account(
    site: Site, conn: Connection
) -> None:
    user(conn)
    token = site.request_link()
    r = site.client.post("/signin/confirm", data={"t": token}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/account"
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("earbrief_session=")
    attrs = {a.strip().lower() for a in cookie.split(";")[1:]}
    assert {"httponly", "secure", "samesite=lax", "path=/", "max-age=2592000"} <= attrs
    assert count(conn, "sessions") == 1


def test_a_used_an_old_and_a_random_token_get_400_and_no_cookie(
    site: Site, conn: Connection, clock: Clock
) -> None:
    user(conn)
    used = site.request_link()
    assert site.client.post("/signin/confirm", data={"t": used}, follow_redirects=False)
    site.client.cookies.clear()
    old = site.request_link()
    clock.now = T0 + dt.timedelta(minutes=15, seconds=1)
    for t in (used, old, "random", ""):
        r = site.client.post("/signin/confirm", data={"t": t}, follow_redirects=False)
        assert r.status_code == 400 and "expired or was already used" in r.text
        assert "set-cookie" not in r.headers
    assert count(conn, "sessions") == 1


def test_account_shows_the_escaped_email_and_404s_without_a_session(
    site: Site, conn: Connection, clock: Clock
) -> None:
    uid = user(conn, "a<b>@x.test")
    assert site.client.get("/account").status_code == 404
    site.client.cookies.set("earbrief_session", "made-up")
    assert site.client.get("/account").status_code == 404
    site.client.cookies.clear()

    cookie = site.sign_in("a<b>@x.test")
    page = site.client.get("/account")
    assert page.status_code == 200
    assert "a&lt;b&gt;@x.test" in page.text and "a<b>@x.test" not in page.text

    assert site.client.post("/signout", follow_redirects=False).headers["location"] == "/"
    site.client.cookies.clear()
    site.client.cookies.set("earbrief_session", cookie)
    assert site.client.get("/account").status_code == 404

    site.client.cookies.clear()
    cookie = site.sign_in("a<b>@x.test")
    clock.now = T0 + dt.timedelta(days=31)
    assert site.client.get("/account").status_code == 404
    clock.now = T0
    assert site.client.get("/account").status_code == 200
    conn.execute(text("UPDATE users SET status = 'deleted' WHERE id = :i"), {"i": uid})
    assert site.client.get("/account").status_code == 404
    assert cookie


def test_account_404_links_to_signin(site: Site) -> None:
    assert 'href="/signin"' in site.client.get("/account").text


def test_a_session_renewed_on_use_gets_its_cookie_set_again(
    site: Site, conn: Connection, clock: Clock
) -> None:
    user(conn)
    site.sign_in()
    clock.now = T0 + dt.timedelta(minutes=30)
    assert "set-cookie" not in site.client.get("/account").headers
    clock.now = T0 + dt.timedelta(hours=2)
    r = site.client.get("/account")
    assert "max-age=2592000" in r.headers["set-cookie"].lower()


def test_the_sixth_signin_for_one_email_in_an_hour_gets_429_and_no_mail(
    site: Site, conn: Connection, clock: Clock
) -> None:
    user(conn)
    for _ in range(5):
        assert site.client.post("/signin", data={"email": EMAIL}).status_code == 200
    assert len(site.mail.sent) == 5
    assert site.client.post("/signin", data={"email": EMAIL}).status_code == 429
    assert len(site.mail.sent) == 5
    clock.now = T0 + dt.timedelta(hours=1)
    assert site.client.post("/signin", data={"email": EMAIL}).status_code == 200
    assert len(site.mail.sent) == 6
    keys = set(conn.execute(text("SELECT key_hash FROM rate_events")).scalars())
    assert keys and not any(EMAIL in k or "testclient" in k for k in keys)


def test_the_21st_signin_from_one_address_gets_429(
    site: Site, conn: Connection, clock: Clock
) -> None:
    for i in range(20):
        assert site.client.post("/signin", data={"email": f"u{i}@x.test"}).status_code == 200
    r = site.client.post("/signin", data={"email": "fresh@x.test"})
    assert r.status_code == 429 and "Try again later" in r.text
    clock.now = T0 + dt.timedelta(hours=1)
    assert site.client.post("/signin", data={"email": "fresh@x.test"}).status_code == 200


class BrokenMailer:
    def send(self, to: str, subject: str, body: str) -> None:
        raise MailError("SMTPException")


def test_a_mail_error_still_gives_the_page_and_logs_the_user_id(
    conn: Connection, tmp_path: Path, clock: Clock, caplog: pytest.LogCaptureFixture
) -> None:
    uid = user(conn)
    mail = FakeMailer()
    site = Site(conn, make_config(tmp_path, BrokenMailer()), mail, clock)  # type: ignore[arg-type]
    known = site.client.post("/signin", data={"email": "nobody@x.test"})
    with caplog.at_level(logging.INFO):
        r = site.client.post("/signin", data={"email": EMAIL})
    assert (r.status_code, r.text) == (known.status_code, known.text)
    logged = [m for m in (rec.getMessage() for rec in caplog.records) if "not sent" in m]
    assert logged and f"user {uid}" in logged[0] and EMAIL not in logged[0]


# ── Sign-in off ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("missing", ["mailer", "listen_salt", "public_base_url"])
def test_with_a_setting_unset_signin_is_not_open_and_the_other_routes_404(
    conn: Connection, tmp_path: Path, clock: Clock, missing: str
) -> None:
    user(conn)
    mail = FakeMailer()
    config = make_config(tmp_path, mail, **{missing: None})
    assert not config.signin_on
    site = Site(conn, config, mail, clock)
    page = site.client.get("/signin")
    assert page.status_code == 200 and "not open yet" in page.text
    assert site.client.post("/signin", data={"email": EMAIL}).status_code == 404
    assert site.client.get("/signin/confirm", params={"t": "x"}).status_code == 404
    assert site.client.post("/signin/confirm", data={"t": "x"}).status_code == 404
    assert site.client.post("/signout").status_code == 404
    assert site.client.get("/account").status_code == 404
    assert mail.sent == [] and count(conn, "rate_events") == 0


def test_from_env_leaves_the_web_config_without_a_mailer(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD", "MAIL_FROM", "SMTP_PORT"):
        monkeypatch.delenv(name, raising=False)
    config = WebConfig.from_env()
    assert config.mailer is None and not config.signin_on


def test_a_session_cookie_alone_opens_none_of_the_token_routes(
    site: Site, conn: Connection
) -> None:
    user(conn)
    site.sign_in()
    assert site.client.get("/account").status_code == 200
    for method, path in [
        ("get", "/feed.xml"),
        ("get", "/audio/1.mp3"),
        ("get", "/chapters/1.json"),
        ("get", "/admin"),
        ("get", "/admin/metrics"),
        ("get", "/setup"),
        ("post", "/setup"),
    ]:
        assert getattr(site.client, method)(path).status_code == 404, path


def test_no_log_record_in_a_signin_flow_holds_the_email_token_or_hash(
    site: Site, conn: Connection, caplog: pytest.LogCaptureFixture
) -> None:
    user(conn)
    media.install_log_redaction()
    # httpx's own client-side "HTTP Request" lines are the test client talking, not the app.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    with caplog.at_level(logging.DEBUG):
        token = site.request_link()
        site.client.get("/signin/confirm", params={"t": token})
        # What uvicorn would log for the confirm page, through the real filter.
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d',
            "203.0.113.7:5000",
            "GET",
            f"/signin/confirm?t={token}",
            "1.1",
            200,
        )
        site.client.post("/signin/confirm", data={"t": token})
        site.client.get("/account")
        site.client.post("/signout")
    digest = hashlib.sha256(token.encode()).hexdigest()
    text_logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "signin/confirm" in text_logged  # the access line was captured, redacted
    for secret in (EMAIL, token, digest, "203.0.113.7"):
        assert secret not in text_logged


# ── Mailer ──────────────────────────────────────────────────────────────────


class FakeSmtp:
    instances: ClassVar[list[FakeSmtp]] = []
    fail_on: str | None = None

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.args, self.calls = (host, port, timeout), []
        FakeSmtp.instances.append(self)

    def __enter__(self) -> FakeSmtp:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def _call(self, name: str, *args: object) -> None:
        self.calls.append((name, *args))
        if self.fail_on == name:
            import smtplib

            raise smtplib.SMTPException(f"boom for {EMAIL}")

    def starttls(self) -> None:
        self._call("starttls")

    def login(self, user_: str, password: str) -> None:
        self._call("login", user_, password)

    def send_message(self, message: object) -> None:
        self._call("send_message", message)


@pytest.fixture
def smtp(monkeypatch: pytest.MonkeyPatch) -> type[FakeSmtp]:
    FakeSmtp.instances, FakeSmtp.fail_on = [], None
    monkeypatch.setattr("smtplib.SMTP", FakeSmtp)
    return FakeSmtp


def test_smtp_mailer_starts_tls_logs_in_and_sends(smtp: type[FakeSmtp]) -> None:
    SmtpMailer("smtp.test", 587, "u", "p", "Earbrief <hi@e.test>").send(EMAIL, "Subj", "Body")
    (conn,) = smtp.instances
    assert conn.args == ("smtp.test", 587, 10)
    names = [c[0] for c in conn.calls]
    assert names == ["starttls", "login", "send_message"]
    assert conn.calls[1][1:] == ("u", "p")
    message = conn.calls[2][1]
    assert (message["To"], message["From"], message["Subject"]) == (
        EMAIL,
        "Earbrief <hi@e.test>",
        "Subj",
    )
    assert message.get_content().strip() == "Body"


@pytest.mark.parametrize("step", ["starttls", "login", "send_message"])
def test_smtp_mailer_wraps_failures_without_the_server_text(
    smtp: type[FakeSmtp], step: str
) -> None:
    smtp.fail_on = step
    with pytest.raises(MailError) as info:
        SmtpMailer("h", 587, "u", "p", "f@e.test").send(EMAIL, "s", "b")
    assert EMAIL not in str(info.value)


def test_fake_mailer_records_and_sends_nothing() -> None:
    fake = FakeMailer()
    fake.send("a@x.test", "s", "b")
    assert fake.sent == [("a@x.test", "s", "b")]


def test_from_env_needs_all_four_settings_and_defaults_the_port(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    full = {
        "SMTP_HOST": "smtp.test",
        "SMTP_USERNAME": "u",
        "SMTP_PASSWORD": "p",
        "MAIL_FROM": "f@e.test",
    }
    for name in [*full, "SMTP_PORT"]:
        monkeypatch.delenv(name, raising=False)
    assert mailer.from_env() is None
    for omitted in full:
        for name, value in full.items():
            monkeypatch.setenv(name, value)
        monkeypatch.delenv(omitted)
        assert mailer.from_env() is None, omitted
    for name, value in full.items():
        monkeypatch.setenv(name, value)
    built = mailer.from_env()
    assert isinstance(built, SmtpMailer) and built.port == 587
    monkeypatch.setenv("SMTP_PORT", "2587")
    built = mailer.from_env()
    assert isinstance(built, SmtpMailer) and built.port == 2587


# ── Fix round 2: mail after commit, hidden parameters, per-scope cleanup ──


def test_the_link_is_mailed_after_the_commit(
    conn: Connection, tmp_path: Path, clock: Clock
) -> None:
    user(conn)
    events: list[str] = []

    class Recording(FakeMailer):
        def send(self, to: str, subject: str, body: str) -> None:
            events.append("send")
            super().send(to, subject, body)

    def tx() -> Iterator[Connection]:
        yield conn
        events.append("commit")

    mail = Recording()
    site = Site(conn, make_config(tmp_path, mail), mail, clock)
    site.client.app.dependency_overrides[get_tx] = tx  # type: ignore[attr-defined]
    assert site.client.post("/signin", data={"email": EMAIL}).status_code == 200
    assert events == ["commit", "send"]


def test_the_web_engine_hides_statement_parameters(tmp_path: Path) -> None:
    app = create_app(make_config(tmp_path, FakeMailer()))
    assert app.state.engine.hide_parameters is True


def test_the_admin_engine_hides_statement_parameters(monkeypatch: pytest.MonkeyPatch) -> None:
    from earbrief import admin

    seen: dict[str, object] = {}

    def fake(url: object, **kw: object) -> None:
        seen.update(kw)
        raise RuntimeError("stop before connecting")

    monkeypatch.setattr(admin, "create_engine", fake)
    with pytest.raises(RuntimeError), admin._database():
        pass
    assert seen["hide_parameters"] is True


def test_allow_deletes_expired_events_for_every_key_in_its_scope(conn: Connection) -> None:
    window = dt.timedelta(hours=1)
    accounts.allow(conn, "s", "old-key", limit=5, window=window, now=T0)
    accounts.allow(conn, "other", "old-key", limit=5, window=window, now=T0)
    later = T0 + dt.timedelta(hours=2)
    accounts.allow(conn, "s", "new-key", limit=5, window=window, now=later)
    rows = conn.execute(text("SELECT scope, key_hash FROM rate_events ORDER BY 1, 2")).all()
    assert [tuple(r) for r in rows] == [("other", "old-key"), ("s", "new-key")]
