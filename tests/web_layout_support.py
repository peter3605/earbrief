"""Shared by the stylesheet tests (EAR-57, EAR-B41): the token blocks and the contrast list of
``docs/specs/web-layout.md``. No tests here.
"""

from __future__ import annotations

import re
from pathlib import Path

CSS_PATH = Path(__file__).resolve().parent.parent / "src/earbrief/web/static/earbrief.css"


def stylesheets() -> list[Path]:
    """``earbrief.css`` first, then the area files linked after it (decision 0033)."""
    return [CSS_PATH, *sorted(set(CSS_PATH.parent.rglob("*.css")) - {CSS_PATH})]


def all_css() -> str:
    """Every stylesheet's text, for the tests that hold a rule wherever it is written."""
    return "\n".join(sheet.read_text(encoding="utf-8") for sheet in stylesheets())


#: ``--on-X`` is read on ``X``.
ON_PAIRS = ("accent", "primary", "danger", "signal", "hero", "band", "closing")


def token_blocks(css: str | None = None) -> tuple[dict[str, str], dict[str, str]]:
    css = CSS_PATH.read_text(encoding="utf-8") if css is None else css
    blocks = re.findall(r":root\s*\{([^}]*)\}", css)
    assert len(blocks) == 2, "expected exactly a light and a dark :root block"
    parsed = [dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;", block)) for block in blocks]
    return parsed[0], parsed[1]


def contrast_pairs(tokens: dict[str, str]) -> list[tuple[str, str, float]]:
    """Every (foreground, background, minimum ratio) in the spec. Sections are found by name."""
    text = [(fg, bg) for fg in ("text", "muted", "faint", "accent") for bg in BACKGROUNDS]
    text += [("text", bg) for bg in ("notice", "danger-soft", "ok-soft", "accent-soft")]
    text += [(f"on-{name}", name) for name in ON_PAIRS]
    text += [("on-section", name) for name in sorted(tokens) if name.startswith("section-")]
    text += [("player-muted", "closing"), ("on-closing", "player-button")]
    controls = [("control", bg) for bg in BACKGROUNDS]
    controls += [("primary", bg) for bg in (*BACKGROUNDS, "hero", "band")]
    controls += [("surface", "control"), ("accent", "bg"), ("accent", "surface")]
    return [(fg, bg, 4.5) for fg, bg in text] + [(fg, bg, 3.0) for fg, bg in controls]


BACKGROUNDS = ("bg", "surface", "stage")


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


def unreadable(tokens: dict[str, str]) -> list[tuple[str, str, float]]:
    """The pairs that miss their minimum. A missing token is a ``KeyError``."""
    return [
        (fg, bg, round(ratio(tokens[fg], tokens[bg]), 2))
        for fg, bg, minimum in contrast_pairs(tokens)
        if ratio(tokens[fg], tokens[bg]) < minimum
    ]
