"""Grounding: check a written segment against its own story (design section 7, stage 5).

Goal G3 is that every factual claim traces to a source, and the prompt asking
nicely is not a guarantee. So these are plain functions of a segment and the
story it was written from, with four checks:

- **Numbers exact-match** the story's payload. The voice guide tells the host to
  say numbers aloud ("three point one percent", "twenty-four to seventeen"), so
  numbers are compared as values, whichever way each side wrote them.
- **Entities fuzzy-match** the payload. A capitalized run in the text has to be
  found there, allowing for a surname alone, a plural or an acronym. A curly
  apostrophe matches a straight one, the lowercase tail of a compound
  ("Nvidia-related") is not part of the name, and a sentence may open on an
  inflected common word ("Taken", "Details", "Regional"), see
  :func:`_common_word`. A few common-knowledge names count when the entry
  names what they stand for ("American" for its "U.S.", "Capitol Hill" for its
  Congress), see :data:`_GENERIC_NAMES`, a country counts for the entry's
  adjective ("China" for its "Chinese"), and an acronym may stand for the
  entry's lowercase phrase ("AR" for "augmented reality"). A nationality or
  country the entry does not name ("Brazilian" for a footballer it never
  places, "American" for a story it only sets in the U.S.) is still rejected:
  it is a fact from the model's own knowledge, which the script prompt forbids.
- **Attribution.** A ``needs_attribution`` segment has to name the outlet, on
  its own rather than inside a longer name ("Mercedes Formula 1" does not
  credit the outlet Formula 1). A wire service may go by either name ("the
  Associated Press" for "AP"), see :data:`_OUTLET_ALIASES`. A story with a
  ``cites_source`` has to credit that outlet, whatever ``needs_attribution``
  says: crediting only the outlet that carried it is a misattribution. An
  outlet named by one dictionary word ("Science") counts only capitalized.
- **Credits.** A segment may credit ("X is reporting", "according to X", "X
  says") only the story's outlets or a name the story itself contains. Crediting
  an outlet the story does not come from is a fabricated source. A wire
  service the entry names counts by its other name too.
- **Speculation.** A segment may hedge ("could signal", "is likely to", "may
  have to") only when its story's own entry is tentative or is an argument
  (analysis or opinion). A hedge on a plain report is the host guessing at
  what comes next, which is a claim no source made.
- **Length.** ``est_seconds`` is within 25% of the per-segment budget, and the
  word count does not exceed it, since ``est_seconds`` is only the model's own
  claim about its text.

What this deliberately leaves alone:

- A bare "one" is not a number. It is too often a pronoun ("one of the").
- Spoken ordinals ("the third time") are not numbers either, unless they end a
  run of number words: "three hundredth" is 300 and "twenty-first" is 21, so an
  entry's "300th" grounds the first and not "four hundredth". An entry's own
  ordinal does ground its cardinal, as its digits would: "eighth title" (like
  "8th") grounds "eight titles".
- "About two thirds" is allowed for a percentage within two points of it, which
  the voice guide asks for. Every other number is exact: "about forty" does not
  ground a payload's 41.

These rules favor rejecting: a false rejection costs one segment and shows up
in the logged rate, while a false pass puts an invented fact on air.
"""

from __future__ import annotations

import gzip
import math
import re
from collections.abc import Container, Iterator, Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from fractions import Fraction
from functools import cache
from pathlib import Path
from typing import Protocol

#: Speaking rate used for any estimate from word count. 150 words a minute is a
#: normal broadcast pace.
WORDS_PER_SECOND = 2.5
#: The per-segment budget (section 7's ``profile.length_budget_s`` default). Not
#: to be confused with ``ScriptConfig.length_budget_s``, the whole episode.
SEGMENT_BUDGET_S = 70
BUDGET_TOLERANCE = 0.25
MIN_BUDGET_SECONDS = math.ceil(SEGMENT_BUDGET_S * (1 - BUDGET_TOLERANCE))
MAX_BUDGET_SECONDS = math.floor(SEGMENT_BUDGET_S * (1 + BUDGET_TOLERANCE))
#: The same budget in words, which is what a model can count. Text inside this
#: range reads inside the budget by :func:`spoken_seconds`.
MIN_BUDGET_WORDS = math.ceil(MIN_BUDGET_SECONDS * WORDS_PER_SECOND)
MAX_BUDGET_WORDS = math.floor(MAX_BUDGET_SECONDS * WORDS_PER_SECOND)

#: High enough that Austria does not match Australia (0.875).
FUZZY_MATCH = 0.9
#: How far a spoken fraction may sit from a percentage in the payload.
FRACTION_POINTS = 2


class StoryFacts(Protocol):
    """What a segment may draw on. :class:`earbrief.script.Pick` is one."""

    @property
    def title(self) -> str: ...
    @property
    def summary(self) -> str: ...
    @property
    def entities(self) -> Sequence[Mapping[str, str]]: ...
    @property
    def source(self) -> str: ...
    @property
    def cites_source(self) -> str | None: ...
    @property
    def needs_attribution(self) -> bool: ...
    @property
    def claim_type(self) -> str: ...


def spoken_seconds(script_text: str) -> int:
    """A rough read-aloud length, from the word count."""
    return max(1, round(len(script_text.split()) / WORDS_PER_SECOND))


# ── Numbers ────────────────────────────────────────────────────────────────

_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9,
}  # fmt: skip
_TEENS = {
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}  # fmt: skip
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
    "eighty": 80, "ninety": 90,
}  # fmt: skip
_SCALES = {"thousand": 10**3, "million": 10**6, "billion": 10**9, "trillion": 10**12}
_SUFFIXES = {"k": 10**3, "m": 10**6, "b": 10**9, "bn": 10**9, "tn": 10**12}
_DENOMINATORS = {
    "half": 2, "halves": 2, "third": 3, "thirds": 3, "quarter": 4, "quarters": 4, "fifth": 5,
    "fifths": 5, "tenth": 10, "tenths": 10,
}  # fmt: skip
_NUMBER_WORDS = {*_UNITS, *_TEENS, *_TENS, "hundred", *_SCALES}
#: Spelled ordinals, by the cardinal they stand for. Alone an ordinal is not a
#: number ("the third time"), but one that ends a run of number words is part of
#: it (EAR-B23): "three hundredth" is 300, "twenty-first" is 21.
_UNIT_ORDINALS = {
    "first": "one", "second": "two", "third": "three", "fourth": "four", "fifth": "five",
    "sixth": "six", "seventh": "seven", "eighth": "eight", "ninth": "nine",
}  # fmt: skip
_TEEN_AND_TENS_ORDINALS = {
    "tenth": "ten", "eleventh": "eleven", "twelfth": "twelve", "thirteenth": "thirteen",
    "fourteenth": "fourteen", "fifteenth": "fifteen", "sixteenth": "sixteen",
    "seventeenth": "seventeen", "eighteenth": "eighteen", "nineteenth": "nineteen",
    "twentieth": "twenty", "thirtieth": "thirty", "fortieth": "forty", "fiftieth": "fifty",
    "sixtieth": "sixty", "seventieth": "seventy", "eightieth": "eighty", "ninetieth": "ninety",
}  # fmt: skip
_SCALE_ORDINALS = {
    "hundredth": "hundred", "thousandth": "thousand", "millionth": "million",
    "billionth": "billion", "trillionth": "trillion",
}  # fmt: skip
_ORDINALS = {**_UNIT_ORDINALS, **_TEEN_AND_TENS_ORDINALS, **_SCALE_ORDINALS}


def _ordinal_follows(previous: str | None, ordinal: str | None) -> bool:
    """Whether ``ordinal`` completes a run of number words ending in ``previous``.

    "Hundredth" follows any number word, "first" a tens or a scale word
    ("twenty-first", "three hundred first"), "tenth" to "ninetieth" only a scale
    word. "One fifth" and "three tenths" stay fractions.
    """
    if ordinal in _SCALE_ORDINALS:
        return previous in _NUMBER_WORDS
    if ordinal in _UNIT_ORDINALS:
        return previous in _TENS or previous in ("hundred", *_SCALES)
    if ordinal in _TEEN_AND_TENS_ORDINALS:
        return previous in ("hundred", *_SCALES)
    return False


_NUMBER_TOKEN = re.compile(
    r"(?<![\w.])(?P<digits>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    r"(?:(?:st|nd|rd|th)|(?P<suffix>bn|tn|b|m|k))?(?!\w)"
    r"|(?P<word>[a-z]+)",
    re.IGNORECASE,
)
_JOINED = re.compile(r"[\s-]+")


@dataclass(frozen=True)
class _Token:
    word: str | None
    value: Fraction | None
    #: A digit form with a unit letter: "5m" may be 5 million or 5 metres.
    bare: Fraction | None
    #: Whether only whitespace or a hyphen separates it from the token before.
    joined: bool


def _tokens(text: str) -> list[_Token]:
    tokens: list[_Token] = []
    end = 0
    for match in _NUMBER_TOKEN.finditer(text):
        joined = bool(tokens) and _JOINED.fullmatch(text[end : match.start()]) is not None
        end = match.end()
        if match["word"]:
            tokens.append(_Token(match["word"].lower(), None, None, joined))
            continue
        bare = Fraction(match["digits"].replace(",", ""))
        suffix = match["suffix"]
        if suffix:
            tokens.append(_Token(None, bare * _SUFFIXES[suffix.lower()], bare, joined))
        else:
            tokens.append(_Token(None, bare, None, joined))
    return tokens


def _is_year_pair(values: Sequence[int]) -> bool:
    return len(values) == 2 and all(10 <= v <= 99 for v in values)


def _integers(words: Sequence[str]) -> list[int]:
    """The integers a run of number words says: usually one, sometimes several."""
    values: list[int] = []
    total = current = 0
    started = False

    def flush() -> None:
        nonlocal total, current, started
        if started:
            values.append(total + current)
        total = current = 0
        started = False

    for word in words:
        if word in _TENS:
            if current % 100:
                flush()
            current += _TENS[word]
        elif word in _TEENS:
            if current % 100:
                flush()
            current += _TEENS[word]
        elif word in _UNITS:
            if current % 10 or 10 <= current % 100 < 20:
                flush()
            current += _UNITS[word]
        elif word == "hundred":
            current = (current or 1) * 100
        else:
            total += (current or 1) * _SCALES[word]
            current = 0
        started = True
    flush()
    # "Nineteen ninety", "twenty twenty-six".
    return [values[0] * 100 + values[1]] if _is_year_pair(values) else values


def _run_end(tokens: Sequence[_Token], start: int) -> int:
    """One past the last number word of the run starting at ``start``."""
    end = start + 1
    while end < len(tokens) and tokens[end].joined:
        word = tokens[end].word
        if word in _NUMBER_WORDS:
            end += 1
        elif _ordinal_follows(tokens[end - 1].word, word):
            return end + 1  # an ordinal ends the run
        elif (
            word == "and"
            and tokens[end - 1].word in ("hundred", *_SCALES)
            and end + 1 < len(tokens)
            and tokens[end + 1].joined
            and (
                tokens[end + 1].word in _NUMBER_WORDS
                or _ordinal_follows(tokens[end - 1].word, tokens[end + 1].word)
            )
        ):
            end += 2
            if tokens[end - 1].word in _ORDINALS:
                return end
        else:
            break
    return end


def _decimal_digits(tokens: Sequence[_Token], start: int) -> tuple[Fraction, int]:
    """The value of "point one four" whose first digit is at ``start``, and its end."""
    digits = ""
    end = start
    while end < len(tokens) and tokens[end].joined and tokens[end].word in _UNITS:
        digits += str(_UNITS[tokens[end].word or ""])
        end += 1
    return Fraction(f"0.{digits}") if digits else Fraction(0), end


def _scale_at(tokens: Sequence[_Token], index: int) -> int | None:
    if index < len(tokens) and tokens[index].joined:
        return _SCALES.get(tokens[index].word or "")
    return None


def _denominator_at(tokens: Sequence[_Token], index: int) -> int | None:
    if index < len(tokens) and tokens[index].joined:
        return _DENOMINATORS.get(tokens[index].word or "")
    return None


@dataclass(frozen=True)
class _Number:
    value: Fraction
    is_fraction: bool = False
    #: The same figure read without its unit letter, when it had one.
    bare: Fraction | None = None
    #: A lone "one", which is usually not a number at all.
    lone_one: bool = False
    #: Another reading of the same words: "thirty-second" is 32nd, or 30 seconds.
    alternative: Fraction | None = None


def _numbers(text: str) -> Iterator[_Number]:
    tokens = _tokens(text)
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.value is not None:
            scale = _scale_at(tokens, index + 1)
            if scale:
                yield _Number(token.value * scale)
                index += 2
            else:
                yield _Number(token.value, bare=token.bare)
                index += 1
            continue

        word = token.word
        if word == "a" and _scale_at(tokens, index + 1):
            yield _Number(Fraction(_SCALES[tokens[index + 1].word or ""]))
            index += 2
            continue
        if word == "a" and index + 1 < len(tokens) and tokens[index + 1].word == "hundred":
            yield _Number(Fraction(100))
            index += 2
            continue
        if word not in _NUMBER_WORDS:
            index += 1
            continue

        end = _run_end(tokens, index)
        words = [t.word or "" for t in tokens[index:end] if t.word != "and"]
        if words[-1] in _ORDINALS:
            *cardinals, ordinal = words
            *leading, last = _integers([*cardinals, _ORDINALS[ordinal]])
            for value in leading:
                yield _Number(Fraction(value))
            # "Second" is also the unit: "a thirty-second ad" is 30 seconds long.
            alternative = Fraction(_integers(cardinals)[-1]) if ordinal == "second" else None
            yield _Number(Fraction(last), alternative=alternative)
            index = end
            continue
        values = _integers(words)
        *leading, last = values
        for value in leading:
            yield _Number(Fraction(value))

        if end < len(tokens) and tokens[end].joined and tokens[end].word == "point":
            fraction, after = _decimal_digits(tokens, end + 1)
            if after > end + 1:
                scale = _scale_at(tokens, after)
                figure = Fraction(last) + fraction
                yield _Number(figure * scale) if scale else _Number(figure)
                index = after + 1 if scale else after
                continue

        denominator = _denominator_at(tokens, end)
        if denominator:
            yield _Number(Fraction(last, denominator), is_fraction=True)
            index = end + 1
            continue

        yield _Number(Fraction(last), lone_one=words == ["one"])
        index = end


def _display(value: Fraction) -> str:
    return str(int(value)) if value.denominator == 1 else str(float(value))


def ungrounded_numbers(text: str, payload: str) -> list[str]:
    """The numbers in ``text`` that ``payload`` does not contain, as display strings."""
    known: set[Fraction] = set()
    fractions: set[Fraction] = set()
    for number in _numbers(payload):
        (fractions if number.is_fraction else known).add(number.value)
        for other in (number.bare, number.alternative):
            if other is not None:
                known.add(other)
    # The entry's "eighth title" grounds "eight titles" as its "8th" would
    # (EAR-B22). Only in the payload: in the text a lone ordinal is no number.
    for token in _tokens(payload):
        if token.word in _ORDINALS:
            known.update(Fraction(v) for v in _integers([_ORDINALS[token.word]]))

    missing: list[str] = []
    for number in _numbers(text):
        if number.lone_one:
            continue
        if number.is_fraction:
            grounded = number.value in fractions or any(
                abs(value - number.value * 100) <= FRACTION_POINTS for value in known
            )
        else:
            grounded = (
                number.value in known
                or number.value in fractions
                or (number.alternative is not None and number.alternative in known)
            )
        if not grounded:
            missing.append(_display(number.value))
    return missing


# ── Entities ───────────────────────────────────────────────────────────────

#: Capitalized only because a sentence starts with them. Anything else in that
#: position is treated as a name, so an invented "Biden said" is still caught.
_SENTENCE_OPENERS = frozenset(
    [
        "a",
        "about",
        "according",
        "across",
        "after",
        "again",
        "against",
        "all",
        "also",
        "although",
        "among",
        "an",
        "and",
        "another",
        "any",
        "are",
        "around",
        "as",
        "at",
        "authorities",
        "back",
        "be",
        "because",
        "been",
        "before",
        "behind",
        "both",
        "but",
        "by",
        "can",
        "court",
        "critics",
        "despite",
        "did",
        "do",
        "does",
        "during",
        "each",
        "earlier",
        "early",
        "even",
        "every",
        "experts",
        "few",
        "first",
        "following",
        "for",
        "from",
        "further",
        "had",
        "has",
        "have",
        "he",
        "her",
        "here",
        "his",
        "how",
        "however",
        "if",
        "in",
        "instead",
        "into",
        "investigators",
        "is",
        "it",
        "its",
        "just",
        "last",
        "late",
        "later",
        "lawmakers",
        "leaders",
        "many",
        "may",
        "meanwhile",
        "more",
        "most",
        "much",
        "my",
        "near",
        "new",
        "next",
        "no",
        "none",
        "not",
        "now",
        "of",
        "officials",
        "on",
        "once",
        "one",
        "only",
        "or",
        "other",
        "others",
        "our",
        "out",
        "over",
        "overall",
        "people",
        "police",
        "prosecutors",
        "regulators",
        "researchers",
        "residents",
        "scientists",
        "she",
        "similarly",
        "since",
        "so",
        "some",
        "soon",
        "still",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "though",
        "three",
        "through",
        "throughout",
        "to",
        "today",
        "tomorrow",
        "two",
        "under",
        "unlike",
        "until",
        "up",
        "we",
        "were",
        "what",
        "when",
        "where",
        "whether",
        "which",
        "while",
        "who",
        "why",
        "will",
        "with",
        "within",
        "without",
        "workers",
        "yesterday",
        "yet",
        "you",
        "your",
        "almost",
        "americans",
        "anyone",
        "asked",
        "banks",
        "children",
        "companies",
        "democrats",
        "either",
        "elsewhere",
        "employees",
        "everyone",
        "everything",
        "families",
        "men",
        "negotiations",
        "neither",
        "nobody",
        "nothing",
        "part",
        "prices",
        "republicans",
        "roughly",
        "schools",
        "separately",
        "shares",
        "someone",
        "something",
        "speaking",
        "stocks",
        "talks",
        "together",
        "women",
        # Bare common nouns a sentence opens on (EAR-B20). The common-word rule
        # cannot take a bare word, since web2 lists "trump" and "musk", so these
        # are listed: each is an abstract noun no person or outlet goes by alone.
        "analysis",
        "commentary",
        "coverage",
        "data",
        "demand",
        "evidence",
        "growth",
        "industry",
        "market",
        "momentum",
        "policy",
        "pressure",
        "uncertainty",
        # Bare adjectives, determiners and discourse adverbs a sentence opens on
        # (EAR-B22): "Multiple sources", "Federal officials", "Nonetheless, the".
        # Listed, not inferred: nothing in web2 tells "Federal officials" from
        # "Pentagon officials" (both a dictionary word before a plural noun), and
        # an adjective-ending rule (-ic, -al) would also let "Democratic",
        # "Catholic" and "Pacific" open a sentence unchecked. Each is a word no
        # person or outlet goes by alone; a name it heads ("Federal Reserve",
        # "Department of Transportation") still has its other words checked.
        "additionally",
        "besides",
        "certain",
        "current",
        "department",
        "federal",
        "former",
        "furthermore",
        "future",
        "hence",
        "indeed",
        "likewise",
        "local",
        "moreover",
        "multiple",
        "nevertheless",
        "nonetheless",
        "numerous",
        "otherwise",
        "particular",
        "previous",
        "recent",
        "regardless",
        "several",
        "specific",
        "therefore",
        "thus",
        "various",
        # Heads of sentence-opening compounds: "High-profile", "Well-known".
        "high",
        "low",
        "self",
        "well",
    ]
)
#: A lone sentence-opening word with one of these endings is taken for a group
#: of people ("Supporters", "Analysts"). A surname like Sanders slips through.
_ROLE_PLURALS = ("ers", "ors", "ists", "ysts", "ents", "ants", "ians")
#: Honorifics and offices lead a name without being part of it.
_TITLES = frozenset(
    [
        "president",
        "vice",
        "senator",
        "sen",
        "representative",
        "rep",
        "congressman",
        "congresswoman",
        "mr",
        "mrs",
        "ms",
        "dr",
        "judge",
        "justice",
        "secretary",
        "minister",
        "prime",
        "governor",
        "gov",
        "chairman",
        "chairwoman",
        "chair",
        "mayor",
        "chief",
        "ceo",
        "sir",
        "lady",
        "lord",
        "king",
        "queen",
        "prince",
        "princess",
        "pope",
    ]
)
_ACRONYM_FILLER = frozenset({"of", "the", "for", "and", "in", "on", "de"})
_SENTENCE_BREAK = frozenset('.!?:;"“”')

_WORD = re.compile(r"\w[\w'\u2019-]*(?:\.\w+)*\.?")
_POSSESSIVE = re.compile(r"['\u2019]s?$", re.IGNORECASE)


def _clean(word: str) -> str:
    # A curly apostrophe is the same letter as a straight one (O\u2019Hare, O'Hare).
    return _POSSESSIVE.sub("", word.rstrip(".")).replace(".", "").replace("\u2019", "'")


# ── Common words ───────────────────────────────────────────────────────────
#
# A sentence capitalizes its first word, so "Details remain scarce" looks like a
# name. Listing every such word does not end (EAR-B18's live runs found Taken,
# Missing, Fans, Coaches, Details, Regional, Repeated, Attention, Congressional),
# so a dictionary decides instead: Webster's Second (1934, public domain, the
# BSD /usr/share/dict/web2), vendored in data/: web2_words is every all-lowercase
# alphabetic line of web2, web2_names every capitalized alphabetic line of web2
# or /usr/share/dict/propernames, lowercased; both sorted, one per line, gzipped.
#
# Only an inflected or derived form counts, never a bare word: web2 lists
# "trump", "musk" and "pence", and an invented "Musk said" must still fail. A
# surname that is a plural or "-ing" of a common word ("Gates", "Rivers",
# "Harding") slips through when it opens a sentence alone, as "Sanders" already
# did through _ROLE_PLURALS; a name the segment also uses mid-sentence does not.

_DATA = Path(__file__).parent / "data"

#: Inflections web2 does not list: the stem, with one of these endings, has to
#: be a word. "Coaches" is "coach", "Taking" is "take".
_INFLECTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ies", ("y",)),
    ("ied", ("y",)),
    ("ches", ("ch",)),
    ("shes", ("sh",)),
    ("sses", ("ss",)),
    ("xes", ("x",)),
    ("s", ("",)),
    ("ed", ("", "e")),
    ("ing", ("", "e")),
)
#: Derivations web2 does list: the word itself and its stem both have to be
#: words. "Regional" and "region", "Taken" and "take"; "Kelly" is not "kel".
_DERIVATIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ional", ("",)),
    ("ial", ("", "e", "y")),
    ("al", ("", "e")),
    ("ation", ("", "e")),
    ("ion", ("", "e")),
    ("ment", ("",)),
    ("ness", ("",)),
    ("ity", ("", "e")),
    ("ive", ("", "e")),
    ("ous", ("", "e")),
    ("ful", ("",)),
    ("less", ("",)),
    ("ably", ("able",)),
    ("ibly", ("ible",)),
    ("ly", ("",)),
    ("en", ("e",)),
)
_MIN_STEM = 3


@cache
def _web2(name: str) -> frozenset[str]:
    with gzip.open(_DATA / f"web2_{name}.txt.gz", "rt", encoding="utf-8") as lines:
        return frozenset(line.strip() for line in lines if line.strip())


def _common_word(word: str) -> bool:
    """Whether ``word`` is an inflected or derived common word, not a name.

    "Details", "Taken", "Missing", "Regional" and "Attention" are; "Biden",
    "Musk" (a bare word, though web2 lists it), "Kelly" and "Paris" (which the
    dictionary also lists as names) are not.
    """
    lowered = word.lower()
    if not lowered.isalpha() or lowered in _web2("names"):
        return False
    words = _web2("words")
    for ending, stems in _INFLECTIONS:
        if lowered.endswith(ending):
            base = lowered[: -len(ending)]
            if any(len(base + s) >= _MIN_STEM and base + s in words for s in stems):
                return True
    if lowered not in words:
        return False
    for ending, stems in _DERIVATIONS:
        if lowered.endswith(ending):
            base = lowered[: -len(ending)]
            if len(base) >= _MIN_STEM and any(base + s in words for s in stems):
                return True
    return False


def _capitalized_runs(text: str) -> Iterator[tuple[list[str], bool]]:
    """Each run of adjacent capitalized words, and whether a sentence starts with it."""
    run: list[str] = []
    initial = False
    end = 0
    for match in _WORD.finditer(text):
        word = match.group()
        gap = text[end : match.start()]
        adjacent = bool(run) and gap == " " and not run[-1].endswith(".")
        if run and (not word[0].isupper() or not adjacent):
            yield run, initial
            run = []
        if word[0].isupper():
            if not run:
                before = text[: match.start()].rstrip()
                initial = not before or before[-1] in _SENTENCE_BREAK
            run.append(word)
        end = match.end()
    if run:
        yield run, initial


def _entity_candidates(text: str) -> Iterator[list[str]]:
    """Each name ``text`` mentions, as cleaned words with openers and titles removed."""
    runs = list(_capitalized_runs(text))
    # A word the text also capitalizes mid-sentence is a name there, so it is
    # one at the start of a sentence too ("Gates said ... Bill Gates").
    named = {_clean(word).lower() for run, initial in runs for word in run[initial:]}
    for run, initial in runs:
        words = [_clean(word) for word in run]
        # The head of a compound with a lowercase tail is the word the sentence
        # opens on: "High-profile" opens on "high", "Musk-backed" on "Musk".
        head = _name_parts(words[:1])[0].lower() if words and _name_parts(words[:1]) else ""
        if (
            initial
            and words
            and (
                words[0].lower() in _SENTENCE_OPENERS
                or head in _SENTENCE_OPENERS
                or (len(words) == 1 and words[0].lower().endswith(_ROLE_PLURALS))
                or (head not in named and _common_word(head))
            )
        ):
            words = words[1:]
        while words and words[0].lower() in _TITLES:
            words = words[1:]
        words = [word for word in words if len(word) > 1]
        if words:
            yield words


def _word_set(text: str) -> set[str]:
    return {
        part
        for match in _WORD.finditer(text)
        for part in _clean(match.group()).lower().split("-")
        if part
    }


def _acronyms(phrases: Sequence[str]) -> set[str]:
    """The initials of each capitalized run: "Federal Reserve" gives "fr"."""
    found: set[str] = set()
    for phrase in phrases:
        words = [
            part
            for match in _WORD.finditer(phrase)
            for part in _clean(match.group()).split("-")
            if part and part.lower() not in _ACRONYM_FILLER
        ]
        current = ""
        for word in words:
            if word[0].isupper():
                current += word[0].lower()
            else:
                if len(current) > 1:
                    found.add(current)
                current = ""
        if len(current) > 1:
            found.add(current)
    return found


#: Endings that make an adjective of a name: "Congressional" for Congress,
#: "European" for Europe, "Canadian" for Canada.
_ADJECTIVE_ENDINGS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ional", ("",)),
    ("ian", ("", "a", "y")),
    ("ean", ("e",)),
    ("an", ("", "a")),
    ("ese", ("", "a")),
    ("ish", ("", "land")),
)


def _adjective_bases(known: set[str]) -> set[str]:
    """The names the entry's adjectives are made from: "china" for its "Chinese",
    "brazil" for "Brazilian" (EAR-B22). The other way round from the adjective
    rule in :func:`_word_is_known`, and matched exactly, never fuzzily: the
    entry naming a country's people or things names the country."""
    return {
        lowered[: -len(ending)] + stem
        for lowered in known
        for ending, stems in _ADJECTIVE_ENDINGS
        if lowered.endswith(ending) and len(lowered) - len(ending) >= 3
        for stem in stems
    }


def _word_is_known(
    word: str, known: set[str], acronyms: set[str], bases: Container[str] = ()
) -> bool:
    lowered = word.lower()
    if lowered in known or lowered in acronyms or lowered in bases:
        return True
    for ending, stems in _ADJECTIVE_ENDINGS:
        base = lowered[: -len(ending)]
        if lowered.endswith(ending) and len(base) >= 3 and any(base + s in known for s in stems):
            return True
    return any(
        SequenceMatcher(None, lowered, candidate).ratio() >= FUZZY_MATCH
        # "Fed" for "Federal": a short form, not merely a shared start.
        or (len(lowered) >= 3 and len(candidate) >= 2 * len(lowered)
            and candidate.startswith(lowered))
        for candidate in known
    )  # fmt: skip


def _name_parts(words: Sequence[str]) -> list[str]:
    """The parts of a name to look up: "Nvidia-related" is "Nvidia", "Coca-Cola" both.

    The lowercase tail of a compound describes the name rather than being part
    of it ("FAA-wide", "AI-related").
    """
    return [
        part
        for word in words
        for i, part in enumerate(word.split("-"))
        if part and (i == 0 or not part[0].islower())
    ]


# ── Generic names ──────────────────────────────────────────────────────────
#
# A few names are common knowledge rather than a claim (EAR-B20): "American" in
# a story about the U.S., "Capitol Hill" for the entry's Congress, "Earth" in a
# space story. Each group below is grounded only when the entry already names
# what it stands for, except the three bodies anyone may mention. A name here is
# exempt from the entity check only: crediting it ("the Sun reports",
# "Democrats said ... according to the Democratic Party") still has to be
# grounded in the entry, so an invented source is still caught.


@dataclass(frozen=True)
class _GenericNames:
    #: What the entry has to contain, lowercased: a word of it, or (for an
    #: acronym) a word it writes in capitals.
    words: frozenset[str]
    capitals: frozenset[str]
    #: The names that then count as grounded, each as lowercased words.
    names: tuple[tuple[str, ...], ...]
    #: Phrases the entry also has to contain, one of them, when set.
    phrases: frozenset[str] = frozenset()


_GENERIC_NAMES: tuple[_GenericNames, ...] = (
    # The country by any of its everyday names. "US" has to be written in
    # capitals: a lowercase "us" in the entry is the pronoun.
    _GenericNames(
        # Congress, in English-language news, is the U.S. Congress: an entry
        # about it is about the U.S. ("US chip export rules").
        words=frozenset({"america", "american", "americans", "congress", "congressional"}),
        capitals=frozenset({"us", "usa"}),
        names=(
            ("us",),
            ("usa",),
            ("america",),
            ("american",),
            ("americans",),
            ("united", "states"),
        ),
    ),
    _GenericNames(
        words=frozenset({"britain", "british"}),
        capitals=frozenset({"uk"}),
        names=(("uk",), ("britain",), ("british",), ("great", "britain"), ("united", "kingdom")),
    ),
    # A party by its members or its full name: the entry's "Democratic-controlled
    # Congress" makes "Democrats" and "the Democratic Party" no new claim.
    _GenericNames(
        words=frozenset({"democrat", "democrats", "democratic"}),
        capitals=frozenset(),
        names=(("democrat",), ("democrats",), ("democratic",), ("democratic", "party")),
    ),
    _GenericNames(
        words=frozenset({"republican", "republicans"}),
        capitals=frozenset({"gop"}),
        names=(("republican",), ("republicans",), ("gop",), ("republican", "party")),
    ),
    # Both parties of Congress (EAR-B22): "members of Congress from both parties"
    # are Democrats and Republicans, as definitionally as Congress is the U.S.
    # Congress. Not "both parties" alone, which a lawsuit or a deal also has.
    _GenericNames(
        words=frozenset({"congress", "congressional"}),
        capitals=frozenset(),
        names=(
            ("democrat",),
            ("democrats",),
            ("democratic",),
            ("republican",),
            ("republicans",),
        ),
        phrases=frozenset({"both parties", "bipartisan"}),
    ),
    # Congress by where it sits.
    _GenericNames(
        words=frozenset({"congress", "congressional"}),
        capitals=frozenset(),
        names=(("capitol", "hill"), ("capitol",)),
    ),
    # Bodies any story may mention: no person or organization goes by one alone
    # in the news, and "Moon said" or "the Sun reports" is still a credit.
    _GenericNames(
        words=frozenset(),
        capitals=frozenset(),
        names=(("earth",), ("sun",), ("moon",)),
    ),
)


def _entry_text(phrases: Sequence[str]) -> str:
    """The entry as one lowercased run of words, for :attr:`_GenericNames.phrases`."""
    words = (_clean(match.group()).lower() for p in phrases for match in _WORD.finditer(p))
    return f" {' '.join(words)} "


def _generic_names(known: set[str], spelled: set[str], text: str = "") -> list[tuple[str, ...]]:
    """The common-knowledge names an entry with these words allows, longest first."""
    allowed = [
        name
        for group in _GENERIC_NAMES
        if (
            (not group.words and not group.capitals)
            or group.words & known
            or group.capitals & spelled
        )
        and (not group.phrases or any(f" {phrase} " in text for phrase in group.phrases))
        for name in group.names
    ]
    return sorted(allowed, key=len, reverse=True)


def _without_generic_names(parts: Sequence[str], generic: Sequence[tuple[str, ...]]) -> list[str]:
    """``parts`` with every common-knowledge name removed: "Capitol Hill Republicans" is
    "Republicans" when only Congress is in the entry."""
    lowered = [part.lower() for part in parts]
    kept: list[str] = []
    i = 0
    while i < len(parts):
        for name in generic:
            if tuple(lowered[i : i + len(name)]) == name:
                i += len(name)
                break
        else:
            kept.append(parts[i])
            i += 1
    return kept


# ── Acronyms of lowercase phrases ──────────────────────────────────────────


def _phrase_acronyms(phrases: Sequence[str]) -> set[str]:
    """The initials of each run of lowercase words: "augmented reality" gives "ar".

    A short word, a filler or a word a sentence may open on ends a run, so
    "under new rules" does not give "UN".
    """
    found: set[str] = set()
    for phrase in phrases:
        words = [_clean(match.group()) for match in _WORD.finditer(phrase)]
        for start in range(len(words)):
            initials = ""
            for word in words[start : start + 4]:
                if (
                    not (word.isalpha() and word.islower() and len(word) >= 3)
                    or word in _ACRONYM_FILLER
                    or word in _SENTENCE_OPENERS
                ):
                    break
                initials += word[0]
                if len(initials) > 1:
                    found.add(initials)
    return found


def _compound_initials(word: str) -> set[str]:
    """What ``word`` may give an acronym: its first letter, or for a compound of
    two dictionary words ("worldwide", "network") the first letter of each."""
    found = {word[0]}
    words = _web2("words")
    for split in range(_MIN_STEM, len(word) - _MIN_STEM + 1):
        if word[:split] in words and word[split:] in words:
            found.add(word[0] + word[split])
    return found


def _abbreviates(parts: Sequence[str], acronym: str) -> bool:
    """Whether the capitalized ``parts`` spell ``acronym`` out, a compound word
    giving a letter for each half: "Worldwide Developers Conference" is WWDC.

    Plain initials ("United States" for U.S.) are :func:`_acronyms`' job.
    """
    words = [p.lower() for p in parts if p.lower() not in _ACRONYM_FILLER]
    if len(words) < 2 or not all(w.isalpha() for w in words):
        return False
    spellings = {""}
    for word in words:
        spellings = {
            spelled + initials
            for spelled in spellings
            for initials in _compound_initials(word)
            if acronym.startswith(spelled + initials)
        }
    return acronym in spellings


def ungrounded_entities(text: str, phrases: Sequence[str]) -> list[str]:
    """The names in ``text`` found in none of ``phrases``."""
    known = {word for phrase in phrases for word in _word_set(phrase)}
    acronyms = _acronyms(phrases)
    spelled = _written_acronyms(phrases)
    lowercase_acronyms = _phrase_acronyms(phrases)
    generic = _generic_names(known, spelled, _entry_text(phrases))
    bases = _adjective_bases(known)
    missing: list[str] = []
    for words in _entity_candidates(text):
        parts = _without_generic_names(_name_parts(words), generic)
        if not parts:
            continue
        if len(parts) > 1 and (
            _acronyms([" ".join(parts)]) & spelled
            or any(_abbreviates(parts, acronym) for acronym in spelled)
        ):
            continue  # "United States" for the entry's "U.S.", WWDC spelled out
        if not all(
            _word_is_known(part, known, acronyms, bases)
            # "AR" for the entry's "augmented reality".
            or (part.isupper() and part.lower() in lowercase_acronyms)
            for part in parts
        ):
            missing.append(" ".join(words))
    return missing


def _written_acronyms(phrases: Sequence[str]) -> set[str]:
    """The acronyms ``phrases`` write out in capitals: "U.S." and "FAA" give "us", "faa"."""
    return {
        cleaned.lower()
        for phrase in phrases
        for match in _WORD.finditer(phrase)
        for cleaned in [_clean(match.group())]
        if len(cleaned) > 1 and cleaned.isupper() and cleaned.isalpha()
    }


# ── Attribution ────────────────────────────────────────────────────────────

#: Trailing words that name a feed rather than an outlet: sources are stored as
#: "The Guardian World" or "ESPN NFL", and a host says "the Guardian" or "ESPN".
_FEED_WORDS = frozenset(
    [
        "news",
        "world",
        "politics",
        "science",
        "local",
        "sport",
        "sports",
        "football",
        "tennis",
        "golf",
        "soccer",
        "nfl",
        "nba",
        "mlb",
        "nhl",
        "top",
        "stories",
        "earnings",
        "blog",
        "ai",
        "press",
        "releases",
        "latest",
        "numbers",
    ]
)
_PARENTHETICAL = re.compile(r"\([^)]*\)")


def outlet_names(outlet: str) -> list[str]:
    """What a host could call ``outlet``: its name without the feed's section words.

    An all-caps first word also counts on its own, so "PBS NewsHour Politics"
    can be credited as "PBS".
    """
    words = _PARENTHETICAL.sub(" ", outlet).split()
    if words and words[0].lower() == "the":
        words = words[1:]
    trimmed = list(words)
    while trimmed and trimmed[-1].lower() in _FEED_WORDS:
        trimmed.pop()
    words = trimmed or words
    if not words:
        return []
    names = [" ".join(words)]
    if len(words) > 1 and words[0].isupper() and len(words[0]) >= 3:
        names.append(words[0])
    return names


def _standalone(text: str, start: int, end: int) -> bool:
    """Whether ``text[start:end]`` is a name of its own, not part of a longer one."""
    before = re.search(r"([\w'\u2019.&-]+) $", text[:start])
    if before and before.group(1)[0].isupper():
        word = _clean(before.group(1)).lower()
        if word not in _SENTENCE_OPENERS and word not in _LEADING_FILLER:
            return False
    after = re.match(r" ([\w'\u2019&-]+)", text[end:])
    return not (after and (after.group(1)[0].isupper() or after.group(1)[0].isdigit()))


def _full_name(outlet: str) -> str:
    """The outlet's whole name as stored, without "The" or a parenthetical."""
    words = _PARENTHETICAL.sub(" ", outlet).split()
    if words and words[0].lower() == "the":
        words = words[1:]
    return " ".join(words)


#: Wire services and outlets a host may name either way, each group one outlet
#: (EAR-B23): "citing the Associated Press" credits a story that cites "AP". A
#: closed table, not fuzzy matching, so an outlet the story lacks still fails.
#: Lowercase, with hyphens as spaces.
_OUTLET_ALIASES: tuple[frozenset[str], ...] = (
    frozenset({"ap", "associated press", "the associated press"}),
    frozenset({"afp", "agence france presse"}),
    frozenset({"upi", "united press international"}),
    frozenset({"reuters", "thomson reuters"}),
    frozenset({"dpa", "deutsche presse agentur"}),
    frozenset({"ani", "asian news international"}),
    frozenset({"pti", "press trust of india"}),
    frozenset({"cp", "canadian press", "the canadian press"}),
    frozenset({"aap", "australian associated press"}),
)


def _alias_key(name: str) -> str:
    return " ".join(name.lower().replace("-", " ").split())


def _outlet_aliases(outlet: str) -> list[str]:
    """Every other name :data:`_OUTLET_ALIASES` gives the outlet, as stored there."""
    names = {_alias_key(name) for name in [*outlet_names(outlet), _full_name(outlet)] if name}
    return sorted(alias for group in _OUTLET_ALIASES if group & names for alias in group - names)


def names_outlet(text: str, outlet: str) -> bool:
    """Whether ``text`` credits ``outlet`` by any name a host could use for it.

    The name has to stand alone: "Mercedes Formula 1" names a team, not the
    outlet Formula 1. The feed's whole name counts too: "CNBC Top News" is
    CNBC, though "CNBC" alone there runs on into "Top".
    """
    names = dict.fromkeys([*outlet_names(outlet), _full_name(outlet)])
    patterns = [(re.escape(name), _flags_for(name)) for name in names if name] + [
        (r"[\s-]+".join(map(re.escape, alias.split())), re.IGNORECASE)
        for alias in _outlet_aliases(outlet)
    ]
    return any(
        _standalone(text, match.start(), match.end())
        for pattern, flags in patterns
        for match in re.finditer(rf"(?<!\w){pattern}(?!\w)", text, flags=flags)
    )


def _flags_for(name: str) -> re.RegexFlag:
    """How to match an outlet name: in any case, unless it is one dictionary word.

    An outlet named by a common word ("Science", "Nature") is credited only as
    written, capitalized: "climate science" is not a credit to the journal
    Science (EAR-B21).
    """
    word = name.lower()
    if " " not in word and word in _web2("words") and word not in _web2("names"):
        return re.NOFLAG
    return re.IGNORECASE


# ── Credits ────────────────────────────────────────────────────────────────

#: Words that lead a credited name without being part of it ("Per Reuters").
_LEADING_FILLER = frozenset({"the", "per", "via"})
#: Outlets whose names look like a group of people ("Reuters" ends like
#: "Supporters"), so a credit to them is not dropped as one.
_PLURAL_LOOKING_OUTLETS = frozenset({"reuters"})

_NAME = r"(?<![\w'\u2019])(?P<name>[A-Z][\w'\u2019.&-]*(?: (?:[A-Z][\w'\u2019.&-]*|\d+))*)"
#: "X is reporting", "X reports", "X says": the name, then a reporting verb.
_CREDIT_BEFORE_VERB = re.compile(
    _NAME + r"(?:['\u2019]s?)? (?:(?:is|are|was|were|has been|have been) reporting"
    r"|(?:has|have) (?:reported|said|noted|confirmed)"
    r"|reports|reported|notes|noted|says|said|writes|wrote|adds|added|confirms|confirmed"
    r"|reveals|revealed|understands)\b"
)
#: "according to X", "reported by X".
_CREDIT_AFTER_PHRASE = re.compile(
    r"\b(?i:according to|reported by|reporting by|reports from|reporting from|citing)"
    r" (?:the )?" + _NAME
)


#: A word whose final period does not end a sentence: "U.S.", "J.", "Dr.".
_ABBREVIATION = re.compile(
    r"(?:[A-Z]\.)+"
    r"|(?:Mr|Mrs|Ms|Dr|St|Jr|Sr|Gen|Sen|Rep|Gov|Lt|Col|Sgt|Capt|Prof|Mt|Ft|Co|Inc|Corp|Bros)\."
)


def _credited_name(raw: str) -> str | None:
    """The name a credit gives, without openers, titles or a leading "The"."""
    words = raw.split()
    # "... from the Guardian. Nvidia reports" credits Nvidia: a name does not
    # run back across the end of a sentence.
    start = 0
    for i, word in enumerate(words[:-1]):
        if word.endswith(".") and not _ABBREVIATION.fullmatch(word):
            start = i + 1
    words = [_clean(word) for word in words[start:]]
    while words and (
        words[0].lower() in _SENTENCE_OPENERS
        or words[0].lower() in _TITLES
        or words[0].lower() in _LEADING_FILLER
    ):
        words = words[1:]
    if (
        len(words) == 1
        and words[0].lower().endswith(_ROLE_PLURALS)
        and words[0].lower() not in _PLURAL_LOOKING_OUTLETS
    ):
        return None
    words = [word for word in words if word]
    return " ".join(words) or None


def credited_names(text: str) -> list[str]:
    """Each name ``text`` credits as the source of what it says, in order, once each."""
    found: list[str] = []
    for pattern in (_CREDIT_BEFORE_VERB, _CREDIT_AFTER_PHRASE):
        for match in pattern.finditer(text):
            name = _credited_name(match["name"])
            if name and name not in found:
                found.append(name)
    return found


def credits_outlet(name: str, outlet: str) -> bool:
    """Whether a credited ``name`` is ``outlet``, by any name a host could use for it.

    The whole credited name has to be the outlet: "BBC" and "BBC News" credit
    "BBC News World", but "Mercedes Formula 1" does not credit "Formula 1". A
    wire service's other name counts: "Associated Press" credits "AP".
    """
    if _alias_key(name) in _outlet_aliases(outlet):
        return True
    said = name.lower().split()
    full = _full_name(outlet).lower().split()
    return any(
        said == short.lower().split()
        or (len(said) > len(short.split()) and full[: len(said)] == said
            and said[: len(short.split())] == short.lower().split())
        for short in outlet_names(outlet)
    )  # fmt: skip


def _credits(text: str, credited: Sequence[str], outlet: str) -> bool:
    """Whether ``text`` names ``outlet`` on its own or in one of its ``credited`` names."""
    return names_outlet(text, outlet) or any(credits_outlet(name, outlet) for name in credited)


def _name_is_known(name: str, phrases: Sequence[str]) -> bool:
    """Whether every word of ``name`` is in ``phrases``, with no opener skipped."""
    known = {word for phrase in phrases for word in _word_set(phrase)}
    acronyms = _acronyms(phrases)
    parts = _name_parts(name.split())
    return all(_word_is_known(part, known, acronyms) for part in parts)


def _alias_is_named(name: str, phrases: Sequence[str]) -> bool:
    """Whether the entry names the wire service ``name`` by its other name: an
    entry's "the AP said" lets the segment credit "the Associated Press"
    (EAR-B22). An acronym counts only as written in capitals ("AP", not "ap")."""
    key = _alias_key(name)
    others = {alias for group in _OUTLET_ALIASES if key in group for alias in group - {key}}
    spelled = _written_acronyms(phrases)
    text = _entry_text(phrases).replace("-", " ")
    return any(alias in spelled if " " not in alias else f" {alias} " in text for alias in others)


# ── Speculation ────────────────────────────────────────────────────────────

#: Phrasings that claim what may happen rather than what did, by name. A bare
#: "could" is not one ("people could see it"), so "could" counts only before a
#: verb of consequence.
HEDGES: Mapping[str, re.Pattern[str]] = {
    "could": re.compile(
        r"\bcould (?:well |also |eventually )?(?:signal|mean|lead|affect|reshape|shift|change|"
        r"impact|hurt|help|boost|raise|lower|push|spark|trigger|cause|prompt|pave|open|face|"
        r"have (?:ripple|an? |big|major|wider|lasting)|be (?:a |the |an )?(?:sign|turning|start|"
        r"beginning|blow|boon|setback))",
        re.IGNORECASE,
    ),
    "might": re.compile(r"\bmight\b", re.IGNORECASE),
    # "May" is also a month; only the lowercase verb counts.
    "may": re.compile(r"\bmay (?!\d)"),
    "likely": re.compile(r"\b(?:un)?likely\b", re.IGNORECASE),
    "probably": re.compile(r"\bprobabl[ey]\b", re.IGNORECASE),
    "perhaps": re.compile(r"\b(?:perhaps|possibly|presumably)\b", re.IGNORECASE),
    "expected": re.compile(r"\b(?:is|are|was|were) expected to\b", re.IGNORECASE),
    "poised": re.compile(r"\b(?:poised|on track|bound) to\b", re.IGNORECASE),
    "remains to be seen": re.compile(r"\b(?:remains to be seen|time will tell)\b", re.IGNORECASE),
    "speculation": re.compile(r"\bspeculat\w*|\brumou?r", re.IGNORECASE),
}
#: Words that make an entry tentative or forward-looking itself. A segment may
#: paraphrase that ("suggesting" as "may", "expects" as "is expected to").
_ENTRY_HEDGES = re.compile(
    r"\b(?:suggest\w*|expect\w*|could|might|may|likely|plan\w*|aims?|will|would|"
    r"possibl\w*|potential\w*|set to|scheduled|forecast\w*|predict\w*|concern\w*)\b",
    re.IGNORECASE,
)
#: Claim types that are an argument about what may be, not a report of what is.
_ARGUMENTS = frozenset({"analysis", "opinion", "speculation"})


def hedges(text: str) -> list[str]:
    """The hedges in ``text``, by name, in :data:`HEDGES` order."""
    return [name for name, pattern in HEDGES.items() if pattern.search(text)]


def tentative(story: StoryFacts) -> bool:
    """Whether a story's own entry hedges, or argues rather than reports."""
    return story.claim_type in _ARGUMENTS or bool(
        _ENTRY_HEDGES.search(f"{story.title} {story.summary}")
    )


def speculation(text: str, story: StoryFacts) -> list[str]:
    """The hedges ``text`` adds to a story that has none of its own."""
    return [] if tentative(story) else hedges(text)


# ── The check ──────────────────────────────────────────────────────────────


def violations(text: str, est_seconds: int, story: StoryFacts) -> list[str]:
    """Why this segment may not air, as ``kind:detail`` strings. Empty if it may."""
    outlets = [story.source, *([story.cites_source] if story.cites_source else [])]
    names = [str(entity.get("name", "")) for entity in story.entities]
    phrases = [story.title, story.summary, *names, *outlets]
    payload = " . ".join(phrases)

    found = [f"number:{number}" for number in ungrounded_numbers(text, payload)]
    entities = ungrounded_entities(text, phrases)
    found += [f"entity:{name}" for name in entities]

    story_phrases = [story.title, story.summary, *names]
    credited = False
    for name in credited_names(text):
        if any(credits_outlet(name, outlet) for outlet in outlets):
            credited = True
        elif (
            not _name_is_known(name, story_phrases)
            and not _alias_is_named(name, story_phrases)
            and name not in entities
        ):
            found.append(f"credit:{name}")
    # A story that cites another outlet is that outlet's reporting: crediting
    # only the outlet that carried it misattributes it (EAR-B21). The reason
    # names the cited outlet, so the one regeneration learns whom to credit.
    if story.cites_source and not _credits(text, credited_names(text), story.cites_source):
        found.append(f"attribution:{story.cites_source}")
    elif story.needs_attribution and not (
        credited or any(names_outlet(text, outlet) for outlet in outlets)
    ):
        found.append(f"attribution:{story.source}")
    found += [f"speculation:{hedge}" for hedge in speculation(text, story)]
    if est_seconds < MIN_BUDGET_SECONDS:
        found.append(f"length:est_seconds {est_seconds} under {MIN_BUDGET_SECONDS}")
    elif est_seconds > MAX_BUDGET_SECONDS:
        found.append(f"length:est_seconds {est_seconds} over {MAX_BUDGET_SECONDS}")
    # The text, not the claim, is what airs: a short segment declared at full
    # length would leave the episode far under its budget. The word counts go
    # back to the model in a regeneration.
    words_take = spoken_seconds(text)
    words = len(text.split())
    if words_take < MIN_BUDGET_SECONDS:
        found.append(
            f"length:reads {words_take}s, under {MIN_BUDGET_SECONDS}"
            f" ({words} words, at least {MIN_BUDGET_WORDS})"
        )
    elif words_take > MAX_BUDGET_SECONDS:
        found.append(
            f"length:reads {words_take}s, over {MAX_BUDGET_SECONDS}"
            f" ({words} words, at most {MAX_BUDGET_WORDS})"
        )
    # Once each: a full-length segment can repeat the same invented number.
    return list(dict.fromkeys(found))
