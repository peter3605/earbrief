"""EAR-57 tester probes: stricter checks next to tests/test_web_layout.py.

- every page the render script requests answers with the status that page is meant to have, so
  the structure test is never checking a 404 in place of the real page;
- every form control has its own label (not "some control on the page is wrapped in a label");
- a hostile story title and a hostile rule reach /feedback and /listen escaped, on each page;
- the render script leaves every table in the loop database as it found it;
- no page-scoped block in the stylesheet redefines a token the contrast test checks on :root.
"""

from __future__ import annotations

import dataclasses
import importlib.util
import re
import types
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from earbrief.db import database_url
from earbrief.web.app import MIX_MESSAGES
from web_layout_support import all_css, contrast_pairs, token_blocks

ROOT = Path(__file__).resolve().parent.parent
XSS = "<script>alert(57)</script>"
ESCAPED = "&lt;script&gt;alert(57)&lt;/script&gt;"

EXPECTED_STATUS = {
    "index": 200,
    "index_off": 200,
    "how_it_works": 200,
    "privacy": 200,
    "terms": 200,
    "signin": 200,
    "signin_error": 400,
    "signin_off": 200,
    "signin_sent": 200,
    "signin_confirm": 200,
    "signin_notice": 404,  # /account without a session
    "waitlist": 200,
    "waitlist_error": 400,
    "waitlist_done": 200,
    "account": 200,
    "account_mix": 200,
    "account_mix_empty": 200,
    "account_mix_error": 400,
    "account_mix_imported": 200,
    "account_feed": 200,
    "account_feed_link": 200,
    "account_feed_off": 200,
    "account_deleted": 200,
    "account_delete": 200,
    "account_settings": 200,
    "account_queued": 200,
    "account_plain": 200,
    "account_no_chapters": 200,
    "onboarding_topics_empty": 200,
    "onboarding_topics": 200,
    "onboarding_topics_error": 400,
    "onboarding_subscribe": 200,
    "onboarding_subscribe_again": 200,
    "onboarding_subscribe_off": 200,
    "feedback": 200,
    "player": 200,
    "admin": 200,
    "metrics": 200,
    "admin_listeners": 200,
    "setup": 200,
}


def load_renderer() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location("render_pages", ROOT / "scripts/render-pages.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def render(module: types.ModuleType, out: Path, capsys) -> tuple[dict[str, str], dict[str, int]]:
    capsys.readouterr()
    module.render(out)
    printed = capsys.readouterr().out
    lines = re.finditer(r"^(\w+): (\d{3})$", printed, re.M)
    statuses = {m.group(1): int(m.group(2)) for m in lines}
    pages = {p.stem: p.read_text(encoding="utf-8") for p in out.glob("*.html")}
    return pages, statuses


class Controls(HTMLParser):
    """Each labellable control, with whether a <label> encloses it."""

    def __init__(self) -> None:
        super().__init__()
        self.label_depth = 0
        self.labels_for: set[str] = set()
        self.controls: list[tuple[dict[str, str | None], bool]] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "label":
            self.label_depth += 1
            if a.get("for"):
                self.labels_for.add(a["for"])
        if tag in {"input", "select", "textarea"} and a.get("type") not in {
            "hidden",
            "submit",
            "button",
        }:
            self.controls.append((a, self.label_depth > 0))

    def handle_endtag(self, tag):
        if tag == "label" and self.label_depth:
            self.label_depth -= 1


def unlabelled(html: str) -> list[dict[str, str | None]]:
    parser = Controls()
    parser.feed(html)
    return [
        a
        for a, wrapped in parser.controls
        if not (wrapped or a.get("aria-label") or (a.get("id") and a["id"] in parser.labels_for))
    ]


@pytest.fixture(scope="module")
def renderer() -> types.ModuleType:
    return load_renderer()


def test_each_page_is_rendered_with_its_intended_status_and_content(renderer, tmp_path, capsys):
    pages, statuses = render(renderer, tmp_path, capsys)
    assert statuses == EXPECTED_STATUS
    # The session and token pages are the real pages, not the 404 notice.
    assert "demo.listener@example.test" in pages["account_settings"]
    assert pages["account"] != pages["signin_notice"]
    for name in ("account", "feedback", "player"):
        assert renderer.STORIES[0][0] in pages[name], name
    assert "waiting.two@example.test" in pages["admin"]
    assert "Model detail" in pages["setup"]


def test_the_imported_page_is_the_import_s_success_page(renderer, tmp_path, capsys):
    """EAR-B57: the import opens its own transactions, which must see the script's rows."""
    pages, _ = render(renderer, tmp_path, capsys)
    assert MIX_MESSAGES["shows"] in unescape(pages["account_mix_imported"])


def test_every_control_has_its_own_label(renderer, tmp_path, capsys):
    pages, _ = render(renderer, tmp_path, capsys)
    assert set(EXPECTED_STATUS) <= set(pages)
    for name, html in pages.items():
        assert unlabelled(html) == [], name


def test_the_label_check_fails_for_one_unlabelled_control_beside_a_wrapped_one():
    # The waitlist page has wrapped topic checkboxes beside a for-labelled email field.
    html = (
        '<label for="email">Email</label><input id="email" type="email">'
        '<label><input type="checkbox" name="topics"> Tech</label>'
    )
    assert unlabelled(html) == []
    broken = html.replace('<label for="email">Email</label>', "")
    assert [a.get("id") for a in unlabelled(broken)] == ["email"]


def test_hostile_titles_and_rules_are_escaped_on_feedback_and_player(renderer, tmp_path, capsys):
    real = renderer.preferences

    def store(conn, said, rules, **kwargs):
        hostile = [dataclasses.replace(r, note=f"{XSS} {r.note}") if r.note else r for r in rules]
        return real.store(conn, f"{XSS} {said}", hostile, **kwargs)

    renderer.preferences = types.SimpleNamespace(store=store, Rule=real.Rule)
    stories = list(renderer.STORIES)
    renderer.STORIES[:] = [(f"{XSS} {title}", outlet) for title, outlet in stories]
    try:
        pages, statuses = render(renderer, tmp_path, capsys)
    finally:
        renderer.preferences = real
        renderer.STORIES[:] = stories
    assert statuses["feedback"] == 200 and statuses["player"] == 200
    for name in ("feedback", "player"):
        assert XSS not in pages[name], name
        assert ESCAPED in pages[name], name
    # The rule's text, not only the titles, is on the feedback page and escaped.
    assert f"{ESCAPED} less transfer rumors" in pages["feedback"]
    for name, html in pages.items():
        assert XSS not in html, name


def snapshot() -> dict[str, object]:
    engine = create_engine(database_url(), poolclass=NullPool)
    with engine.connect() as conn:
        tables = conn.execute(
            text(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                "AND tablename <> 'alembic_version' ORDER BY tablename"
            )
        ).scalars()
        state: dict[str, object] = {}
        for table in list(tables):
            state[table] = conn.execute(text(f'SELECT count(*) FROM "{table}"')).scalar_one()
        state["topics_rows"] = conn.execute(
            text("SELECT key, name, position, enabled FROM topics ORDER BY key")
        ).all()
        state["listeners_rows"] = conn.execute(text("SELECT * FROM listeners ORDER BY id")).all()
    engine.dispose()
    return state


def test_render_script_leaves_the_database_unchanged(renderer, tmp_path, capsys, engine):
    before = snapshot()
    pages, _ = render(renderer, tmp_path, capsys)
    assert set(pages) == set(EXPECTED_STATUS) | {"components"}
    assert snapshot() == before


def contents(conn) -> dict[str, str]:
    """A digest of every row of every table, so a changed row shows as well as an added one."""
    tables = conn.execute(
        text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename")
    ).scalars()
    digest = "SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) FROM \"{}\" t"
    return {t: conn.execute(text(digest.format(t))).scalar_one() for t in list(tables)}


def test_the_rendered_import_changes_no_existing_row(renderer, tmp_path, capsys, engine):
    """EAR-B57: an import updates rows (the profile) as well as adding some."""
    with engine.connect() as conn:
        before = contents(conn)
    _, statuses = render(renderer, tmp_path, capsys)
    assert statuses["account_mix_imported"] == 200
    with engine.connect() as conn:
        assert contents(conn) == before


def test_no_scoped_block_overrides_a_contrast_checked_token():
    css = re.sub(r"/\*.*?\*/", "", all_css(), flags=re.S)
    checked = {
        name
        for tokens in token_blocks()
        for fg, bg, _ in contrast_pairs(tokens)
        for name in (fg, bg)
    }
    assert {"faint", "on-section", "section-none", "player-muted", "control"} <= checked
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if selector.strip() == ":root":
            continue
        defined = set(re.findall(r"--([\w-]+)\s*:", body))
        assert not defined & checked, (selector.strip(), defined & checked)


def css_rules() -> dict[str, str]:
    """Declarations by exact selector, comments stripped (later blocks append)."""
    css = re.sub(r"/\*.*?\*/", "", all_css(), flags=re.S)
    rules: dict[str, str] = {}
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        key = selector.strip()
        rules[key] = rules.get(key, "") + ";" + body
    return rules


def test_episode_status_on_admin_stays_bold(renderer, tmp_path, capsys):
    # Fix round 2: admin.html still marks the episode status with class="status".
    pages, _ = render(renderer, tmp_path, capsys)
    assert 'class="status"' in pages["admin"]
    body = css_rules().get(".status", "")
    assert re.search(r"font-weight\s*:\s*(600|700|bold)\b", body), body


def test_tables_scroll_instead_of_breaking_words():
    # Fix round 2: body has overflow-wrap: anywhere; tables must opt back out so cells scroll
    # inside .table-wrap instead of breaking dates and numbers mid-word.
    rules = css_rules()
    assert re.search(r"overflow-wrap\s*:\s*anywhere\b", rules.get("body", ""))
    assert re.search(r"overflow-wrap\s*:\s*normal\b", rules.get("table", "")), rules.get("table")
    assert ".table-wrap" in rules and re.search(r"overflow-x\s*:\s*auto", rules[".table-wrap"])


# ── The redesign (EAR-B41) ─────────────────────────────────────────────────


def winning(prop: str, tag: str, classes: set[str]) -> str:
    """The value the cascade gives ``prop`` on an element, from plain (no combinator, no state)
    selectors outside media queries: highest specificity first, then the later rule."""
    css = re.sub(r"/\*.*?\*/", "", all_css(), flags=re.S)
    css = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", css)
    best: tuple[tuple[int, int], int, str] | None = None
    for order, (selectors, body) in enumerate(re.findall(r"([^{}]+)\{([^{}]*)\}", css)):
        values = re.findall(rf"(?:^|;)\s*{prop}\s*:\s*([^;]+)", body)
        for selector in (s.strip() for s in selectors.split(",")):
            match = re.fullmatch(r"([a-z][a-z0-9]*)?((?:\.[\w-]+)*)", selector)
            if not values or not selector or not match:
                continue
            names = match.group(2).split(".")[1:]
            if match.group(1) not in (None, tag) or not set(names) <= classes:
                continue
            key = ((len(names), int(bool(match.group(1)))), order, values[-1].strip())
            best = key if best is None else max(best, key)
    assert best is not None, (prop, tag, classes)
    return best[2]


def test_the_cascade_helper_orders_rules():
    assert winning("background", "div", {"card"}) == "var(--surface)"
    assert winning("background", "div", {"section"}) == "var(--section-bg, var(--section-none))"
    assert winning("background", "p", {"notice", "notice--ok"}) == "var(--ok-soft)"


@pytest.mark.parametrize("shape", ["", "tag", "card", "panel"])
def test_a_section_keeps_its_colour_whatever_shape_it_takes(shape):
    """``--on-section`` is ink, which is the dark surface colour: a card that covers the section
    colour would hide its own text."""
    classes = {"section", "section--world"} | ({shape} if shape else set())
    assert winning("color", "div", classes) == "var(--on-section)"
    assert winning("background", "div", classes) == "var(--section-bg, var(--section-none))"


def test_every_section_on_the_sheet_shows_its_colour(renderer, tmp_path, capsys):
    pages, _ = render(renderer, tmp_path, capsys)
    found = re.findall(r'<(\w+)[^>]*\bclass="([^"]*)"', pages["components"])
    sections = [(tag, set(value.split())) for tag, value in found if "section" in value.split()]
    assert len(sections) >= 7
    for tag, classes in sections:
        value = winning("background", tag, classes)
        assert value == "var(--section-bg, var(--section-none))", sorted(classes)


def test_no_page_loads_anything_from_another_site(renderer, tmp_path, capsys):
    """EI-8: a third-party request would say that a private page was opened."""
    pages, _ = render(renderer, tmp_path, capsys)
    assert len(pages) > 20
    for name, html in pages.items():
        loads = re.findall(
            r"<(?!a\b|link\b|meta\b)\w+[^>]*\s(?:src|srcset|poster|data)=\"([^\"]*)", html
        )
        for link in re.findall(r"<link\b[^>]*>", html):
            if not re.search(r'rel="(?:canonical|alternate)"', link):
                loads += re.findall(r'href="([^"]*)', link)
        assert "/static/earbrief.css" in loads, name
        for url in loads:
            own = url.startswith((renderer.BASE + "/", "data:")) or re.match(r"/(?!/)", url)
            assert own, (name, url)
        assert "@import" not in html and "fonts.g" not in html, name


def test_the_component_sheet_is_not_a_route(renderer):
    from fastapi.testclient import TestClient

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
    for path in ("/components", "/components.html", "/static/components.html"):
        assert client.get(path).status_code == 404, path
    templates = ROOT / "src/earbrief/web/templates"
    assert not list(templates.rglob("*component*"))
