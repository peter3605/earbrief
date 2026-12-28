"""EAR-B47: the remaining pages in the new look (``docs/specs/remaining-pages.md``).

Every page is rendered once by ``scripts/render-pages.py``. Covers: the words no listener page
says, the short-task layout's forms, roles and empty strips, the legal pages' text against the
text before the one term changed, and the feedback page's rating pair and credential.
"""

from __future__ import annotations

import datetime as dt
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from earbrief import preferences, why
from earbrief.llm import FakeLLMClient
from earbrief.web.app import FEEDBACK_MESSAGES, MIX_MESSAGES, WebConfig, get_now
from test_preferences import TOKEN, client_for, config, episode
from test_web_layout import load_renderer

__all__ = ["config", "episode"]

FIXTURES = Path(__file__).parent / "fixtures" / "legal"
JARGON = re.compile(r"\b(feeds?|rss|rules?)\b", re.IGNORECASE)

LISTENER_PAGES = [
    "index",
    "privacy",
    "terms",
    "signin",
    "signin_error",
    "signin_off",
    "signin_sent",
    "signin_confirm",
    "signin_notice",
    "waitlist",
    "waitlist_error",
    "waitlist_done",
    "account",
    "account_queued",
    "account_plain",
    "account_no_chapters",
    "account_settings",
    "account_mix",
    "account_mix_empty",
    "account_mix_error",
    "account_mix_imported",
    "account_feed",
    "account_feed_link",
    "account_feed_off",
    "account_delete",
    "account_deleted",
    "onboarding_topics",
    "onboarding_topics_empty",
    "onboarding_topics_error",
    "onboarding_subscribe",
    "onboarding_subscribe_again",
    "onboarding_subscribe_off",
    "feedback",
    "player",
]

# page: (form action, the names of its fields)
ENTRY_FORMS: dict[str, list[tuple[str, set[str]]]] = {
    "signin": [("/signin", {"email"})],
    "signin_error": [("/signin", {"email"})],
    "signin_off": [],
    "signin_sent": [],
    "signin_confirm": [("/signin/confirm", {"t"})],
    "signin_notice": [],
    "waitlist": [("/waitlist", {"email", "topics"})],
    "waitlist_error": [("/waitlist", {"email", "topics"})],
    "waitlist_done": [],
    "account_deleted": [],
}


@pytest.fixture(scope="module")
def pages(tmp_path_factory) -> dict[str, str]:
    out = tmp_path_factory.mktemp("remaining")
    load_renderer().render(out)
    return {p.stem: p.read_text(encoding="utf-8") for p in out.glob("*.html")}


class Read(HTMLParser):
    """What a page says (text and spoken attributes), its forms, buttons, links and main text."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.said: list[str] = []
        self.main: list[str] = []
        self.forms: list[dict] = []
        self.buttons: list[tuple[dict, list[str]]] = []
        self.links: list[str] = []
        self.roles: list[str] = []
        self.tags: list[str] = []
        self.hidden_from_readers: list[str] = []
        self._skip = self._main = self._button = self._hidden = 0
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append(tag)
        self.said += [a[k] for k in ("aria-label", "alt", "title", "placeholder") if a.get(k)]
        if a.get("role"):
            self.roles.append(a["role"])
        if self._hidden and tag == "div":
            self._hidden += 1
        elif a.get("class") == "entry__strips":
            assert a.get("aria-hidden") == "true"
            self._hidden = 1
        self._skip += tag in {"script", "style"}
        self._main += tag == "main"
        if tag == "form":
            self.forms.append({"action": a.get("action"), "names": set(), "hidden": {}})
        elif tag in {"input", "textarea", "select"} and self.forms and a.get("name"):
            self.forms[-1]["names"].add(a["name"])
            if a.get("type") == "hidden":
                self.forms[-1]["hidden"][a["name"]] = a.get("value")
        elif tag == "button":
            self._button = 1
            self.buttons.append((a, []))
        elif tag == "a":
            self.links.append(a.get("href") or "")

    def handle_endtag(self, tag):
        self._skip -= tag in {"script", "style"}
        self._main -= tag == "main"
        if tag == "button":
            self._button = 0
        if tag == "div" and self._hidden:
            self._hidden -= 1

    def handle_data(self, data):
        if self._skip:
            return
        self.said.append(data)
        if self._main:
            self.main.append(data)
        if self._button:
            self.buttons[-1][1].append(data)
        if self._hidden:
            self.hidden_from_readers.append(data)

    def words(self) -> str:
        return " ".join(" ".join(self.said).split())


@pytest.mark.parametrize("name", LISTENER_PAGES)
def test_a_listener_page_never_says_feed_rss_or_rule(pages, name) -> None:
    said = Read(pages[name]).words()
    found = [said[max(0, m.start() - 60) : m.end() + 40] for m in JARGON.finditer(said)]
    assert not found


@pytest.mark.parametrize("name", ["account", "player"])
def test_the_word_test_sees_the_reason_for_an_asked_for_story(pages, name) -> None:
    assert why.RULE_SENTENCE in Read(pages[name]).words()


def test_the_saved_messages_never_say_feed_rss_or_rule() -> None:
    for message in [*FEEDBACK_MESSAGES.values(), *MIX_MESSAGES.values()]:
        assert not JARGON.search(message), message


@pytest.mark.parametrize("name", sorted(ENTRY_FORMS))
def test_a_short_task_page_keeps_its_heading_forms_and_empty_strips(pages, name) -> None:
    page = Read(pages[name])

    assert page.tags.count("h1") == 1
    assert 'class="entry__strips" aria-hidden="true"' in pages[name]
    assert "".join(page.hidden_from_readers).strip() == ""
    assert [(f["action"], f["names"]) for f in page.forms if f["action"] != "/signout"] == [
        *ENTRY_FORMS[name]
    ]
    for unwanted in ("Sign in with Apple", "I have a link", "Six minutes"):
        assert unwanted not in page.words()


@pytest.mark.parametrize(
    ("name", "role"),
    [
        ("signin_error", "alert"),
        ("waitlist_error", "alert"),
        ("signin_sent", "status"),
        ("waitlist_done", "status"),
    ],
)
def test_errors_and_results_keep_their_roles(pages, name, role) -> None:
    assert role in Read(pages[name]).roles


def test_sign_in_links_to_the_waitlist_only_when_it_is_on(pages) -> None:
    assert "/waitlist" in Read(pages["signin"]).links
    assert "/waitlist" not in Read(pages["signin_off"]).links
    assert "/signin" not in Read(pages["signin_off"]).links
    assert "/signin" in Read(pages["signin_notice"]).links


def test_the_deleted_page_names_what_is_gone(pages) -> None:
    said = Read(pages["account_deleted"]).words()
    assert "Your episodes, ratings, your mix and your private link are gone." in said


@pytest.mark.parametrize("name", ["privacy", "terms"])
def test_the_legal_text_differs_only_by_the_one_term(pages, name) -> None:
    """The fixture is the page's text before EAR-B47."""
    before = (FIXTURES / f"{name}.txt").read_text(encoding="utf-8")
    after = before.replace("private feed link", "private podcast link").replace(
        "feed link", "private podcast link"
    )
    assert before != after
    assert " ".join("".join(Read(pages[name]).main).split()) == " ".join(after.split())


@pytest.mark.anyio
async def test_the_rating_pair_has_names_and_state_and_every_form_keeps_the_token(
    conn: Connection, config: WebConfig, episode: int
) -> None:
    segment_id = conn.execute(
        text("SELECT id FROM segments WHERE episode_id = :e AND kind = 'story' LIMIT 1"),
        {"e": episode},
    ).scalar_one()
    params = {"e": episode, "t": TOKEN}

    with client_for(conn, config, FakeLLMClient()) as client:
        page = Read(
            client.post(
                "/feedback/rate", params=params, data={"segment_id": segment_id, "rating": 1}
            ).text
        )

    rates = [f for f in page.forms if f["action"].startswith("/feedback/rate?")]
    assert {f["hidden"]["rating"] for f in rates} == {"1", "-1"}
    assert all(f["names"] == {"segment_id", "rating"} for f in rates)
    named = [("".join(label).strip(), a.get("aria-pressed")) for a, label in page.buttons]
    assert ("More like this", "true") in named
    assert ("Less like this", "false") in named
    assert page.forms and all(f"t={TOKEN}" in f["action"] for f in page.forms)
    listen = [href for href in page.links if href.startswith("/listen/")]
    assert listen and all(f"t={TOKEN}" in href for href in listen)


@pytest.mark.anyio
async def test_feedback_dates_a_remark_against_the_injected_clock(
    conn: Connection, config: WebConfig, episode: int
) -> None:
    preferences.store(conn, "more tactics", [], episode_id=episode)

    with client_for(conn, config, FakeLLMClient()) as client:
        tomorrow = dt.datetime.now(dt.UTC) + dt.timedelta(days=1)
        client.app.dependency_overrides[get_now] = lambda: tomorrow
        page = Read(client.get("/feedback", params={"e": episode, "t": TOKEN}).text)

    assert "Yesterday" in page.said


@pytest.mark.parametrize("name", ["how_it_works", "privacy", "terms"])
def test_a_reading_page_takes_the_reading_column(pages, name) -> None:
    assert re.search(r'<main id="main" class="page page--index">', pages[name])


def test_a_feedback_story_card_takes_its_sections_colour_and_label(pages) -> None:
    cards = re.findall(
        r'<li class="section section--(\w+)">\s*<p class="stories__section">([^<]+)</p>',
        pages["feedback"],
    )
    assert cards == [("world", "World"), ("tech", "Tech"), ("sports", "Sports")]
