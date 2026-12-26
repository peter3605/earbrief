"""EAR-B45: the Today page and /account/settings (docs/specs/today-page.md).

The player's script needs a browser and is not run here; these pin the heading, the pages for when
something is missing, who can open what, and that nothing from a feed gets through unescaped.
"""

from __future__ import annotations

import datetime as dt
import re

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import accounts, listeners
from earbrief.web.app import SESSION_COOKIE, day_heading, player_context
from test_account_pages import Env, build, episode_for
from test_account_pages_probes import rated_episode
from test_accounts import T0, user
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_web import TOKEN
from web_layout_support import all_css, ratio, token_blocks

NOT_RECORDED = "The reasons weren't recorded for this episode."
HOSTILE = "\"><script>alert(45)</script> 'q'"


@pytest.fixture
def env(conn, tmp_path, mail, clock) -> Env:
    return build(conn, tmp_path, mail, clock)


def visible(html: str) -> str:
    """The page's text: no scripts, no tags (so no attribute values)."""
    return re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<script.*?</script>", " ", html))


# ── The heading ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("episode_date", "heading"),
    [
        (dt.date(2026, 12, 10), "Thursday\u2019s episode"),  # today
        (dt.date(2026, 12, 4), "Friday\u2019s episode"),  # six days ago
        (dt.date(2026, 12, 3), "Episode for December 3"),  # seven days ago
        (dt.date(2025, 12, 3), "Episode for December 3, 2025"),
    ],
)
def test_day_heading(episode_date: dt.date, heading: str) -> None:
    assert day_heading(episode_date, dt.date(2026, 12, 10)) == heading


@pytest.mark.parametrize(
    ("zone", "heading"),
    [
        ("UTC", "Episode for December 3"),  # already the 10th: seven days ago
        ("America/Los_Angeles", "Thursday\u2019s episode"),  # still the 9th: six days ago
    ],
)
def test_the_heading_counts_days_in_the_listeners_zone(env: Env, zone: str, heading: str) -> None:
    env.conn.execute(
        text("UPDATE listeners SET time_zone = :z WHERE id = :l"), {"z": zone, "l": env.me}
    )
    episode = {
        "id": episode_for(env, env.me, "2026-12-03"),
        "episode_date": dt.date(2026, 12, 3),
        "audio_url": "/audio/x.mp3",
        "duration_ms": 1000,
    }
    now = dt.datetime(2026, 12, 10, 3, 0, tzinfo=dt.UTC)

    context = player_context(env.conn, episode, None, None, env.me, now=now)

    assert context["heading"] == heading


@pytest.mark.anyio
async def test_neither_page_shows_an_iso_date(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid, _ = await rated_episode(env, conn, new_source, env.me)

    for path in ("/account", f"/listen/{eid}"):
        page = env.client.get(path)
        assert page.status_code == 200
        assert not re.search(r"\d{4}-\d{2}-\d{2}", visible(page.text)), path
        assert re.search(r"<h1>(\w+day\u2019s episode|Episode for [^<]+)</h1>", page.text), path


# ── When something is missing ──────────────────────────────────────────────


@pytest.mark.anyio
async def test_stories_with_no_section_have_no_tag(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    await rated_episode(env, conn, new_source, env.me)
    conn.execute(text("UPDATE sources SET topics = '{}'"))

    page = env.client.get("/account")

    assert page.status_code == 200
    assert "section--" not in page.text.split("<body", 1)[1].split("<script", 1)[0]
    assert 'class="tag section" hidden' in page.text
    assert page.text.count('<summary class="queue__row">') == 2


@pytest.mark.anyio
async def test_stories_with_no_recorded_reasons_say_so(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    await rated_episode(env, conn, new_source, env.me)
    conn.execute(text("DELETE FROM candidate_outcomes"))

    page = env.client.get("/account")

    assert page.status_code == 200
    assert page.text.replace("&#39;", "'").count(NOT_RECORDED) == 2


@pytest.mark.anyio
async def test_an_episode_without_timed_chapters_has_play_and_speed_only(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid, _ = await rated_episode(env, conn, new_source, env.me)
    conn.execute(
        text("UPDATE segments SET start_ms = NULL, end_ms = NULL WHERE episode_id = :e"),
        {"e": eid},
    )

    for path in ("/account", f"/listen/{eid}"):
        page = env.client.get(path)
        assert page.status_code == 200
        assert "This episode has no story list." in page.text
        assert 'id="play"' in page.text and 'id="speed"' in page.text
        for absent in ('id="scrub"', 'id="next"', 'id="rate"', 'class="chapters"'):
            assert absent not in page.text, (path, absent)


@pytest.mark.parametrize(
    ("status", "check_again"),
    [(None, False), ("queued", True), ("running", True), ("published", False), ("failed", False)],
)
def test_no_episode_yet(env: Env, status: str | None, check_again: bool) -> None:
    if status:
        env.conn.execute(
            text(
                "INSERT INTO jobs (listener_id, kind, status, created_at) "
                "VALUES (:l, 'first_episode', :s, now())"
            ),
            {"l": env.me, "s": status},
        )

    page = env.client.get("/account")

    assert page.status_code == 200
    assert "<h1>Your first episode</h1>" in page.text
    assert 'role="status"' in page.text
    assert ("Check again" in page.text) is check_again
    assert 'href="/account/feed"' in page.text and "Choose an app" in page.text
    assert "<audio" not in page.text and "<script" not in page.text


@pytest.mark.anyio
async def test_the_podcast_app_panel_is_on_today_only(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid, _ = await rated_episode(env, conn, new_source, env.me)

    assert "Choose an app" in env.client.get("/account").text
    assert "Choose an app" not in env.client.get(f"/listen/{eid}").text


# ── Who can open what ──────────────────────────────────────────────────────


def test_settings_shows_who_is_signed_in_with_the_account_links(env: Env) -> None:
    page = env.client.get("/account/settings")

    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-store"
    assert "Signed in as ada@example.test" in page.text
    assert 'href="/account/feed"' in page.text and 'action="/signout"' in page.text
    assert 'href="/account/delete"' in page.text


def test_settings_is_404_for_a_user_with_no_listener(env: Env) -> None:
    bare = user(env.conn, "cy@example.test")
    env.client.cookies.clear()
    env.client.cookies.set(SESSION_COOKIE, accounts.create_session(env.conn, bare, now=T0))

    assert env.client.get("/account/settings").status_code == 404


def test_settings_of_the_primary_listener_has_no_delete_link(env: Env) -> None:
    env.conn.execute(text("UPDATE users SET listener_id = NULL WHERE id = :u"), {"u": env.me_user})
    owner = user(env.conn, "owner@example.test", listener_id=listeners.PRIMARY)
    env.conn.execute(text("UPDATE listeners SET started_at = now() WHERE id = 1"))
    env.client.cookies.set(SESSION_COOKIE, accounts.create_session(env.conn, owner, now=T0))

    page = env.client.get("/account/settings")

    assert page.status_code == 200 and "/account/delete" not in page.text


# ── Text from feeds ────────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_a_hostile_headline_and_outlet_are_inert(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid, _ = await rated_episode(env, conn, new_source, env.me)
    conn.execute(text("UPDATE items SET title = :t"), {"t": HOSTILE})
    conn.execute(text("UPDATE sources SET name = :t || id"), {"t": HOSTILE})

    for path in ("/account", f"/listen/{eid}"):
        page = env.client.get(path).text
        assert "<script>alert" not in page
        # The headline reaches the script only as an escaped attribute, never inside its source.
        assert 'data-title="&#34;&gt;&lt;script&gt;alert(45)' in page
        script = page.split("<script>", 1)[1]
        assert "alert(45)" not in script and "innerHTML" not in script


# ── Added by the tester ────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_traffic_and_weather_is_listed_as_a_plain_row_that_cannot_be_rated(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid, seg = await rated_episode(env, conn, new_source, env.me)
    conn.execute(
        text("UPDATE segments SET kind = 'local', story_id = NULL WHERE id = :s"), {"s": seg[0]}
    )

    page = env.client.get(f"/listen/{eid}").text

    row = re.search(r'(?s)<li [^>]*data-title="Traffic and weather".*?</li>', page)
    assert row and "<details" not in row[0] and "<form" not in row[0]
    assert "data-segment" not in row[0] and "queue__length" in row[0]
    assert 'aria-label="Skip to: Traffic and weather"' in page
    # It comes first here, so the panel names it and its rating pair is off.
    assert re.search(r'<h2 id="now-title"[^>]*>Traffic and weather</h2>', page)
    pair = re.findall(r"(?s)<button[^>]*data-panel=[^>]*>", page)
    assert len(pair) == 2 and all("disabled" in button for button in pair)


@pytest.mark.anyio
async def test_what_needs_script_is_hidden_until_it_runs(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    _, seg = await rated_episode(env, conn, new_source, env.me)

    page = env.client.get("/account").text

    for name in ("scrub", "play", "next", "speed", "rate", "times"):
        tag = re.search(rf'<[a-z]+ [^>]*id="{name}"[^>]*>', page)
        assert tag and re.search(r"\shidden\b", tag[0]), name
    assert re.search(r'<audio id="player" controls ', page)
    pairs = re.findall(r'(?s)<div class="thumbs"[^>]*>', page)
    assert len(pairs) == len(seg) and not any("hidden" in pair for pair in pairs)


@pytest.mark.anyio
async def test_a_token_page_keeps_the_token_in_every_form_and_link(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid, _ = await rated_episode(env, conn, new_source, listeners.PRIMARY)
    env.client.cookies.clear()

    page = env.client.get(f"/listen/{eid}", params={"t": TOKEN}).text

    main = page.split("<main", 1)[1].split("</main>", 1)[0].replace("&amp;", "&")
    targets = re.findall(r'(?:href|action|data-rate-url)="(/(?!audio/)[^"]*)"', main)
    assert len(targets) == 6  # two pairs of rating forms, the script's address, the feedback link
    assert all(re.search(rf"[?&]t={TOKEN}(?:&|$)", target) for target in targets), targets


def test_a_focused_row_shows_its_ring_in_light_and_dark() -> None:
    """A row fills its block, so a ring outside it is drawn on the page, not on the section."""
    css = re.sub(r"(?s)/\*.*?\*/", "", all_css())
    own = "".join(re.findall(r"\.queue__row:focus-visible[^{]*\{([^}]*)\}", css))
    offset = re.search(r"outline-offset:\s*(-?\d+)px", own)
    if offset and int(offset[1]) <= -3:  # the ring is 3px wide
        return  # wholly inside the row, on the section colour --on-section is checked against
    colour = re.search(r"outline(?:-color)?:[^;]*var\(--([\w-]+)\)", own)
    ring = colour[1] if colour else "on-section"
    for name, tokens in zip(("light", "dark"), token_blocks(), strict=True):
        found = ratio(tokens[ring], tokens["bg"])
        assert found >= 3, f"{name}: --{ring} on the page is {found:.2f}:1"
