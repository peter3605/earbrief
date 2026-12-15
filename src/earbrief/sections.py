"""Section labels: which section a story belongs to (design section 4, EAR-43).

Every story belongs to one section, chosen by code from ``config/sections.yaml``
and never by a model. The key is the story's source's first topic, a closed set
written in ``config/sources.yaml``; ``normalize``'s item topics are free-form model
output, so a fixed map over them would be a guess (decision 0003). A topic the map
does not know gets the file's ``default``, so a new source topic airs as "the
news" rather than failing a run (EI-11); ``tests/test_sections.py`` fails first.

Code speaks the label (``In sports: ``) before each story segment, after grounding
(:func:`earbrief.script._write`). Contract: ``docs/specs/episode-structure.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "sections.yaml"
#: Used only when the file cannot say: a story built without a section.
FALLBACK_SECTION = "the news"


def spoken(section: str) -> str:
    """The label spoken before a story segment, without its colon: ``In sports``.

    The one place the wording lives: the voicing path (:func:`earbrief.script.label`)
    and the judge's input (EAR-B33) both call it, so they cannot drift.
    """
    return f"In {section}"


@dataclass(frozen=True)
class Sections:
    by_topic: dict[str, str]
    default: str

    def section(self, topic: str | None) -> str:
        """The section for a source topic, ``default`` when there is none or it is unmapped."""
        return self.by_topic.get(topic, self.default) if topic else self.default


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
    return Sections(dict(mapping), default.strip())


@cache
def load(path: Path = DEFAULT_PATH) -> Sections:
    """The sections in ``path``, read once per process."""
    return parse(path.read_text(encoding="utf-8"))
