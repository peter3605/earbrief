"""EAR-B56: what we say about when an episode arrives (``docs/specs/delivery-words.md``).

Covers: the sentences for both flag values and their tie to the schedule's constants; the flag read
by ``WebConfig`` through the worker's ``DeliveryConfig``; every page and reply that says when, for
listeners in Los Angeles, London and Tokyo (sign-up step 1 with jobs on and off and re-rendered
with an error, Your mix, the subscribe page, Today, the polling route, the API's first-episode and
``/me``, ``/how-it-works``); a date with UK and US clocks out of step; the select's label and hint;
and that no template, web, jobs or mail module but ``delivery_words.py`` writes a delivery time.
"""

from __future__ import annotations

import ast
import datetime as dt
import html as html_lib
import inspect
import re
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from earbrief import accounts, delivery, delivery_words
from earbrief.mailer import FakeMailer
from earbrief.web.app import SESSION_COOKIE, WebConfig
from test_account_pages import build as build_account
from test_accounts import Clock
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_api import API
from test_api_listener import build as build_api
from test_onboarding import finish_flow, invite, make

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "earbrief"
ZONES = ("America/Los_Angeles", "Europe/London", "Asia/Tokyo")

SCHEDULE_OFF = "We start making your episode at 5am New York time every day."
SCHEDULE_ON = "Your episode is usually ready by 6am in your time zone."
FIRST_OFF = (
    "We\u2019ll make your first episode in the next daily run, which starts at 5am New York time."
)
FIRST_ON = "Your first episode arrives in the morning, usually by 6am in your time zone."


# ── The words ──────────────────────────────────────────────────────────────


def test_the_sentences_for_each_flag_value() -> None:
    assert delivery_words.schedule(False) == SCHEDULE_OFF
    assert delivery_words.schedule(True) == SCHEDULE_ON
    assert delivery_words.first_episode(False) == FIRST_OFF
    assert delivery_words.first_episode(True) == FIRST_ON
    assert delivery_words.run_start(False) == "05:00 ET"
    assert delivery_words.run_start(True) == "05:00 local"


def test_new_york_time_comes_from_the_constant_and_no_date_goes_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert dt.time(5, 0) == delivery.RUN_STARTS_NEW_YORK
    for words in (delivery_words.schedule, delivery_words.first_episode, delivery_words.run_start):
        assert list(inspect.signature(words).parameters) == ["by_time_zone"]
    monkeypatch.setattr(delivery, "RUN_STARTS_NEW_YORK", dt.time(4, 0))
    assert "4am New York time" in delivery_words.schedule(False)
    assert "4am New York time" in delivery_words.first_episode(False)
    assert delivery_words.run_start(False) == "04:00 ET"


@pytest.mark.parametrize(
    ("value", "on"),
    [(None, False), ("", False), ("0", False), ("yes", False), ("nonsense", False),
     ("1", True), ("true", True), (" TRUE ", True)],
)  # fmt: skip
def test_the_web_config_reads_the_flag_as_the_worker_does(
    monkeypatch: pytest.MonkeyPatch, value: str | None, on: bool
) -> None:
    if value is None:
        monkeypatch.delenv("DELIVERY_BY_TIME_ZONE", raising=False)
    else:
        monkeypatch.setenv("DELIVERY_BY_TIME_ZONE", value)
    assert delivery.DeliveryConfig.from_env().enabled is on
    assert WebConfig.from_env().delivery_by_time_zone is on


# ── The pages and replies ──────────────────────────────────────────────────


def said(page: str) -> str:
    """The page's words: no scripts and no zone list, whose options name places."""
    page = re.sub(r"<(script|select)\b.*?</\1>", " ", page, flags=re.S)
    return " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", page)).split())


def check(words: str, expected: str, on: bool) -> None:
    assert expected in words, words
    lower = words.lower()
    if on:
        assert "new york" not in lower, words
    else:
        for banned in ("6am", "6 am", "tomorrow", "in the morning"):
            assert banned not in lower, (banned, words)


@pytest.mark.parametrize("on", [False, True])
@pytest.mark.parametrize("jobs_on", [False, True])
@pytest.mark.parametrize("zone", ZONES)
def test_sign_up_and_the_subscribe_page(
    conn: Connection,
    tmp_path: Path,
    mail: FakeMailer,
    clock: Clock,
    zone: str,
    jobs_on: bool,
    on: bool,
) -> None:
    site = make(conn, tmp_path, mail, clock, first_episode_jobs=jobs_on, delivery_by_time_zone=on)
    invite(site)
    schedule = SCHEDULE_ON if on else SCHEDULE_OFF
    first = FIRST_ON if on else FIRST_OFF

    step = site.client.get("/onboarding/topics").text
    refused = site.client.post("/onboarding/topics", data={"time_zone": zone})
    assert refused.status_code == 400
    for page in (step, refused.text):
        check(said(page), schedule, on)
        assert ("It\u2019s usually ready within five minutes." in said(page)) is jobs_on
        assert (first in said(page)) is not jobs_on

    done = said(finish_flow(site, time_zone=zone, want="x"))
    if not jobs_on:
        check(done, first, on)  # state "none"
        reply = site.client.get("/onboarding/first-episode").json()
        assert reply == {"state": "none", "message": first}
        return
    conn.execute(text("UPDATE jobs SET status = 'failed'"))  # state "later"
    check(said(site.client.get("/onboarding/subscribe").text), first, on)
    reply = site.client.get("/onboarding/first-episode").json()
    assert reply == {"state": "later", "message": first}


@pytest.mark.parametrize("on", [False, True])
@pytest.mark.parametrize("zone", ZONES)
def test_today_and_your_mix(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock, zone: str, on: bool
) -> None:
    env = build_account(conn, tmp_path, mail, clock, delivery_by_time_zone=on)
    conn.execute(
        text("UPDATE listeners SET time_zone = :z WHERE id = :l"), {"z": zone, "l": env.me}
    )
    check(said(env.client.get("/account").text), FIRST_ON if on else FIRST_OFF, on)
    check(said(env.client.get("/account/mix").text), SCHEDULE_ON if on else SCHEDULE_OFF, on)


@pytest.mark.parametrize("on", [False, True])
@pytest.mark.parametrize("zone", ZONES)
def test_the_api(conn: Connection, tmp_path: Path, zone: str, on: bool) -> None:
    world = build_api(conn, tmp_path, delivery_by_time_zone=on)
    conn.execute(
        text("UPDATE listeners SET time_zone = :z WHERE id = :l"), {"z": zone, "l": world.ada}
    )
    me = world.client.get(f"{API}/me", headers=world.hdr()).json()
    assert me["listener"]["delivery"] == (SCHEDULE_ON if on else SCHEDULE_OFF)
    first = world.get("/onboarding/first-episode").json()
    assert first == {"state": "none", "message": FIRST_ON if on else FIRST_OFF}


def failed_job(conn: Connection, listener: int) -> None:
    """A first-episode job that gave up: the state is ``later``."""
    conn.execute(
        text("INSERT INTO jobs (listener_id, kind, status, created_at) "
             "VALUES (:l, 'first_episode', 'failed', now())"),
        {"l": listener},
    )  # fmt: skip


@pytest.mark.parametrize("on", [False, True])
def test_today_after_a_failed_first_job(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock, on: bool
) -> None:
    env = build_account(conn, tmp_path, mail, clock, delivery_by_time_zone=on)
    failed_job(conn, env.me)
    check(said(env.client.get("/account").text), FIRST_ON if on else FIRST_OFF, on)


@pytest.mark.parametrize("on", [False, True])
def test_the_api_says_later_with_the_same_words(conn: Connection, tmp_path: Path, on: bool) -> None:
    world = build_api(conn, tmp_path, delivery_by_time_zone=on)
    failed_job(conn, world.ada)
    first = world.get("/onboarding/first-episode").json()
    assert first == {"state": "later", "message": FIRST_ON if on else FIRST_OFF}
    # EI-4: the other listener's reply does not follow ada's job.
    assert world.get("/onboarding/first-episode", "bea").json()["state"] == "none"


@pytest.mark.parametrize("on", [False, True])
def test_your_mix_keeps_the_hint_when_a_form_is_refused(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock, on: bool
) -> None:
    env = build_account(conn, tmp_path, mail, clock, delivery_by_time_zone=on)
    for path, data in (("/account/time-zone", {"time_zone": "Mars/Base"}), ("/account/topics", {})):
        page = env.client.post(path, data=data)
        assert page.status_code == 400
        check(said(page.text), SCHEDULE_ON if on else SCHEDULE_OFF, on)


@pytest.mark.parametrize("on", [False, True])
def test_the_mail_we_send_mentions_no_delivery_time(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock, on: bool
) -> None:
    env = build_account(conn, tmp_path, mail, clock, delivery_by_time_zone=on)
    env.client.post("/signin", data={"email": "ada@example.test"})
    accounts.add_user(conn, "new@example.test", status="waitlisted", now=clock.now)
    env.client.post("/admin/invite", params={"t": "adm-" + "x" * 40}, data={"n": "1"})
    assert [subject for _, subject, _ in mail.sent] == [
        "Your Earbrief sign-in link",
        "Your Earbrief invite",
    ]
    for _, subject, body in mail.sent:
        assert not times_in(re.sub(r"https://\S+", " ", f"{subject}\n{body}"), {}), body


@pytest.mark.parametrize("on", [False, True])
def test_how_it_works(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock, on: bool
) -> None:
    site = make(conn, tmp_path, mail, clock, delivery_by_time_zone=on)
    page = said(site.client.get("/how-it-works").text)
    assert ("05:00 local, resumable" if on else "05:00 ET, resumable") in page
    assert "Their first episode is made in the next daily run." in page


def test_the_words_are_the_same_while_uk_and_us_clocks_are_out_of_step(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    env = build_account(conn, tmp_path, mail, clock)
    conn.execute(
        text("UPDATE listeners SET time_zone = 'Europe/London' WHERE id = :l"), {"l": env.me}
    )
    clock.now = dt.datetime(2027, 3, 20, 12, 0, tzinfo=dt.UTC)
    env.client.cookies.clear()
    env.client.cookies.set(
        SESSION_COOKIE, accounts.create_session(conn, env.me_user, now=clock.now)
    )
    check(said(env.client.get("/account").text), FIRST_OFF, False)
    check(said(env.client.get("/account/mix").text), SCHEDULE_OFF, False)


def test_the_select_keeps_its_label_and_is_described_by_the_hint(
    conn: Connection, tmp_path: Path, mail: FakeMailer, clock: Clock
) -> None:
    env = build_account(conn, tmp_path, mail, clock)
    page = env.client.get("/account/mix").text
    assert '<label for="time_zone">Your time zone</label>' in page
    assert '<select id="time_zone" name="time_zone" aria-describedby="time_zone_hint">' in page
    assert f'<p class="field__hint" id="time_zone_hint">{SCHEDULE_OFF}</p>' in page


# ── Nobody else writes a delivery time ─────────────────────────────────────

WHEN = re.compile(
    r"\b\d{1,2}(?::\d\d)?\s?[ap]\.?m\b|\b\d{1,2}:\d\d\b|\btomorrow\b|\bmornings?\b"
    r"|\bovernight\b|New York time",
    re.IGNORECASE,
)

#: What may stay, by file and exact text, with how often it appears.
ALLOWED: dict[str, dict[str, int]] = {
    # The approved headline and share card (decision 0036); the rule about the next episode.
    "web/templates/index.html": {
        "made for you each morning": 3,
        "Rate a story and tomorrow\u2019s episode learns from it.": 1,
        "outlets you can trust overnight": 1,
    },
    "web/templates/_og.html": {"made for you each morning": 1},
    # The primary's own setup page.
    "web/templates/setup.html": {"What do you want to hear most mornings?": 1},
    # The write-up: what the pipeline is called, not when a listener's episode comes.
    "web/templates/how_it_works.html": {
        "builds every listener's episode each\n        morning": 1,
        "a morning worker with seven stages": 1,
        "Morning worker": 1,
        "that morning's National Weather Service forecast": 1,
    },
    # Operator alerts and logs about the run and its lock; no listener sees them.
    "jobs.py": {
        "morning run did not get the build lock": 1,
        "morning run did not get the episode-build lock": 1,
        "jobs: the morning run's window": 1,
    },
    # The admin's on-time measure, and the player's clock before playback.
    "web/templates/metrics.html": {"published by 06:00 New York time": 1},
    "web/templates/_player.html": {'<time id="elapsed">0:00</time>': 1},
}


def written(path: Path) -> str:
    """What a file can put in front of someone: a template without its Jinja comments, a
    module's string literals without its docstrings."""
    source = path.read_text()
    if path.suffix != ".py":
        return re.sub(r"\{#.*?#\}", " ", source, flags=re.S)
    tree = ast.parse(source)
    docs = {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
    }
    return "\n".join(
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs
    )


def times_in(content: str, allowed: dict[str, int]) -> list[str]:
    for exact in sorted(allowed, key=len, reverse=True):
        content = content.replace(exact, " ")
    return [content[max(m.start() - 60, 0) : m.end() + 20] for m in WHEN.finditer(content)]


def watched() -> list[Path]:
    return sorted(
        [*(SRC / "web" / "templates").rglob("*.html"), *(SRC / "web").rglob("*.py")]
        + [SRC / name for name in ("jobs.py", "mailer.py", "email_in.py", "accounts.py")]
    )


def test_only_delivery_words_writes_a_delivery_time() -> None:
    files = watched()
    assert SRC / "jobs.py" in files and SRC / "web" / "app.py" in files
    assert SRC / "web" / "templates" / "onboarding_topics.html" in files
    for path in files:
        name = path.relative_to(SRC).as_posix()
        content = written(path)
        allowed = ALLOWED.get(name, {})
        for exact, count in allowed.items():
            if count:  # an exception that has gone, or spread, must be looked at again
                assert content.count(exact) == count, (name, exact)
        assert not times_in(content, allowed), (name, times_in(content, allowed))


@pytest.mark.parametrize(
    "planted",
    [
        "<p>It arrives tomorrow morning.</p>",
        "<p>Ready by 6am.</p>",
        "<p>Ready by 6 a.m. here.</p>",
        "Your episode is due in the morning.",
        "<p>We start at 05:00.</p>",
        "Sign in. Your episode is made at five, New York time.",
    ],
)
def test_the_search_finds_a_planted_delivery_time(planted: str) -> None:
    assert times_in(planted, {})


def test_the_search_reads_code_strings_but_not_comments_or_docstrings(tmp_path: Path) -> None:
    module = tmp_path / "m.py"
    module.write_text(
        '"""Ready by 6am."""\n# tomorrow morning\nname = "x"\nMESSAGE = f"{name}, ready by 7am"\n'
    )
    assert [m.strip() for m in times_in(written(module), {})] and "7am" in written(module)
    assert "6am" not in written(module) and "tomorrow" not in written(module)
    page = tmp_path / "p.html"
    page.write_text("{# tomorrow morning #}<p>Ready by 7am</p>")
    assert "tomorrow" not in written(page) and times_in(written(page), {})
