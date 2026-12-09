"""The episode's open: what it must say, the check, and the template (EAR-43).

Peter's first listening notes found the open unclear, with no audible handoff to
the first story. The model still writes the open, but code now requires three
things of it (``docs/specs/episode-structure.md``, "The open"):

1. the date, said the way a person says it (the month name and the day);
2. every section in the episode, named;
3. a last sentence that hands off to the first story by naming its section.

A failing open is replaced by :func:`template`, never sent back to the model
(EI-11: the morning comes first, and a retry is a paid call). The template
passes the check by construction, and a test holds it to that.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable, Sequence

#: Said at the start of every episode (EAR-62). Added in code where the open row is
#: written, after the check and the judge, so no model sees it and no reply changes.
AI_DISCLOSURE = "This briefing is written and read by AI."

#: The open's fallback. Everything the check asks for, in the plainest words.
TEMPLATE = (
    "Good morning. It's {date_spoken}, and this is your briefing. "
    "Today: {sections}. We start in {first}."
)
_ONES = [
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_ORDINAL_ONES = [
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
    "eleventh",
    "twelfth",
    "thirteenth",
    "fourteenth",
    "fifteenth",
    "sixteenth",
    "seventeenth",
    "eighteenth",
    "nineteenth",
]


def _day_words(day: int) -> list[str]:
    """The ways to say day 1-31 in words: cardinal and ordinal, hyphenated or spaced."""
    if day < 20:
        return [_ONES[day - 1], _ORDINAL_ONES[day - 1]]
    if day == 20:
        return ["twenty", "twentieth"]
    if day == 30:
        return ["thirty", "thirtieth"]
    tens = "twenty" if day < 30 else "thirty"
    unit = day % 10
    words = []
    for separator in ("-", " "):
        words += [
            f"{tens}{separator}{_ONES[unit - 1]}",
            f"{tens}{separator}{_ORDINAL_ONES[unit - 1]}",
        ]
    return words


def date_spoken(episode_date: dt.date) -> str:
    """The date as a person says it: ``Tuesday, December 1``."""
    return f"{episode_date:%A}, {episode_date:%B} {episode_date.day}"


def _names(text: str, name: str) -> bool:
    """Whether ``text`` contains ``name`` as whole words, ignoring case."""
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE) is not None


def _names_day(text: str, day: int) -> bool:
    digits = rf"(?<![\w-]){day}(?:st|nd|rd|th)?(?![\w-])"
    if re.search(digits, text):
        return True
    # A hyphen before the word would make "first" part of "twenty-first".
    return any(
        re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text, re.IGNORECASE)
        for word in _day_words(day)
    )


def _last_sentence(text: str) -> str:
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    return sentences[-1] if sentences else ""


def check(text: str, episode_date: dt.date, sections: Sequence[str]) -> str | None:
    """Why ``text`` is not an acceptable open for these sections, or None if it is.

    ``sections`` are the distinct sections in running order. The reason is one of
    ``no date``, ``missing section`` and ``no handoff``: it is logged, so it names
    no section and quotes no text.
    """
    if not (_names(text, f"{episode_date:%B}") and _names_day(text, episode_date.day)):
        return "no date"
    if not all(_names(text, section) for section in sections):
        return "missing section"
    if sections and not _names(_last_sentence(text), sections[0]):
        return "no handoff"
    return None


def disclosed(text: str) -> str:
    """``text`` with the AI disclosure in front, once: a text that has it is returned as is."""
    if text.startswith(AI_DISCLOSURE):
        return text
    return f"{AI_DISCLOSURE} {text}"


def join(items: Sequence[str]) -> str:
    """``a``, ``a and b``, ``a, b and c``."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def distinct(sections: Iterable[str]) -> list[str]:
    """The sections in the order they first appear."""
    return list(dict.fromkeys(sections))


def template(episode_date: dt.date, sections: Sequence[str]) -> str:
    """The open code writes when the model's fails the check, and when a reframe fails.

    ``sections`` is never empty: an episode with no story segment is not written.
    """
    return TEMPLATE.format(
        date_spoken=date_spoken(episode_date), sections=join(sections), first=sections[0]
    )
