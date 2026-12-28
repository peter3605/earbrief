"""A segment with no ``item_id`` never shows what its listener may not see (EAR-B54,
``docs/specs/private-items.md``, "After selection").

- A story whose canonical item is another listener's newsletter, or from a ``primary_only`` source
  with a non-primary listener, is "Story N" in the chapters JSON, the player page, ``/account``,
  the API, the show notes and the feedback page, N counting stories only; no headline, source
  title or link is anywhere in those responses, and no log line carries one.
- The segment keeps its times and thumb, can still be rated, and the profile counts the signal
  with no topic.
- The admin page does the same for the primary listener's episode.
- The primary listener's own newsletter and a ``primary_only`` source are shown as before.
- No query in ``src/`` reads the canonical-item fallback without the visibility rule.
"""

from __future__ import annotations

import ast
import datetime as dt
import logging
import re
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

import earbrief
from conftest import NewSource
from earbrief import accounts, feed_tokens, profile
from earbrief.listeners import PRIMARY
from earbrief.web.app import SESSION_COOKIE, get_today
from earbrief.web.media import signed_media_path
from test_accounts import TOKEN
from test_api import API, Api, make_user
from test_apple import AUD, NOW
from test_multi_listener import owned_by
from test_web import published, timed
from test_why import DAY, Builder

KEY = "k" * 43
SPANS = [(0, 4_000), (4_600, 20_000), (20_600, 40_000), (40_600, 60_000), (60_600, 64_100)]
SECRET_TITLE = "Secretive newsletter headline"
SECRET_URL = "https://secret.example/private-link"
SECRET_SOURCE = "Secret Personal Wire"
TITLES = ["Public headline one", SECRET_TITLE, "Public headline three"]
URLS = ["https://public.example/1", SECRET_URL, "https://public.example/3"]


class Scene:
    """An episode of open, three stories (the middle one's item chosen by ``hidden``) and
    sign-off, with no ``item_id``, for a signed-in listener."""

    def __init__(
        self, conn: Connection, new_source: NewSource, tmp_path: Path, hidden: str, listener: str
    ) -> None:
        self.conn = conn
        self.site = Api(
            conn, tmp_path, apple_bundle_id=AUD, media_signing_key=KEY, feed_token=TOKEN
        )
        build = Builder(conn, new_source)
        self.listener = PRIMARY if listener == "primary" else build.owner
        conn.execute(
            text("UPDATE listeners SET started_at = now() WHERE id = :l"), {"l": self.listener}
        )
        private_to = None
        if hidden == "newsletter":
            private_to = build.other
        elif hidden == "own-newsletter":
            private_to = self.listener
        stories = []
        for n, (title, url) in enumerate(zip(TITLES, URLS, strict=True)):
            source = SECRET_SOURCE if n == 1 else f"Public Wire {n}"
            story, (item,) = build.story(
                [{"source": source, "url": url, "private_to": private_to if n == 1 else None}]
            )
            conn.execute(text("UPDATE items SET title = :t WHERE id = :i"), {"t": title, "i": item})
            stories.append((story, None, False, None))
        if hidden == "primary_only":
            conn.execute(
                text("UPDATE sources SET primary_only = true WHERE id = :s"),
                {"s": build.sources[SECRET_SOURCE]},
            )
        self.episode, stories_ids = build.episode(self.listener, stories)
        self.segments = stories_ids
        for position, kind in ((0, "open"), (4, "signoff")):
            conn.execute(
                text("""
                    INSERT INTO segments (episode_id, position, kind, script_text)
                    VALUES (:e, :p, :k, 'x')
                """),
                {"e": self.episode, "p": position, "k": kind},
            )
        self.day = DAY + dt.timedelta(days=1)
        published(conn, self.site.config, self.day, episode_id=self.episode)
        timed(conn, self.episode, SPANS)
        owned_by(conn, self.episode, self.listener)
        user = make_user(conn, "reader@example.test", listener_id=self.listener)
        self.bearer = self.site.bearer(self.site.token_for(user))
        self.site.client.cookies.set(SESSION_COOKIE, accounts.create_session(conn, user, now=NOW))
        if self.listener == PRIMARY:
            self.feed_token = TOKEN
        else:
            self.feed_token = feed_tokens.rotate(conn, TOKEN, NOW, listener_id=self.listener).token

    def get(self, path: str, **kw: object) -> str:
        response = self.site.client.get(path, **kw)  # type: ignore[arg-type]
        assert response.status_code == 200, (path, response.status_code)
        return response.text

    def pages(self) -> dict[str, str]:
        """Every listener-facing response about the episode, whole."""
        t = {"t": self.feed_token}
        eid = self.episode
        chapters = signed_media_path(self.site.config, "chapters", self.listener, eid)
        return {
            "chapters": self.get(chapters),
            "listen": self.get(f"/listen/{eid}", params=t),
            "account": self.get("/account"),
            "feedback": self.get("/feedback", params={"e": eid, **t}),
            "feed": self.get("/feed.xml", params=t),
            "api": self.get(f"{API}/episodes/{eid}", headers=self.bearer),
            "api_list": self.get(f"{API}/episodes", headers=self.bearer),
        }


@pytest.fixture(params=["newsletter", "primary_only"])
def hidden(
    request: pytest.FixtureRequest, conn: Connection, new_source: NewSource, tmp_path: Path
) -> Scene:
    return Scene(conn, new_source, tmp_path, request.param, "guest")


def chapter_titles(scene: Scene, body: str) -> list[str]:
    return [c["title"] for c in scene.site.client.get(body).json()["chapters"]]


def chapters_path(scene: Scene) -> str:
    return signed_media_path(scene.site.config, "chapters", scene.listener, scene.episode)


EXPECTED = ["Open", "Public headline one", "Story 2", "Public headline three", "Sign-off"]


def test_a_hidden_item_is_story_n_everywhere_and_nothing_of_it_is_shown(
    hidden: Scene, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="earbrief"):
        pages = hidden.pages()

    for name, body in pages.items():
        for secret in (SECRET_TITLE, "secret.example", SECRET_SOURCE):
            assert secret not in body, (name, secret)
    for record in caplog.records:
        assert SECRET_TITLE not in record.getMessage()
        assert SECRET_URL not in record.getMessage()

    assert chapter_titles(hidden, chapters_path(hidden)) == EXPECTED
    for name in ("listen", "account"):
        assert '<span class="queue__title">Story 2</span>' in pages[name]
    api = hidden.site.client.get(f"{API}/episodes/{hidden.episode}", headers=hidden.bearer).json()
    assert [s["title"] for s in api["segments"]] == EXPECTED
    assert api["segments"][2]["source"] is None
    assert api["segments"][1]["source"] == {"title": TITLES[0], "url": URLS[0]}
    assert api["segments"][2]["segment_id"] == hidden.segments[1]
    assert (api["segments"][2]["start_s"], api["segments"][2]["end_s"]) == (20.6, 40.6)

    notes = pages["feed"]
    assert "2. Story 2&lt;br/&gt;\n3. Public headline three — " in notes
    feedback = pages["feedback"]
    # The hidden item's card has no section, no label and no link.
    assert re.search(
        r'<li class="section">\s*<p class="stories__title">Story 2</p>'
        r'\s*<div class="stories__rate">',
        feedback,
    )
    assert f'href="{URLS[2]}"' in feedback
    assert feedback.count(">Source</a>") == 2


def test_a_hidden_story_can_be_rated_and_counts_with_no_topic(hidden: Scene) -> None:
    segment = hidden.segments[1]
    response = hidden.site.client.post(
        "/feedback/rate",
        params={"e": hidden.episode, "t": hidden.feed_token},
        data={"segment_id": segment, "rating": 1},
        follow_redirects=False,
    )
    assert response.status_code == 303

    (rating,) = profile.ratings(hidden.conn, listener_id=hidden.listener)
    assert rating.rating == 1
    assert rating.topic is None
    assert rating.embedding
    api = hidden.site.client.get(f"{API}/episodes/{hidden.episode}", headers=hidden.bearer).json()
    assert api["segments"][2]["rating"] == 1
    assert 'aria-pressed="true"' in hidden.get(f"/listen/{hidden.episode}?t={hidden.feed_token}")


def test_the_admin_page_hides_another_listeners_item_from_the_primarys_episode(
    conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    scene = Scene(conn, new_source, tmp_path, "newsletter", "primary")
    scene.site.client.app.dependency_overrides[get_today] = lambda: scene.day

    page = scene.get("/admin", params={"t": scene.site.config.admin_token})

    # The source's name is in the page's sources table, which is the admin's own.
    for secret in (SECRET_TITLE, "secret.example"):
        assert secret not in page
    assert "<li>Story 2</li>" in page
    assert f'<li>{TITLES[2]} — <a href="{URLS[2]}"' in page


@pytest.mark.parametrize("own", ["own-newsletter", "primary_only"])
def test_the_primary_listener_sees_their_own_items_as_before(
    conn: Connection, new_source: NewSource, tmp_path: Path, own: str
) -> None:
    scene = Scene(conn, new_source, tmp_path, own, "primary")
    scene.site.client.app.dependency_overrides[get_today] = lambda: scene.day

    pages = scene.pages()
    titles = ["Open", *TITLES, "Sign-off"]
    bounds = [(0.0, 4.6), (4.6, 20.6), (20.6, 40.6), (40.6, 60.6), (60.6, 64.1)]
    assert scene.site.client.get(chapters_path(scene)).json()["chapters"] == [
        {"startTime": start, "endTime": end, "title": title}
        for (start, end), title in zip(bounds, titles, strict=True)
    ]
    for name in ("listen", "account"):
        assert f'<span class="queue__title">{SECRET_TITLE}</span>' in pages[name]
    for n, (title, url) in enumerate(zip(TITLES, URLS, strict=True), start=1):
        assert f'{n}. {title} — &lt;a href="{url}"&gt;source&lt;/a&gt;' in pages["feed"]
        assert re.search(
            rf'<p class="stories__title">{re.escape(title)}</p>\s*<a class="stories__source" '
            rf'href="{re.escape(url)}" rel="noreferrer noopener">Source</a>',
            pages["feedback"],
        )
    api = scene.site.client.get(f"{API}/episodes/{scene.episode}", headers=scene.bearer).json()
    assert api["segments"][2]["source"] == {"title": SECRET_TITLE, "url": SECRET_URL}
    admin = scene.get("/admin", params={"t": scene.site.config.admin_token})
    assert (
        f'<li>{SECRET_TITLE} — <a href="{SECRET_URL}" rel="noreferrer noopener">source</a></li>'
        in admin
    )

    scene.site.client.post(
        "/feedback/rate",
        params={"e": scene.episode, "t": scene.feed_token},
        data={"segment_id": scene.segments[1], "rating": 1},
    )
    (rating,) = profile.ratings(conn, listener_id=PRIMARY)
    assert rating.topic == "general"


# ── No query without the rule ──────────────────────────────────────────────

FALLBACK = re.compile(r"COALESCE\(\s*\w+\.item_id\s*,\s*\w+\.canonical_item_id\s*\)", re.I)
RULE = re.compile(r"\bVISIBLE_RAW_ITEM\b|\bvisible_raw_item\(")
#: Selects the id alone, to order outlets that ``why._MEMBERS`` has already filtered by the rule.
ID_ONLY = "COALESCE(s.item_id, st.canonical_item_id) AS own_item_id"


def queries_without_the_rule(source: str) -> list[str]:
    """String literals in ``source`` that use the fallback and do not apply the rule."""
    tree = ast.parse(source)
    inside = {
        id(part)
        for node in ast.walk(tree)
        if isinstance(node, ast.JoinedStr)
        for part in node.values
    }
    found = []
    for node in ast.walk(tree):
        is_text = isinstance(node, ast.Constant) and isinstance(node.value, str)
        if not (isinstance(node, ast.JoinedStr) or is_text) or id(node) in inside:
            continue
        query = ast.unparse(node).replace("\\n", "\n")
        if FALLBACK.search(query.replace(ID_ONLY, "")) and not RULE.search(query):
            found.append(query)
    return found


def test_the_scan_catches_a_query_without_the_rule() -> None:
    bad = 'q = text("""SELECT 1 JOIN items i ON i.id = COALESCE(g.item_id, x.canonical_item_id)""")'
    assert queries_without_the_rule(bad)
    good = 'q = f"""COALESCE(g.item_id, x.canonical_item_id) WHERE {visible_raw_item("e.l")}"""'
    assert not queries_without_the_rule(good)


def test_every_query_with_the_canonical_fallback_applies_the_visibility_rule() -> None:
    files = sorted(Path(earbrief.__file__).parent.rglob("*.py"))
    assert any(FALLBACK.search(path.read_text()) for path in files)
    offenders = {p.name: q for p in files if (q := queries_without_the_rule(p.read_text()))}
    assert not offenders
