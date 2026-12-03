"""EAR-55: the waitlist, invites and the active-listener cap (docs/specs/waitlist.md).

Covers: migration 0023 and that the morning run skips unstarted listeners; joining (topics kept
only when enabled and not beta, the same page for every email, no mail, rate limits, a bad
email); sign-in off (404s, no section, no link); the cap and invite order; the invite mail and
its stored link; activation by an invite link or a sign-in link, once; lapse at 14 days, with
injected time; two connections inviting at once; the admin section and `POST /admin/invite`;
`MAX_ACTIVE_LISTENERS`; and that no log line holds an email, token or hash.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import logging
import re
import threading
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, Engine, text

from earbrief import accounts
from earbrief.listeners import PRIMARY, all_listeners, create
from earbrief.llm import OfflineLLMClient, TokenBudget
from earbrief.mailer import FakeMailer
from earbrief.run import RESPONDERS
from earbrief.tts import CharacterBudget, FakeTTSClient
from earbrief.web.app import WebConfig
from earbrief.worker import PipelineConfig, run_pipeline
from test_accounts import (
    EMAIL,
    LINK,
    SALT,
    T0,
    Clock,
    Site,
    count,
    make_config,
)
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_run import SOURCE, Checkpoints, Feed, rss
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_script import DAY

ROOT = Path(__file__).resolve().parent.parent
ADMIN = "adm-" + "x" * 40
DAY14 = dt.timedelta(days=14)


def at(minutes: int = 0) -> dt.datetime:
    return T0 + dt.timedelta(minutes=minutes)


def make_site(conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock, **over) -> Site:  # type: ignore[no-untyped-def]
    return Site(conn, make_config(tmp_path, mail, **over), mail, clock)


@pytest.fixture
def site(conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock) -> Site:
    seed_topics(conn)
    return make_site(conn, tmp_path, mail, clock)


def seed_topics(conn: Connection) -> None:
    conn.execute(text("DELETE FROM topics"))
    for position, (key, name, beta, enabled) in enumerate(
        [
            ("world", "World news", False, True),
            ("tech", "Technology", False, True),
            ("ai", "Artificial intelligence", False, True),
            ("health", "Health", True, True),
            ("old", "Old topic", False, False),
        ]
    ):
        conn.execute(
            text("""
                INSERT INTO topics (key, name, description, beta, position, enabled)
                VALUES (:k, :n, 'd', :b, :p, :e)
            """),
            {"k": key, "n": name, "b": beta, "p": position, "e": enabled},
        )


def waitlisted(conn: Connection, email: str, minutes: int = 0, topics: list[str] | None = None):
    accounts.join_waitlist(conn, email, topics or [], now=at(minutes))
    return conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).scalar_one()


def test_waitlist_is_bounded_but_counted_in_full(conn: Connection) -> None:
    waitlisted(conn, "c@x.test", 3)
    waitlisted(conn, "a@x.test", 1)
    waitlisted(conn, "b@x.test", 2)
    first = accounts.waitlist(conn, now=at(10), limit=2)
    assert [e.email for e in first] == ["a@x.test", "b@x.test"]
    assert accounts.waitlist_count(conn, now=at(10)) == 3


def active_with_listener(conn: Connection, email: str, name: str) -> int:
    listener = create(conn, name)
    return accounts.add_user(conn, email, status="active", listener_id=listener.id, now=T0)


def row(conn: Connection, email: str):  # type: ignore[no-untyped-def]
    return conn.execute(text("SELECT * FROM users WHERE email = :e"), {"e": email}).one()


# ── Migration 0023 and the morning run ──────────────────────────────────────


def test_migration_0023_starts_every_existing_listener_and_downgrades(conn: Connection) -> None:
    spec = importlib.util.spec_from_file_location(
        "migration_0023", ROOT / "migrations/versions/0023_listener_start.py"
    )
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    create(conn, "friend")
    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        has = conn.execute(
            text("""SELECT count(*) FROM information_schema.columns
                    WHERE table_name = 'listeners' AND column_name = 'started_at'""")
        ).scalar_one()
        assert has == 0
        migration.upgrade()
    unstarted = conn.execute(
        text("SELECT count(*) FROM listeners WHERE started_at IS NULL")
    ).scalar_one()
    assert unstarted == 0
    assert PRIMARY in [x.id for x in all_listeners(conn)]


def test_a_listener_made_by_create_is_started_and_one_with_null_is_skipped(
    conn: Connection,
) -> None:
    started = create(conn, "started")
    skipped = create(conn, "skipped")
    conn.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :i"), {"i": skipped.id})
    ids = [x.id for x in all_listeners(conn)]
    assert started.id in ids and skipped.id not in ids and PRIMARY in ids


@pytest.mark.anyio
async def test_the_morning_run_makes_no_episode_for_an_unstarted_listener(
    conn: Connection, config: PipelineConfig
) -> None:
    unstarted = create(conn, "listener-unstarted").id
    conn.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :i"), {"i": unstarted})
    feed = Feed(rss(6))
    checkpoints = Checkpoints(conn)
    llm = OfflineLLMClient(RESPONDERS)
    async with feed.client() as http:
        # The run's own loop: one pipeline per listener all_listeners returns.
        for n, listener in enumerate(all_listeners(conn)):
            await run_pipeline(
                conn,
                episode_date=DAY,
                llm=llm,
                tts_client=FakeTTSClient(),
                http=http,
                sources=[SOURCE],
                config=config,
                tokens=TokenBudget(limit=10_000_000),
                characters=CharacterBudget(limit=10_000_000),
                checkpoint=checkpoints,
                listener_id=listener.id,
                shared=n == 0,
            )
    made = conn.execute(
        text("SELECT listener_id, status FROM episodes WHERE episode_date = :d"), {"d": DAY}
    ).all()
    assert [(r.listener_id, r.status) for r in made] == [(PRIMARY, "published")]


# ── Joining ─────────────────────────────────────────────────────────────────


def test_joining_keeps_only_enabled_non_beta_topics_once_in_catalog_order(
    site: Site, conn: Connection
) -> None:
    r = site.client.post(
        "/waitlist",
        data={"email": "New@X.test", "topics": ["ai", "world", "nope", "health", "old", "ai"]},
    )
    assert r.status_code == 200
    u = row(conn, "new@x.test")
    assert u.status == "waitlisted" and u.requested_topics == ["world", "ai"]
    assert u.created_at == T0


def test_the_form_offers_enabled_non_beta_topics_by_name(site: Site) -> None:
    page = site.client.get("/waitlist").text
    for name in ("World news", "Technology", "Artificial intelligence"):
        assert name in page
    assert "Health" not in page and "Old topic" not in page


@pytest.mark.parametrize("status", ["waitlisted", "invited", "active", "deleted"])
def test_joining_gives_the_same_page_and_changes_nothing_for_an_existing_email(
    site: Site, conn: Connection, status: str
) -> None:
    fresh = site.client.post("/waitlist", data={"email": "fresh@x.test", "topics": ["tech"]})
    accounts.add_user(conn, "old@x.test", status=status, now=at(-60))
    before = row(conn, "old@x.test")
    r = site.client.post("/waitlist", data={"email": "old@x.test", "topics": ["world"]})
    assert (r.status_code, r.text) == (fresh.status_code, fresh.text)
    assert row(conn, "old@x.test") == before
    assert site.mail.sent == []


def test_joining_twice_keeps_the_first_topics(site: Site, conn: Connection) -> None:
    site.client.post("/waitlist", data={"email": "a@x.test", "topics": ["tech"]})
    site.client.post("/waitlist", data={"email": "a@x.test", "topics": ["world"]})
    assert row(conn, "a@x.test").requested_topics == ["tech"]
    assert count(conn, "users") == 1


def test_the_fourth_join_for_one_email_in_an_hour_is_429(site: Site, conn: Connection) -> None:
    codes = [
        site.client.post("/waitlist", data={"email": "a@x.test"}).status_code for _ in range(4)
    ]
    assert codes == [200, 200, 200, 429]
    site.clock.now = T0 + dt.timedelta(hours=1, seconds=1)
    assert site.client.post("/waitlist", data={"email": "a@x.test"}).status_code == 200


def test_the_21st_join_from_one_address_is_429(site: Site) -> None:
    codes = [
        site.client.post("/waitlist", data={"email": f"p{i}@x.test"}).status_code for i in range(21)
    ]
    assert codes[:20] == [200] * 20 and codes[20] == 429


def test_a_bad_email_gets_400_and_adds_no_user(site: Site, conn: Connection) -> None:
    r = site.client.post("/waitlist", data={"email": "not an email"})
    assert r.status_code == 400 and "valid email" in r.text
    assert count(conn, "users") == 0


def test_waitlist_rate_events_hold_no_raw_email(site: Site, conn: Connection) -> None:
    site.client.post("/waitlist", data={"email": "a@x.test"})
    keys = conn.execute(text("SELECT key_hash FROM rate_events")).scalars().all()
    assert len(keys) == 2 and all("a@x.test" not in k for k in keys)


# ── Sign-in off (EI-11) ─────────────────────────────────────────────────────


@pytest.fixture
def off(conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock) -> Site:
    return make_site(conn, tmp_path, mail, clock, mailer=None)


def test_with_sign_in_off_there_is_no_waitlist_no_invite_and_no_link(
    off: Site, conn: Connection
) -> None:
    assert off.client.get("/waitlist").status_code == 404
    assert off.client.post("/waitlist", data={"email": "a@x.test"}).status_code == 404
    assert off.client.post("/admin/invite", params={"t": ADMIN}, data={"n": "1"}).status_code == 404
    page = off.client.get("/admin", params={"t": ADMIN})
    assert page.status_code == 200 and "Waitlist" not in page.text
    assert "/waitlist" not in off.client.get("/").text
    assert count(conn, "users") == 0


def test_with_sign_in_on_the_index_has_the_inline_waitlist_form(site: Site) -> None:
    # EAR-61: the link became an inline form that posts to /waitlist.
    assert 'action="/waitlist"' in site.client.get("/").text


def test_the_inline_home_form_posts_to_the_waitlist_like_its_own_page(
    site: Site, conn: Connection
) -> None:
    # EAR-61: the fields the home page's form carries, posted to /waitlist, behave as the
    # waitlist page's form does (a waitlisted row and the same confirmation page).
    form = re.search(r'<form[^>]*action="/waitlist".*?</form>', site.client.get("/").text, re.S)
    assert form
    names = re.findall(r'<input[^>]*name="([^"]+)"', form.group(0))
    assert names == ["email"]
    fields = {name: "inline@x.test" for name in names}
    inline = site.client.post("/waitlist", data=fields)
    full = site.client.post("/waitlist", data={"email": "page@x.test"})
    assert inline.status_code == full.status_code == 200
    assert inline.text == full.text
    assert row(conn, "inline@x.test").status == "waitlisted"
    assert site.client.post("/waitlist", data={"email": "nope"}).status_code == 400


# ── The cap and invite order ────────────────────────────────────────────────


def test_inviting_never_passes_the_cap_and_a_second_invite_says_so(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    seed_topics(conn)
    active_with_listener(conn, "active@x.test", "friend-one")
    # Not counted: an admin with no listener, and a listener nobody signs in as.
    accounts.add_user(conn, "boss@x.test", status="active", is_admin=True, now=T0)
    for i in range(3):
        waitlisted(conn, f"w{i}@x.test", i)
    s = make_site(conn, tmp_path, mail, clock, max_active_listeners=2)
    first = s.client.post(
        "/admin/invite", params={"t": ADMIN}, data={"n": "5"}, follow_redirects=False
    )
    assert first.status_code == 303
    assert "invited=1" in first.headers["location"] and "capped=1" in first.headers["location"]
    assert [m[0] for m in mail.sent] == ["w0@x.test"]
    page = s.client.get(first.headers["location"]).text
    assert "Invited 1; the cap stopped the rest" in page
    assert "2 of 2 places taken: 1 active, 1 invited, 0 free" in page
    second = s.client.post(
        "/admin/invite", params={"t": ADMIN}, data={"n": "1"}, follow_redirects=False
    )
    assert "invited=0" in second.headers["location"] and "capped=1" in second.headers["location"]
    assert len(mail.sent) == 1
    assert "Invited 0; the cap stopped the rest" in s.client.get(second.headers["location"]).text


def test_a_cap_of_zero_invites_no_one_and_a_spare_slot_is_not_negative(conn: Connection) -> None:
    waitlisted(conn, "a@x.test")
    assert accounts.invite_next(conn, 5, cap=0, now=T0) == []
    active_with_listener(conn, "x@x.test", "one")
    active_with_listener(conn, "y@x.test", "two")
    assert accounts.slots(conn, cap=1, now=T0).free == 0


def test_never_invited_come_first_oldest_first_then_the_lapsed(conn: Connection) -> None:
    old = waitlisted(conn, "old@x.test", 0)
    mid = waitlisted(conn, "mid@x.test", 5)
    new = waitlisted(conn, "new@x.test", 10)
    first = accounts.invite_next(conn, 1, cap=10, now=at(20))
    assert [i.user_id for i in first] == [old]
    later = at(20) + DAY14 + dt.timedelta(seconds=1)
    rest = accounts.invite_next(conn, 3, cap=10, now=later)
    # old lapsed, so it goes behind the never-invited mid and new.
    assert [i.user_id for i in rest] == [mid, new, old]


def test_invite_next_with_n_below_one_does_nothing(conn: Connection) -> None:
    waitlisted(conn, "a@x.test")
    assert accounts.invite_next(conn, 0, cap=10, now=T0) == []
    assert row(conn, "a@x.test").status == "waitlisted"


# ── The invite mail and its link ────────────────────────────────────────────


def test_each_invited_user_gets_one_mail_after_the_commit_with_a_working_link(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    waitlisted(conn, "a@x.test", 0)
    waitlisted(conn, "b@x.test", 1)
    s = make_site(conn, tmp_path, mail, clock)
    r = s.client.post("/admin/invite", params={"t": ADMIN}, data={"n": "2"}, follow_redirects=False)
    assert r.status_code == 303
    assert [(m[0], m[1]) for m in mail.sent] == [
        ("a@x.test", "Your Earbrief invite"),
        ("b@x.test", "Your Earbrief invite"),
    ]
    body = mail.sent[0][2]
    assert "14 days" in body
    token = LINK.search(body).group(1)  # type: ignore[union-attr]
    link = conn.execute(
        text("SELECT * FROM signin_links l JOIN users u ON u.id = l.user_id WHERE u.email = :e"),
        {"e": "a@x.test"},
    ).one()
    assert (link.purpose, link.expires_at) == ("invite", T0 + DAY14)
    assert bytes(link.token_hash) == hashlib.sha256(token.encode()).digest()
    assert token.encode() not in bytes(link.token_hash)
    assert row(conn, "a@x.test").invited_at == T0
    done = s.client.post("/signin/confirm", data={"t": token}, follow_redirects=False)
    assert done.status_code == 303


def test_a_failed_invite_mail_leaves_the_invite_standing(
    conn: Connection, tmp_path: Path, clock: Clock, caplog: pytest.LogCaptureFixture
) -> None:
    from earbrief.mailer import MailError

    class Broken:
        def send(self, to: str, subject: str, body: str) -> None:
            raise MailError("down")

    waitlisted(conn, "a@x.test")
    s = make_site(conn, tmp_path, Broken(), clock)  # type: ignore[arg-type]
    caplog.set_level(logging.DEBUG)
    r = s.client.post("/admin/invite", params={"t": ADMIN}, data={"n": "1"}, follow_redirects=False)
    assert r.status_code == 303 and row(conn, "a@x.test").status == "invited"
    assert "a@x.test" not in caplog.text


# ── Activation ──────────────────────────────────────────────────────────────


def invite_one(conn: Connection, email: str = EMAIL, minutes: int = 0) -> str:
    waitlisted(conn, email, minutes)
    [invite] = accounts.invite_next(conn, 1, cap=10, now=T0)
    return invite.token


def test_using_the_invite_link_activates_with_an_unstarted_listener_and_a_session(
    site: Site, conn: Connection
) -> None:
    token = invite_one(conn)
    r = site.client.post("/signin/confirm", data={"t": token}, follow_redirects=False)
    assert r.status_code == 303 and "earbrief_session" in r.cookies
    u = row(conn, EMAIL)
    assert u.status == "active" and u.activated_at == T0 and u.listener_id
    listener = conn.execute(
        text("SELECT * FROM listeners WHERE id = :i"), {"i": u.listener_id}
    ).one()
    assert listener.name == f"listener-{u.listener_id}" and listener.started_at is None
    profile = conn.execute(
        text("SELECT count(*) FROM profile WHERE listener_id = :i"), {"i": u.listener_id}
    ).scalar_one()
    assert profile == 1
    assert site.client.get("/account").status_code == 200
    assert u.listener_id not in [x.id for x in all_listeners(conn)]


def test_a_signin_link_activates_an_invited_user_and_a_second_link_makes_no_second_listener(
    site: Site, conn: Connection
) -> None:
    invite_one(conn)
    site.sign_in()  # /signin works for an invited user with a live invite
    u = row(conn, EMAIL)
    assert u.status == "active" and u.listener_id
    before = count(conn, "listeners")
    site.sign_in()
    assert count(conn, "listeners") == before
    assert row(conn, EMAIL).listener_id == u.listener_id


def test_the_invite_link_after_a_signin_activation_is_not_a_second_activation(
    site: Site, conn: Connection
) -> None:
    token = invite_one(conn)
    site.sign_in()
    before = count(conn, "listeners")
    assert site.client.post("/signin/confirm", data={"t": token}).status_code in (200, 303)
    assert count(conn, "listeners") == before


def test_activation_ignores_the_cap(conn: Connection) -> None:
    token = invite_one(conn)
    active_with_listener(conn, "other@x.test", "other")
    assert accounts.consume_link(conn, token, now=T0) is not None
    assert row(conn, EMAIL).status == "active"


# ── Lapse ───────────────────────────────────────────────────────────────────


def test_an_invite_lapses_after_14_days_and_one_second(site: Site, conn: Connection) -> None:
    token = invite_one(conn)
    site.clock.now = T0 + DAY14 + dt.timedelta(seconds=1)
    r = site.client.post("/signin/confirm", data={"t": token})
    assert r.status_code == 400
    site.client.post("/signin", data={"email": EMAIL})
    assert site.mail.sent == []
    assert accounts.slots(conn, cap=10, now=site.clock.now).invited == 0
    assert accounts.lapse_invites(conn, now=site.clock.now) == 1
    u = row(conn, EMAIL)
    assert u.status == "waitlisted" and u.invited_at == T0
    assert u.listener_id is None


def test_an_invite_still_works_at_13_days_23_hours(site: Site, conn: Connection) -> None:
    token = invite_one(conn)
    site.clock.now = T0 + dt.timedelta(days=13, hours=23)
    assert site.client.post("/signin/confirm", data={"t": token}).status_code in (200, 303)
    assert row(conn, EMAIL).status == "active"


def test_a_lapsed_session_is_not_accepted(conn: Connection) -> None:
    uid = invite_one(conn) and row(conn, EMAIL).id
    session = accounts.create_session(conn, uid, now=T0)
    assert accounts.resolve_session(conn, session, now=at(5)) is not None
    assert accounts.resolve_session(conn, session, now=T0 + DAY14 + dt.timedelta(seconds=1)) is None


def test_a_freed_slot_can_be_invited_again(conn: Connection) -> None:
    waitlisted(conn, "a@x.test", 0)
    waitlisted(conn, "b@x.test", 1)
    [first] = accounts.invite_next(conn, 5, cap=1, now=T0)
    assert accounts.invite_next(conn, 1, cap=1, now=at(1)) == []
    later = T0 + DAY14 + dt.timedelta(seconds=1)
    [second] = accounts.invite_next(conn, 5, cap=1, now=later)
    assert second.email == "b@x.test" and first.email == "a@x.test"


# ── Two connections at once ─────────────────────────────────────────────────


def test_two_invite_next_calls_at_once_never_pass_the_cap(engine: Engine) -> None:
    emails = [f"race{i}-ear55@x.test" for i in range(3)]
    with engine.begin() as setup:
        taken = accounts.slots(setup, cap=0, now=T0)
        cap = taken.active + taken.invited + 1
        for i, e in enumerate(emails):
            accounts.join_waitlist(setup, e, [], now=at(-1000 + i))
    results: list[list[accounts.Invite]] = []
    try:
        first = engine.connect()
        tx = first.begin()
        results.append(accounts.invite_next(first, 5, cap=cap, now=T0))

        def second() -> None:
            with engine.begin() as other:
                results.append(accounts.invite_next(other, 5, cap=cap, now=T0))

        thread = threading.Thread(target=second)
        thread.start()
        thread.join(timeout=1)
        assert thread.is_alive()  # waiting on the advisory lock
        tx.commit()
        first.close()
        thread.join(timeout=10)
        assert not thread.is_alive()
        assert [len(r) for r in results] == [1, 0]
        with engine.connect() as check:
            assert accounts.slots(check, cap=cap, now=T0).free == 0
    finally:
        with engine.begin() as clean:
            clean.execute(
                text(
                    "DELETE FROM signin_links WHERE user_id IN "
                    "(SELECT id FROM users WHERE email = ANY(:e))"
                ),
                {"e": emails},
            )
            clean.execute(text("DELETE FROM users WHERE email = ANY(:e)"), {"e": emails})


# ── The admin section ───────────────────────────────────────────────────────


def test_admin_shows_slots_demand_and_an_escaped_waitlist(site: Site, conn: Connection) -> None:
    waitlisted(conn, "a@x.test", 0, ["tech", "world"])
    waitlisted(conn, "b@x.test", 1, ["tech"])
    waitlisted(conn, "<b>evil</b>@x.test", 2, [])
    page = site.client.get("/admin", params={"t": ADMIN}).text
    assert "0 of 10 places taken: 0 active, 0 invited, 10 free" in page
    assert page.index("Technology: 2") < page.index("World news: 1")
    assert "<b>evil</b>" not in page and "&lt;b&gt;evil&lt;/b&gt;@x.test" in page
    assert "World news, Technology" in page
    assert f"/admin/invite?t={ADMIN}" in page


def test_topic_demand_counts_a_lapsed_invite_only_when_given_now(conn: Connection) -> None:
    seed_topics(conn)
    waitlisted(conn, "a@x.test", 0, ["tech"])
    waitlisted(conn, "b@x.test", 1, ["tech", "ai"])
    accounts.invite_next(conn, 1, cap=10, now=T0)  # invites a
    later = T0 + DAY14 + dt.timedelta(seconds=1)
    assert accounts.topic_demand(conn) == [
        ("tech", "Technology", 1),
        ("ai", "Artificial intelligence", 1),
    ]
    assert accounts.topic_demand(conn, now=later)[0] == ("tech", "Technology", 2)


def test_admin_marks_a_lapsed_invite_as_invited_before(site: Site, conn: Connection) -> None:
    invite_one(conn)
    site.clock.now = T0 + DAY14 + dt.timedelta(seconds=1)
    page = site.client.get("/admin", params={"t": ADMIN}).text
    assert EMAIL in page and "invited before" in page
    # Reads only: the page works from the computed rule, and lapse_invites still has the row.
    assert row(conn, EMAIL).status == "invited"
    assert accounts.lapse_invites(conn, now=site.clock.now) == 1


@pytest.mark.parametrize("n", ["0", "101", "x", "", "-1", "1.5"])
def test_invite_with_a_bad_n_is_400_and_invites_no_one(
    site: Site, conn: Connection, n: str
) -> None:
    waitlisted(conn, "a@x.test")
    r = site.client.post("/admin/invite", params={"t": ADMIN}, data={"n": n})
    assert r.status_code == 400
    assert row(conn, "a@x.test").status == "waitlisted" and site.mail.sent == []


@pytest.mark.parametrize("params", [{"t": "wrong"}, {}])
def test_invite_needs_the_admin_token(site: Site, conn: Connection, params: dict) -> None:
    waitlisted(conn, "a@x.test")
    assert site.client.post("/admin/invite", params=params, data={"n": "1"}).status_code == 404
    assert row(conn, "a@x.test").status == "waitlisted"
    assert site.client.get("/admin", params=params).status_code == 404


def test_a_session_cookie_does_not_open_the_invite_route(site: Site, conn: Connection) -> None:
    accounts.add_user(conn, EMAIL, status="active", is_admin=True, now=T0)
    site.sign_in()
    r = site.client.post("/admin/invite", data={"n": "1"})
    assert r.status_code == 404


# ── MAX_ACTIVE_LISTENERS ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected", "warns"),
    [
        (None, 10, False),
        ("", 10, False),
        ("3", 3, False),
        ("0", 0, False),
        ("-1", 10, True),
        ("lots", 10, True),
        ("2.5", 10, True),
    ],
)
def test_max_active_listeners_from_env(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    raw: str | None,
    expected: int,
    warns: bool,
) -> None:
    monkeypatch.delenv("MAX_ACTIVE_LISTENERS", raising=False)
    if raw is not None:
        monkeypatch.setenv("MAX_ACTIVE_LISTENERS", raw)
    with caplog.at_level(logging.WARNING):
        assert WebConfig.from_env().max_active_listeners == expected
    assert ("MAX_ACTIVE_LISTENERS" in caplog.text) is warns


def test_a_cap_of_zero_through_the_route_invites_no_one(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    waitlisted(conn, "a@x.test")
    s = make_site(conn, tmp_path, mail, clock, max_active_listeners=0)
    r = s.client.post("/admin/invite", params={"t": ADMIN}, data={"n": "3"}, follow_redirects=False)
    assert "invited=0" in r.headers["location"] and mail.sent == []


# ── Logs ────────────────────────────────────────────────────────────────────


def test_no_log_line_holds_an_email_token_or_hash_through_join_invite_and_activation(
    site: Site, conn: Connection, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    site.client.post("/waitlist", data={"email": "secret-person@x.test", "topics": ["tech"]})
    site.client.post("/admin/invite", params={"t": ADMIN}, data={"n": "1"})
    token = LINK.search(site.mail.sent[-1][2]).group(1)  # type: ignore[union-attr]
    site.client.post("/signin/confirm", data={"t": token})
    hashes = [
        hashlib.sha256(token.encode()).hexdigest(),
        hashlib.sha256(token.encode()).digest().hex(),
    ]
    assert row(conn, "secret-person@x.test").status == "active"
    text_all = caplog.text
    assert "secret-person" not in text_all and token not in text_all and SALT not in text_all
    assert all(h not in text_all for h in hashes)
    assert re.search(r"[0-9a-f]{64}", text_all) is None
