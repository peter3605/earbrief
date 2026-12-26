"""EAR-57: the shared layout, the stylesheet, and the structural accessibility checks.

Pages are rendered by ``scripts/render-pages.py`` (fake data, rolled back) with valid credentials.
"""

from __future__ import annotations

import importlib.util
import mimetypes
import re
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from web_layout_support import (
    all_css,
    contrast_pairs,
    hex_rgb,
    ratio,
    stylesheets,
    token_blocks,
    unreadable,
)

ROOT = Path(__file__).resolve().parent.parent
CSS_PATH = ROOT / "src/earbrief/web/static/earbrief.css"
INDEXABLE = {"index", "index_off", "how_it_works", "privacy", "terms"}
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
        "index_off",
        "how_it_works",
        "privacy",
        "terms",
        "account_deleted",
        "account_feed_off",
        "signin_error",
        "signin_off",
        "signin",
        "signin_sent",
        "signin_confirm",
        "signin_notice",
        "waitlist",
        "waitlist_error",
        "waitlist_done",
        "account",
        "account_mix",
        "account_mix_empty",
        "account_mix_error",
        "account_mix_imported",
        "account_feed",
        "account_feed_link",
        "account_delete",
        "account_settings",
        "account_queued",
        "account_plain",
        "account_no_chapters",
        "feedback",
        "player",
        "admin",
        "metrics",
        "admin_listeners",
        "setup",
        "onboarding_topics_empty",
        "onboarding_topics",
        "onboarding_topics_error",
        "onboarding_subscribe",
        "onboarding_subscribe_again",
        "onboarding_subscribe_off",
    }
    assert expected <= set(pages)


#: Every page the accessibility checks read.
PAGE_NAMES = sorted(
    INDEXABLE
    | {
        "account_deleted",
        "account_feed_off",
        "signin_error",
        "signin_off",
        "signin",
        "account",
        "account_mix",
        "account_mix_empty",
        "account_mix_error",
        "account_mix_imported",
        "account_feed",
        "account_feed_link",
        "account_delete",
        "account_settings",
        "account_queued",
        "account_plain",
        "account_no_chapters",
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
        "onboarding_topics_empty",
        "onboarding_topics",
        "onboarding_topics_error",
        "onboarding_subscribe",
        "onboarding_subscribe_again",
        "onboarding_subscribe_off",
        "components",
    }
)


@pytest.mark.parametrize("name", PAGE_NAMES)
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


def test_contrast_pairs_meet_wcag():
    for label, tokens in zip(("light", "dark"), token_blocks(), strict=True):
        assert unreadable(tokens) == [], label


def test_an_unreadable_new_section_fails_the_contrast_check():
    light, _ = token_blocks()
    assert unreadable({**light, "section-new": "#333355"}) == [
        ("on-section", "section-new", round(ratio(light["on-section"], "#333355"), 2))
    ]


def test_no_fixed_width_over_343px():
    css = all_css()
    for match in re.finditer(r"(?<![-\w])(?:min-)?width:\s*(\d+(?:\.\d+)?)px", css):
        assert float(match.group(1)) <= 343, match.group(0)


# ── Admin accessibility (EAR-57b) ──────────────────────────────────────────

# Chart tokens that are decoration, not data marks.
DECORATIVE_CHART_TOKENS = {"grid"}


def metrics_tokens() -> tuple[dict[str, str], dict[str, str]]:
    """The `.page--metrics` tokens as they apply in light and in dark (dark overrides light)."""
    css = all_css()
    light_block = re.search(r"^\.page--metrics\s*\{([^}]*)\}", css, re.M).group(1)
    dark_block = re.search(
        r"@media \(prefers-color-scheme: dark\)\s*\{\s*\.page--metrics\s*\{([^}]*)\}", css
    ).group(1)
    pattern = r"--([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;"
    light = dict(re.findall(pattern, light_block))
    dark = {**light, **dict(re.findall(pattern, dark_block))}
    return light, dark


def test_metrics_chart_marks_reach_3_to_1():
    root_light, root_dark = token_blocks()
    light, dark = metrics_tokens()
    marks = set(light) - DECORATIVE_CHART_TOKENS
    assert marks >= {"series-1", "series-2", "good", "serious", "critical", "none"}
    for label, tokens, root in (("light", light, root_light), ("dark", dark, root_dark)):
        for name in marks:
            for bg in ("bg", "surface"):
                assert ratio(tokens[name], root[bg]) >= 3, (label, name, bg)


def test_metrics_svgs_have_names_and_ids_are_unique(pages):
    html = pages["metrics"]
    ids = re.findall(r'\bid="([^"]*)"', html)
    assert len(ids) == len(set(ids))
    svgs = re.findall(r"<svg\b[^>]*\brole=\"img\"[^>]*>", html)
    assert len(svgs) >= 8, "every chart should render in the seeded page"
    for tag in svgs:
        label = re.search(r'\baria-label="([^"]+)"', tag)
        by = re.search(r'\baria-labelledby="([^"]+)"', tag)
        assert label or by, tag
        if label:
            assert label.group(1).strip()
        else:
            assert all(i in ids for i in by.group(1).split()), tag


def test_admin_waitlist_table_has_no_empty_header(pages):
    html = pages["admin"]
    assert "Waiting list" in html
    headers = re.findall(r"<th\b[^>]*>(.*?)</th>", html, re.S)
    assert headers
    for th in headers:
        assert re.sub(r"<[^>]*>", "", th).strip(), th


# ── EAR-57b, added by the tester ───────────────────────────────────────────


def test_metrics_tokens_all_parse_and_dark_adds_none_unchecked():
    """No `.page--metrics` token escapes the 3:1 check by its format or by being dark-only."""
    css = all_css()
    light_block = re.search(r"^\.page--metrics\s*\{([^}]*)\}", css, re.M).group(1)
    dark_block = re.search(
        r"@media \(prefers-color-scheme: dark\)\s*\{\s*\.page--metrics\s*\{([^}]*)\}", css
    ).group(1)
    light, _ = metrics_tokens()
    for block in (light_block, dark_block):
        declared = re.findall(r"--([\w-]+)\s*:", block)
        parsed = re.findall(r"--([\w-]+):\s*#[0-9a-fA-F]{6}\s*;", block)
        assert sorted(declared) == sorted(parsed), "a token is not a 6-digit hex colour"
        assert set(declared) <= set(light), "a dark-only token is not checked"


def test_metrics_chart_mark_rules_use_checked_tokens():
    """Every fill or stroke on an `svg.chart` mark comes from a token the 3:1 test checks."""
    css = all_css()
    light, _ = metrics_tokens()
    checked = set(light) - DECORATIVE_CHART_TOKENS
    # Decoration and text: the grid, the axis base line and the axis labels.
    exempt = DECORATIVE_CHART_TOKENS | {"rule", "muted"}
    rules = re.findall(r"^svg\.chart[^{]*\{([^}]*)\}", css, re.M)
    used = set()
    for body in rules:
        for prop, value in re.findall(r"\b(fill|stroke)\s*:\s*([^;]+);", body):
            value = value.strip()
            if value in {"none", "transparent"}:
                continue
            var = re.fullmatch(r"var\(--([\w-]+)\)", value)
            assert var, f"{prop}: {value} is not a token"
            used.add(var.group(1))
    assert used - exempt, "no mark rules found"
    assert used - exempt <= checked, used - exempt - checked


def test_metrics_chart_names_are_unique_and_hold_no_data_numbers(pages):
    html = pages["metrics"]
    names = [unescape(n) for n in re.findall(r'<svg\b[^>]*\baria-label="([^"]*)"', html)]
    assert len(names) >= 8
    assert len(names) == len(set(names)), "two charts share a name"
    for name in names:
        # The fixed 30-day window is part of the page's own wording; no other number is allowed.
        assert not re.search(r"[\d%$¢]", name.replace("30 days", "")), name


# ── Chart colour and hover (EAR-B35) ───────────────────────────────────────


def _oklab(value: str) -> tuple[float, float, float]:
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(c) for c in hex_rgb(value))
    lc = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (
        0.2104542553 * lc + 0.7936177850 * m - 0.0040720468 * s,
        1.9779984951 * lc - 2.4285922050 * m + 0.4505937099 * s,
        0.0259040371 * lc + 0.7827717662 * m - 0.8086757660 * s,
    )


def oklab_distance_and_hue_gap(a: str, b: str) -> tuple[float, float]:
    import math

    la, aa, ba = _oklab(a)
    lb, ab, bb = _oklab(b)
    dist = math.dist((la, aa, ba), (lb, ab, bb))
    gap = abs(math.degrees(math.atan2(ba, aa)) - math.degrees(math.atan2(bb, ab))) % 360
    return dist, min(gap, 360 - gap)


def test_serious_is_amber_and_passes_3_to_1():
    root_light, root_dark = token_blocks()
    light, dark = metrics_tokens()
    assert light["serious"] == "#b06f00"
    for tokens, root in ((light, root_light), (dark, root_dark)):
        for bg in ("bg", "surface"):
            assert ratio(tokens["serious"], root[bg]) >= 3


def test_serious_is_clearly_apart_from_critical():
    light, dark = metrics_tokens()
    for label, tokens in (("light", light), ("dark", dark)):
        dist, gap = oklab_distance_and_hue_gap(tokens["serious"], tokens["critical"])
        assert dist >= 0.12, (label, dist)
        assert gap >= 30, (label, gap)
    # The helper rejects the old colour.
    dist, gap = oklab_distance_and_hue_gap("#d0642c", "#dc3c3d")
    assert dist < 0.12 and gap < 30


def test_chart_hover_draws_an_outline_and_changes_no_opacity():
    css = all_css()
    root_light, root_dark = token_blocks()
    hover_strokes = []
    for selector, body in re.findall(r"^(svg\.chart[^{]*)\{([^}]*)\}", css, re.M):
        if ":hover" in selector or ":focus" in selector:
            assert "opacity" not in body, selector
            m = re.search(r"\bstroke\s*:\s*var\(--([\w-]+)\)", body)
            if m:
                hover_strokes.append(m.group(1))
    assert hover_strokes, "no hover rule sets a stroke"
    for name in hover_strokes:
        for root in (root_light, root_dark):
            colour = root.get(name)
            assert colour, name
            for bg in ("bg", "surface"):
                assert ratio(colour, root[bg]) >= 3, (name, bg)


# ── EAR-B35, added by the tester ───────────────────────────────────────────

PUBLISHING_STATUSES = {"on-time", "late", "missed", "not-yet"}


def chart_hover_outline_targets(css: str) -> set[str]:
    """Classes that an `svg.chart g.mark:hover` rule with a stroke outlines."""
    targets: set[str] = set()
    for selector, body in re.findall(r"^(svg\.chart[^{]*)\{([^}]*)\}", css, re.M):
        if not re.search(r"\bstroke\s*:", body):
            continue
        for part in selector.split(",") if ":is(" not in selector else [selector]:
            m = re.search(r"g\.mark:hover\s+(.*)$", part.strip())
            if not m:
                continue
            target = m.group(1).strip()
            inner = re.fullmatch(r":is\(([^)]*)\)", target)
            items = inner.group(1).split(",") if inner else [target]
            items = [i.strip() for i in items]
            targets |= {i.lstrip(".") for i in items if re.fullmatch(r"\.[\w-]+", i)}
    return targets


def test_chart_hover_outline_covers_every_mark_shape(pages):
    """The outline reaches the publishing chart's status cells, not only the plain bars."""
    css = all_css()
    targets = chart_hover_outline_targets(css)
    # Every status the publishing chart can draw, whether or not the seeded page shows it.
    assert targets >= PUBLISHING_STATUSES, PUBLISHING_STATUSES - targets
    # Every visible shape actually rendered inside a chart mark on the seeded page.
    rendered: set[str] = set()
    for group in re.findall(r'<g class="mark">(.*?)</g>', pages["metrics"], re.S):
        for cls in re.findall(r'<(?:rect|path)\b[^>]*\bclass="([^"]+)"', group):
            rendered |= set(cls.split()) - {"hit"}
    assert {"bar"} <= rendered and rendered & PUBLISHING_STATUSES, rendered
    assert rendered <= targets, rendered - targets


def test_chart_hover_keeps_the_fill():
    """The hover rule outlines the mark; it does not change its fill, filter or visibility."""
    css = all_css()
    for selector, body in re.findall(r"^(svg\.chart[^{]*)\{([^}]*)\}", css, re.M):
        if ":hover" in selector or ":focus" in selector:
            for prop in ("fill", "opacity", "fill-opacity", "filter", "visibility"):
                assert not re.search(rf"(?<![\w-]){prop}\s*:", body), (selector, prop)
            width = re.search(r"\bstroke-width\s*:\s*([\d.]+)(px)?\s*;", body)
            assert width and 1 <= float(width.group(1)) <= 2, selector


# ── The redesign (EAR-B41) ─────────────────────────────────────────────────

SPEC_PATH = ROOT / "docs/specs/web-layout.md"
SECTIONS = ("world", "business", "tech", "science", "sports")


def spec_tokens() -> tuple[dict[str, str], dict[str, str]]:
    """The spec's token table as (light, dark)."""
    light: dict[str, str] = {}
    dark: dict[str, str] = {}
    for line in SPEC_PATH.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not line.startswith("| `--") or len(cells) < 3:
            continue
        names = re.findall(r"`--([\w-]+)`", cells[0])
        lights = re.findall(r"`(#[0-9A-Fa-f]{6})`", cells[1])
        darks = lights if cells[2] == "same" else re.findall(r"`(#[0-9A-Fa-f]{6})`", cells[2])
        assert len(names) == len(lights) == len(darks), line
        light.update(zip(names, lights, strict=True))
        dark.update(zip(names, darks, strict=True))
    return light, dark


def test_every_token_has_the_specs_value_in_light_and_dark():
    spec_light, spec_dark = spec_tokens()
    assert len(spec_light) > 35
    for spec, tokens in zip((spec_light, spec_dark), token_blocks(), strict=True):
        assert {k: v.upper() for k, v in tokens.items()} == {k: v.upper() for k, v in spec.items()}


def stylesheet() -> str:
    return re.sub(r"/\*.*?\*/", "", all_css(), flags=re.S)


def declarations() -> list[tuple[str, str, str]]:
    """Every (selector, property, value) outside the token and metrics token blocks."""
    found = []
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", stylesheet()):
        selector = selector.strip()
        if selector in {":root", ".page--metrics"}:
            continue
        for declaration in body.split(";"):
            prop, _, value = declaration.partition(":")
            if value:
                found.append((selector, prop.strip(), value.strip()))
    return found


COLOUR = re.compile(
    r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|color-mix)\(|"
    r"(?<![-\w])(?:white|black|red|green|blue|yellow|orange|purple|pink|gr[ae]y|silver|navy)(?![-\w])"
)


def test_no_colour_is_written_outside_the_token_blocks():
    found = declarations()
    assert len(found) > 200
    for selector, prop, value in found:
        if prop not in {"src", "content", "font-family", "white-space"}:
            assert not COLOUR.search(value), (selector, prop, value)
    for bad in ("#fff", "1px solid white", "rgb(0 0 0)"):
        assert COLOUR.search(bad)


def rule(selector: str) -> str:
    """The declarations of every block whose selector is exactly ``selector``."""
    return ";".join(f"{p}: {v}" for s, p, v in declarations() if s == selector)


def test_a_section_is_neutral_unless_its_name_is_known():
    base = rule(".section")
    assert "background: var(--section-bg, var(--section-none))" in base
    assert "color: var(--on-section)" in base
    assert "--section-bg: initial" in base  # a nested section does not inherit a colour
    used = {}
    for name in SECTIONS:
        assert rule(f".section--{name}") == f"--section-bg: var(--section-{name})"
        used[name] = token_blocks()[0][f"section-{name}"]
    assert len({*used.values(), token_blocks()[0]["section-none"]}) == len(SECTIONS) + 1
    named = set(re.findall(r"\.section--([\w-]+)", stylesheet()))
    assert named == set(SECTIONS)
    assert "outline-color: var(--on-section)" in rule(".section :focus-visible")


def test_every_component_is_on_the_sheet(pages):
    page = parse(pages["components"])
    classes = {c for _, a in page.tags for c in (a.get("class") or "").split()}
    wanted = {
        "button", "button--primary", "button--quiet", "button--danger", "button--signal",
        "button--large", "field", "field--large", "field__hint", "switch", "section", "tag",
        "panel", "card", "notice", "notice--ok", "notice--warn", "notice--error",
        "table-wrap", "thumbs", "chapters", "visually-hidden", "skip-link", "site-header",
        "site-footer", "wordmark", "legal-links",
        *(f"section--{name}" for name in SECTIONS),
    }  # fmt: skip
    assert wanted <= classes, wanted - classes
    switches = [(t, a) for t, a in page.tags if a.get("role") == "switch"]
    states = {(t, "checked" in a, "disabled" in a) for t, a in switches if t == "input"}
    states |= {
        (t, a.get("aria-checked") == "true", "disabled" in a) for t, a in switches if t == "button"
    }
    assert states == {(t, on, off) for t in ("input", "button") for on in (True, False)
                      for off in (True, False)}  # fmt: skip
    assert any(a.get("aria-current") == "page" for _, a in page.tags)


def test_switch_shows_state_by_position_and_survives_forced_colours():
    off = rule("input.switch[type=checkbox][role=switch]")
    on = rule("input.switch[type=checkbox][role=switch]:checked")
    assert "var(--surface) 13px" in off and "var(--control) padding-box" in off
    assert "var(--on-primary) 13px" in on and "var(--primary) padding-box" in on
    assert "circle at 17px" in off and "circle at 43px" in on
    assert "width: 60px" in rule("button.switch[role=switch]::before")
    assert "left: 4px" in rule("button.switch[role=switch]::after")
    assert "left: 30px" in rule('button.switch[role=switch][aria-checked="true"]::after')
    assert "forced-color-adjust: none" in rule(".switch")


def test_focus_motion_and_target_sizes():
    assert "outline: 3px solid var(--accent)" in rule(":focus-visible")
    # Nothing turns the ring off; the footer and sections only recolour it.
    for selector, prop, value in declarations():
        if prop in {"outline", "outline-width", "outline-style"}:
            assert value not in {"0", "none"}, selector
    assert "outline-color: var(--on-closing)" in rule(".site-footer :focus-visible")
    for selector, prop, value in declarations():
        if prop == "transition" and value != "none !important":
            times = [float(t) for t in re.findall(r"(\d*\.?\d+)s\b", value)]
            assert times and max(times) < 0.2, (selector, value)
        assert prop != "animation" or value == "none !important", selector
    reduced = re.search(r"prefers-reduced-motion: reduce\)\s*\{(.*?)\}", stylesheet(), re.S)
    assert "transition: none !important" in reduced.group(1)
    for selector, height in [
        (".button,\nbutton", 48),
        ("summary", 44),
        (".site-footer a", 44),
        (".site-header nav a,\n.site-header nav button", 44),
        (".wordmark", 44),
        ("button.switch[role=switch]", 44),
        (".skip-link", 44),
    ]:
        assert f"min-height: {height}px" in rule(selector), selector
    assert "height: 44px" in rule("input.switch[type=checkbox][role=switch]")


def test_step_one_heading_is_as_large_as_step_twos(pages):
    assert '<h1 class="onboard-title">' in pages["onboarding_topics"]
    size = "font-size: clamp(2.25rem, 4.4vw, 3rem)"
    assert size in rule("h1") and size in rule(".page--wide h1.onboard-title")


def test_topic_tick_boxes_are_drawn_and_give_way_to_forced_colours():
    box = rule(".topic-cards .topic-card input")
    assert "appearance: none" in box and "border-radius: 50%" in box
    assert "border: 2px solid var(--control)" in box
    assert "appearance: auto" in box  # the forced-colours block restores the system's box
    assert "background: var(--on-section)" in rule(".topic-cards .topic-card input:checked")
    tick = rule(".topic-cards label.topic-card:has(> input:checked)::after")
    assert "border-width: 0 2px 2px 0" in tick and "content: none" in tick
    css = stylesheet()
    assert css.index("@supports selector(:has(*))") < css.index(".topic-cards .topic-card input {")


def test_onboarding_spacing_and_sizes(pages):
    card = rule(".topic-cards label.topic-card")
    # The shared height is the side-by-side layout's only; text stays at the top of the card.
    wide = re.search(r"@media \(min-width: 48rem\) \{\s*\.topic-cards[^}]*\}[^}]*\}", stylesheet())
    assert "min-height: 116px" in wide[0] and "align-content: start" in card
    assert card.count("min-height") == 1 and "align-self: end" not in stylesheet()
    assert "max-height: 6rem" in rule(".episode__stack li")
    # No height is held open for one or two blocks; three or more fill the 16rem between them.
    assert "min-height" not in rule(".episode__stack")
    assert "min-height: 16rem" in rule(".episode__stack:not(.is-short)")
    short = rule(".episode__stack.is-short li")
    assert "flex: none" in short and "min-height: 6rem" in short
    assert 'classList.toggle("is-short", count < 3)' in pages["onboarding_topics"]
    assert "padding: 0 0 .5rem" in rule(".topic-group legend")
    assert "onboard__zone" not in stylesheet() + pages["onboarding_topics"]
    assert "margin: 1rem 0" in rule(".done-row")
    for name in ("onboarding_subscribe", "onboarding_subscribe_again", "onboarding_subscribe_off"):
        assert '<p class="done-row">' in pages[name], name


def test_fonts_are_served_as_woff2_without_a_system_mime_table(monkeypatch):
    renderer = load_renderer()
    from earbrief.web import create_app
    from earbrief.web.app import WebConfig

    mimetypes.init()
    monkeypatch.delitem(mimetypes.types_map, ".woff2", raising=False)
    config = WebConfig(
        feed_token="f" * 30,
        public_base_url=renderer.BASE,
        audio_dir=ROOT,
        listen_salt="s" * 30,
        admin_token="a" * 30,
    )
    client = TestClient(create_app(config))
    urls = re.findall(r'url\("([^"]+)"\)', CSS_PATH.read_text(encoding="utf-8"))
    assert len(urls) == 2
    for url in urls:
        response = client.get(url)
        assert response.status_code == 200, url
        assert response.headers["content-type"] == "font/woff2", url
        assert response.content[:4] == b"wOF2"
    licence = client.get("/static/fonts/OFL.txt")
    assert "SIL Open Font License" in licence.text


def test_the_renderer_copies_the_fonts(tmp_path):
    load_renderer().render(tmp_path)
    assert {p.name for p in (tmp_path / "static/fonts").iterdir()} == {
        "OFL.txt",
        "schibsted-grotesk-latin.woff2",
        "schibsted-grotesk-latin-ext.woff2",
    }


# ── EAR-B41 fix round 1: faults seen in the screenshots ────────────────────
# These read the stylesheet; the suite has no browser to measure the layout in.


def test_a_chapter_row_gives_the_headline_the_width_and_opens_below_it(pages):
    # A row holds only the headline and its length; the reasons and ratings are the disclosure's
    # body, so nothing beside the headline squeezes it on a narrow window.
    row = rule(".chapters .queue__row")
    assert "display: flex" in row and "width: 100%" in row and "min-height: 72px" in row
    assert "flex: 1" in rule(".queue__title") and "min-width: 0" in rule(".queue__title")
    opening = re.compile(
        r'<details class="why">\s*<summary class="queue__row">'
        r'<span class="queue__title">[^<]*</span>\s*<time class="queue__length">[^<]*</time>'
        r'</summary>\s*<div class="queue__more">'
    )
    for name in ("account", "player"):
        summaries = re.findall(r"<summary[^>]*\bqueue__row\b", pages[name])
        assert summaries and len(opening.findall(pages[name])) == len(summaries), name
    # A flex or grid disclosure would set the opened body beside the headline, not below it.
    disclosure = re.compile(r"\.chapters\b.*\bdetails(\[[^\]]*\]|[.:][\w-]+)*$")
    assert not [
        (selector, value)
        for selector, prop, value in declarations()
        if prop == "display" and any(disclosure.search(p.strip()) for p in selector.split(","))
    ]


def test_the_footer_uses_the_headers_inner_box():
    # A wide page's content shares the same left and right edge as the two.
    for selector in (".site-header__inner", ".legal-links", ".page--wide"):
        body = rule(selector)
        margins = rule(".page") if selector == ".page--wide" else body
        assert "max-width: 76rem" in body and "margin: 0 auto" in margins, selector
        assert "padding-left: 2rem;padding-right: 2rem" in body, selector
    assert "padding: .75rem 1rem" in rule(".site-header__inner")
    assert "padding: 1.5rem 1rem 2rem" in rule(".legal-links")
    assert "padding" not in rule(".site-footer")


def test_placeholder_text_is_muted_at_full_strength_and_contrast_checked():
    assert rule("::placeholder") == "color: var(--muted);opacity: 1"
    for tokens in token_blocks():
        assert ("muted", "surface", 4.5) in contrast_pairs(tokens)


def test_tabular_figures_are_only_on_numbers_and_times():
    tabular = {
        part.strip()
        for selector, prop, value in declarations()
        if prop == "font-variant-numeric" and value == "tabular-nums"
        for part in selector.split(",")
    }
    assert tabular == {"time", ".num", ".page--metrics .headline"}
    assert rule("::marker") == "font-variant-numeric: normal"


def test_sign_out_sits_in_line_with_the_nav_links():
    items = rule(".site-header nav a,\n.site-header nav button")
    assert "border: 0" in items and "padding: 0 0 3px" in items
    assert "line-height: 1.5" in items
    assert "display: flex" in rule(".site-header nav form")
    assert "padding-bottom: 0" in rule('.site-header nav a[aria-current="page"]')


def test_a_link_button_in_the_footer_keeps_the_button_height():
    assert rule(".site-footer a.button:not(.button--large)") == "min-height: 48px"


# ── EAR-B41 fix round 2 ────────────────────────────────────────────────────


def test_a_table_wrapper_contains_its_hidden_headings():
    # .visually-hidden is absolute: without a positioned wrapper it escapes the sideways scroll
    # and widens the whole page.
    assert "position: absolute" in rule(".visually-hidden")
    body = rule(".table-wrap")
    assert "position: relative" in body and "overflow-x: auto" in body


def test_a_count_in_a_heading_does_not_take_the_headings_weight_or_tracking():
    selector = ":is(h1, h2, h3) :is(small, .muted)"
    assert rule(selector) == "font-weight: 600;letter-spacing: normal"


# ── One shared stylesheet and a file per large area (decision 0033) ────────

PAGE_CSS_BUDGET = 32 * 1024


def linked_sheets(html: str) -> list[str]:
    return [a["href"] for t, a in parse(html).tags if t == "link" and a.get("rel") == "stylesheet"]


def classes_used(html: str) -> set[str]:
    """The classes in the markup, and those the page's own scripts put on."""
    used = {c for _, a in parse(html).tags for c in (a.get("class") or "").split()}
    for script in re.findall(r"<script[^>]*>(.*?)</script>", html, re.S):
        used |= set(re.findall(r"classList\.(?:add|toggle)\(\s*[\"']([\w-]+)", script))
        for names in re.findall(r"className\s*=\s*[\"']([^\"']*)", script):
            used |= set(names.split())
    return used


def classes_defined(href: str) -> set[str]:
    path = CSS_PATH.parent / href.removeprefix("/static/")
    css = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
    selectors = " ".join(re.findall(r"([^{};]+)\{", css))
    return set(re.findall(r"\.([A-Za-z_][\w-]*)", selectors))


def unstyled(html: str, links: list[str]) -> set[str]:
    """Classes the page uses that some stylesheet defines and none of ``links`` does."""
    anywhere = set().union(*(classes_defined(f"/static/{p.name}") for p in stylesheets()))
    linked = set().union(*(classes_defined(href) for href in links))
    return (classes_used(html) & anywhere) - linked


@pytest.mark.parametrize("name", PAGE_NAMES)
def test_a_page_links_its_stylesheets_within_the_budget(pages, name):
    links = linked_sheets(pages[name])
    assert links[0] == "/static/earbrief.css"
    assert len(links) == len(set(links))
    files = [CSS_PATH.parent / href.removeprefix("/static/") for href in links]
    assert all(href.startswith("/static/") for href in links), links
    assert all(f.is_file() for f in files), links
    assert sum(f.stat().st_size for f in files) < PAGE_CSS_BUDGET, links


@pytest.mark.parametrize("name", PAGE_NAMES)
def test_a_page_links_the_stylesheet_of_every_class_it_uses(pages, name):
    html = pages[name]
    links = linked_sheets(html)
    assert not unstyled(html, links), (name, unstyled(html, links))
    # Dropping any area file it links would be noticed, so it links none it has no use for.
    for href in links[1:]:
        assert unstyled(html, [other for other in links if other != href]), (name, href)


def test_every_area_file_is_linked_and_keeps_to_rules(pages):
    linked = {href for name in PAGE_NAMES for href in linked_sheets(pages[name])}
    assert linked == {f"/static/{sheet.name}" for sheet in stylesheets()}
    for sheet in stylesheets()[1:]:
        css = re.sub(r"/\*.*?\*/", "", sheet.read_text(encoding="utf-8"), flags=re.S)
        for banned in (":root", "@import", "url("):
            assert banned not in css, (sheet.name, banned)


def test_the_renderer_copies_every_stylesheet(tmp_path):
    load_renderer().render(tmp_path)
    for sheet in stylesheets():
        assert (tmp_path / "static" / sheet.name).read_bytes() == sheet.read_bytes()
