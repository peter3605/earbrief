"""EAR-57: the shared layout, the stylesheet, and the structural accessibility checks.

Pages are rendered by ``scripts/render-pages.py`` (fake data, rolled back) with valid credentials.
"""

from __future__ import annotations

import importlib.util
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
CSS_PATH = ROOT / "src/earbrief/web/static/earbrief.css"
INDEXABLE = {"index", "how_it_works", "privacy", "terms"}
TABLE_PAGES = {"admin", "admin_listeners", "metrics", "setup"}
XSS = "<script>alert(1)</script>"


def load_renderer():
    spec = importlib.util.spec_from_file_location("render_pages", ROOT / "scripts/render-pages.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def pages(tmp_path_factory) -> dict[str, str]:
    out = tmp_path_factory.mktemp("pages")
    load_renderer().render(out)
    return {p.stem: p.read_text(encoding="utf-8") for p in out.glob("*.html")}


@pytest.fixture(scope="module")
def hostile_pages(tmp_path_factory) -> dict[str, str]:
    module = load_renderer()
    module.STORIES[:] = [(f"{XSS} {title}", outlet) for title, outlet in module.STORIES]
    out = tmp_path_factory.mktemp("hostile")
    module.render(out)
    return {p.stem: p.read_text(encoding="utf-8") for p in out.glob("*.html")}


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.labels_for: set[str] = set()
        self.label_depth = 0
        self.controls: list[tuple[dict[str, str | None], bool]] = []
        self.stack: list[str] = []
        self.text_stack: list[list[str]] = []
        self.texts: list[tuple[str, dict[str, str | None], str]] = []
        self.in_wrap = 0
        self.unwrapped_tables = 0
        self.wraps: list[dict[str, str | None]] = []
        self.wrap_stack: list[bool] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append((tag, a))
        if tag == "label":
            self.label_depth += 1
            if a.get("for"):
                self.labels_for.add(a["for"])
        if tag == "div":
            is_wrap = "table-wrap" in (a.get("class") or "").split()
            self.wrap_stack.append(is_wrap)
            self.in_wrap += is_wrap
            if is_wrap:
                self.wraps.append(a)
        if tag == "table" and not self.in_wrap:
            self.unwrapped_tables += 1
        if tag in {"input", "select", "textarea"}:
            self.controls.append((a, self.label_depth > 0))
        if tag in {"button", "a"}:
            self.text_stack.append([])
            self.stack.append(tag)
            self.texts.append((tag, a, ""))

    def handle_endtag(self, tag):
        if tag == "label" and self.label_depth:
            self.label_depth -= 1
        if tag == "div" and self.wrap_stack:
            self.in_wrap -= self.wrap_stack.pop()
        if tag in {"button", "a"} and self.stack and self.stack[-1] == tag:
            self.stack.pop()
            body = "".join(self.text_stack.pop()).strip()
            for i in range(len(self.texts) - 1, -1, -1):
                if self.texts[i][0] == tag and self.texts[i][2] == "":
                    self.texts[i] = (tag, self.texts[i][1], body)
                    break

    def handle_data(self, data):
        for chunk in self.text_stack:
            chunk.append(data)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)


def parse(html: str) -> Page:
    page = Page()
    page.feed(html)
    return page


def test_stylesheet_is_served_as_css():
    renderer = load_renderer()
    from earbrief.web import create_app
    from earbrief.web.app import WebConfig

    config = WebConfig(
        feed_token="f" * 30,
        public_base_url=renderer.BASE,
        audio_dir=ROOT,
        listen_salt="s" * 30,
        admin_token="a" * 30,
    )
    client = TestClient(create_app(config))
    response = client.get("/static/earbrief.css")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/css")
    assert "--accent" in response.text


def test_every_page_renders(pages):
    expected = {
        "index",
        "how_it_works",
        "privacy",
        "terms",
        "signin",
        "signin_sent",
        "signin_confirm",
        "signin_notice",
        "waitlist",
        "waitlist_error",
        "waitlist_done",
        "account",
        "account_topics",
        "account_rules",
        "account_feed",
        "account_feed_link",
        "account_delete",
        "feedback",
        "player",
        "admin",
        "metrics",
        "admin_listeners",
        "setup",
        "onboarding_topics",
        "onboarding_about",
        "onboarding_subscribe",
    }
    assert expected <= set(pages)


@pytest.mark.parametrize(
    "name",
    sorted(
        INDEXABLE
        | {
            "signin",
            "account",
            "account_topics",
            "account_rules",
            "account_feed",
            "account_feed_link",
            "account_delete",
            "feedback",
            "player",
            "admin",
            "metrics",
            "admin_listeners",
            "setup",
            "waitlist",
            "waitlist_done",
            "signin_sent",
            "signin_confirm",
            "signin_notice",
            "waitlist_error",
            "onboarding_topics",
            "onboarding_about",
            "onboarding_subscribe",
        }
    ),
)
def test_page_structure(pages, name):
    html = pages[name]
    page = parse(html)
    tags = [t for t, _ in page.tags]
    assert html.lstrip().lower().startswith("<!doctype html>")
    assert any(t == "html" and a.get("lang") == "en" for t, a in page.tags)
    assert any(t == "meta" and a.get("name") == "viewport" for t, a in page.tags)
    assert any(
        t == "meta" and a.get("name") == "referrer" and a.get("content") == "no-referrer"
        for t, a in page.tags
    )
    assert any(t == "link" and a.get("href") == "/static/earbrief.css" for t, a in page.tags)
    assert tags.count("h1") == 1
    assert "style" not in tags
    assert all("style" not in a for _, a in page.tags)
    noindex = any(
        t == "meta" and a.get("name") == "robots" and "noindex" in (a.get("content") or "")
        for t, a in page.tags
    )
    assert noindex is (name not in INDEXABLE)
    for a, wrapped in page.controls:
        if a.get("type") not in {"hidden", "submit", "button"}:
            assert a.get("aria-label") or a.get("id") in page.labels_for or wrapped, (name, a)
    for tag, a in page.tags:
        if tag == "img":
            assert "alt" in a, (name, a)
    for tag, a, body in page.texts:
        assert body or a.get("aria-label"), (name, tag, a)
    if name in TABLE_PAGES:
        assert page.unwrapped_tables == 0
    # A keyboard must be able to scroll a wide table (EAR-57's axe run).
    for wrap in page.wraps:
        assert wrap.get("tabindex") == "0", (name, wrap)
        assert wrap.get("role") == "region", (name, wrap)
        assert (wrap.get("aria-label") or "").strip(), (name, wrap)


def test_setup_plain_words_outside_model_detail(pages):
    html = pages["setup"]
    detail = re.search(r"<details.*?</details>", html, re.S).group(0)
    assert "Model detail" in detail
    assert "Beta(" in detail
    outside = html.replace(detail, "")
    assert "Beta(" not in outside
    assert "no signal yet" in outside
    assert re.search(r"liked \d+ of \d+ times?", outside)


def test_hostile_text_stays_escaped(hostile_pages):
    for name, html in hostile_pages.items():
        assert XSS not in html, name
    assert any("&lt;script&gt;alert(1)&lt;/script&gt;" in html for html in hostile_pages.values())


def hex_rgb(value: str) -> tuple[float, float, float]:
    value = value.lstrip("#")
    return tuple(int(value[i : i + 2], 16) / 255 for i in (0, 2, 4))


def luminance(value: str) -> float:
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(c) for c in hex_rgb(value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def token_blocks() -> tuple[dict[str, str], dict[str, str]]:
    css = CSS_PATH.read_text(encoding="utf-8")
    blocks = re.findall(r":root\s*\{([^}]*)\}", css)
    assert len(blocks) == 2, "expected exactly a light and a dark :root block"
    parsed = [dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;", block)) for block in blocks]
    return parsed[0], parsed[1]


def test_contrast_pairs_meet_wcag():
    light, dark = token_blocks()
    pairs = [(fg, bg) for fg in ("text", "muted", "accent") for bg in ("bg", "surface")]
    pairs += [("text", bg) for bg in ("notice", "danger-soft", "ok-soft", "accent-soft")]
    pairs += [("on-accent", "accent"), ("on-danger", "danger")]
    for label, tokens in (("light", light), ("dark", dark)):
        for fg, bg in pairs:
            assert ratio(tokens[fg], tokens[bg]) >= 4.5, (label, fg, bg)
        assert ratio(tokens["control"], tokens["bg"]) >= 3, (label, "control")


def test_no_fixed_width_over_343px():
    css = CSS_PATH.read_text(encoding="utf-8")
    for match in re.finditer(r"(?<![-\w])(?:min-)?width:\s*(\d+(?:\.\d+)?)px", css):
        assert float(match.group(1)) <= 343, match.group(0)
