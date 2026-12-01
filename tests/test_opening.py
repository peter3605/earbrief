"""The open check and the code template (EAR-43). No database."""

from __future__ import annotations

import datetime as dt

import pytest

from earbrief import opening

DAY = dt.date(2026, 12, 1)  # a Tuesday
SECTIONS = ["politics", "sports", "tech"]
GOOD = (
    "Good morning. It's Tuesday, December 1. Today: politics, sports and tech. "
    "We start in politics."
)


def test_the_date_is_spoken_with_the_weekday_month_and_day() -> None:
    assert opening.date_spoken(DAY) == "Tuesday, December 1"


def test_a_compliant_open_passes() -> None:
    assert opening.check(GOOD, DAY, SECTIONS) is None


@pytest.mark.parametrize(
    "spoken",
    ["December 1", "December first", "December 1st", "the first of December"],
)
def test_the_day_may_be_digits_words_or_an_ordinal(spoken: str) -> None:
    text = f"Good morning, it is {spoken}. Politics, sports and tech. We start in politics."

    assert opening.check(text, DAY, SECTIONS) is None


@pytest.mark.parametrize(
    ("day", "spoken"),
    [(21, "twenty-first"), (21, "twenty one"), (30, "thirtieth"), (15, "15th"), (12, "twelve")],
)
def test_compound_and_teen_days(day: int, spoken: str) -> None:
    date = dt.date(2026, 12, day)
    text = f"It is December {spoken}. Politics. We start in politics."

    assert opening.check(text, date, ["politics"]) is None


def test_a_different_day_does_not_pass() -> None:
    text = "It is December 11. Politics. We start in politics."

    assert opening.check(text, DAY, ["politics"]) == "no date"
    assert opening.check("It is December twenty-first. Politics.", DAY, ["politics"]) == "no date"


def test_no_date_fails() -> None:
    text = "Good morning. Today: politics, sports and tech. We start in politics."

    assert opening.check(text, DAY, SECTIONS) == "no date"


def test_a_missing_section_fails() -> None:
    text = "Good morning, it's December 1. Today: politics and sports. We start in politics."

    assert opening.check(text, DAY, SECTIONS) == "missing section"


def test_a_last_sentence_without_the_first_section_fails() -> None:
    text = "Good morning, it's December 1. Politics, sports and tech. Here we go."

    assert opening.check(text, DAY, SECTIONS) == "no handoff"


def test_section_names_match_whole_words_ignoring_case() -> None:
    text = "It's December 1. Today: Politics. We start in POLITICS."

    assert opening.check(text, DAY, ["politics"]) is None
    assert opening.check("It's December 1. Geopoliticsish. We start there.", DAY, ["politics"]) == (
        "missing section"
    )


def test_the_template_passes_its_own_check() -> None:
    for sections in (["the news"], ["politics", "sports"], SECTIONS):
        assert opening.check(opening.template(DAY, sections), DAY, sections) is None


def test_the_template_reads_as_the_spec_says() -> None:
    assert opening.template(DAY, SECTIONS) == (
        "Good morning. It's Tuesday, December 1, and this is your briefing. "
        "Today: politics, sports and tech. We start in politics."
    )


def test_join_and_distinct() -> None:
    assert opening.join(["a"]) == "a"
    assert opening.join(["a", "b"]) == "a and b"
    assert opening.join(["a", "b", "c"]) == "a, b and c"
    assert opening.distinct(["b", "a", "b", "c", "a"]) == ["b", "a", "c"]
