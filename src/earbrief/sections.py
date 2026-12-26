"""Section labels: which section a story belongs to (design section 4, EAR-43).

Every story belongs to one section, chosen by code from ``config/sections.yaml``
and never by a model. The key is the story's source's first topic, a closed set
written in ``config/sources.yaml``; ``normalize``'s item topics are free-form model
output, so a fixed map over them would be a guess (decision 0003). A topic the map
does not know gets the file's ``default``, so a new source topic airs as "the
news" rather than failing a run (EI-11); ``tests/test_sections.py`` fails first.

Code speaks the label (``In sports: ``) before each story segment, after grounding
(:func:`earbrief.script._write`). Contract: ``docs/specs/episode-structure.md``.

Pages and the app show the same section as a key and a short label, from the file's
``display`` mapping (EAR-B42, ``docs/specs/story-sections.md``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import yaml

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "sections.yaml"
#: Used only when the file cannot say: a story built without a section.
FALLBACK_SECTION = "the news"
#: A display key is a public contract that pages style and apps match on.
_KEY = re.compile(r"[a-z]+")


def spoken(section: str) -> str:
    """The label spoken before a story segment, without its colon: ``In sports``.

    The one place the wording lives: the voicing path (:func:`earbrief.script.label`)
    and the judge's input (EAR-B33) both call it, so they cannot drift.
    """
    return f"In {section}"


@dataclass(frozen=True)
class SectionTag:
    """A section as pages and the app show it."""

    key: str
    label: str


@dataclass(frozen=True)
class Sections:
    by_topic: dict[str, str]
    default: str
    #: Section name to its display entry; the default section has none.
    display: dict[str, SectionTag] = field(default_factory=dict)

    def section(self, topic: str | None) -> str:
        """The section for a source topic, ``default`` when there is none or it is unmapped."""
        return self.by_topic.get(topic, self.default) if topic else self.default

    def tag(self, topic: str | None) -> SectionTag | None:
        """What to show for a source topic; None rather than the default when it is unmapped."""
        name = self.by_topic.get(topic) if topic else None
        return self.display.get(name) if name else None


def parse(document: str) -> Sections:
    """The map in ``document``. A missing or malformed key raises ``ValueError``."""
    loaded = yaml.safe_load(document)
    if not isinstance(loaded, dict):
        raise ValueError("sections file must be a mapping")
    mapping, default = loaded.get("sections"), loaded.get("default")
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError("sections file needs a non-empty 'sections' mapping")
    if not isinstance(default, str) or not default.strip():
        raise ValueError("sections file needs a 'default' section name")
    if not all(isinstance(k, str) and isinstance(v, str) and v.strip() for k, v in mapping.items()):
        raise ValueError("every topic and section in the sections file must be a string")
    return Sections(dict(mapping), default.strip(), _parse_display(loaded.get("display")))


def _parse_display(display: object) -> dict[str, SectionTag]:
    if display is None:
        return {}
    if not isinstance(display, dict):
        raise ValueError("the sections file's 'display' must be a mapping")
    tags = {}
    for name, entry in display.items():
        key, label = (
            (entry.get("key"), entry.get("label")) if isinstance(entry, dict) else (None, None)
        )
        if not (
            isinstance(name, str)
            and isinstance(key, str)
            and _KEY.fullmatch(key)
            and isinstance(label, str)
            and label.strip()
        ):
            raise ValueError("every display entry in the sections file needs a key and a label")
        tags[name] = SectionTag(key, label.strip())
    return tags


@cache
def load(path: Path = DEFAULT_PATH) -> Sections:
    """The sections in ``path``, read once per process."""
    return parse(path.read_text(encoding="utf-8"))
