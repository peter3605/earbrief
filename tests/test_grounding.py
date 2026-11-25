"""Grounding: seeded bad scripts are rejected, and a failing segment costs only itself."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest
from sqlalchemy import Connection

from conftest import NewSource
from earbrief.cluster import cluster
from earbrief.grounding import (
    MAX_BUDGET_SECONDS,
    MAX_BUDGET_WORDS,
    MIN_BUDGET_SECONDS,
    MIN_BUDGET_WORDS,
    SEGMENT_BUDGET_S,
    credited_names,
    hedges,
    outlet_names,
    speculation,
    ungrounded_entities,
    ungrounded_numbers,
    violations,
)
from earbrief.llm import FakeLLMClient, LLMRequest, TokenBudget
from earbrief.script import MIN_SEGMENTS, ScriptError, ScriptReport, prompt_payload, script
from test_script import (
    CONFIG,
    DAY,
    Items,
    answer,
    episode_status,
    full_length,
    grounded,
    reframed,
    segments,
    story_ids,
)


@dataclass(frozen=True)
class Facts:
    title: str = "Fed holds rates at 4.25 percent"
    summary: str = "Jerome Powell said the Federal Reserve kept rates steady in Washington."
    entities: list[dict[str, str]] = field(
        default_factory=lambda: [
            {"name": "Jerome Powell", "type": "person"},
            {"name": "Federal Reserve", "type": "org"},
        ]
    )
    source: str = "Reuters"
    cites_source: str | None = None
    needs_attribution: bool = False
    claim_type: str = "reported_fact"


CLEAN = "Reuters reports Powell said rates stay at 4.25 percent."


def kinds(found: list[str]) -> set[str]:
    return {reason.split(":", 1)[0] for reason in found}


# ── The four seeded failures ───────────────────────────────────────────────


def test_a_grounded_segment_passes() -> None:
    assert violations(full_length(CLEAN), SEGMENT_BUDGET_S, Facts()) == []


def test_an_invented_number_is_rejected() -> None:
    text = "Reuters reports Powell said rates stay at 4.75 percent."

    assert violations(full_length(text), SEGMENT_BUDGET_S, Facts()) == ["number:4.75"]


def test_an_entity_absent_from_the_payload_is_rejected() -> None:
    text = "Reuters reports that Janet Yellen said rates stay at 4.25 percent."

    assert violations(full_length(text), SEGMENT_BUDGET_S, Facts()) == ["entity:Janet Yellen"]


def test_a_missing_attribution_is_rejected() -> None:
    text = "Powell said rates stay at 4.25 percent."

    assert violations(full_length(text), SEGMENT_BUDGET_S, Facts(needs_attribution=True)) == [
        "attribution:Reuters"
    ]


def test_a_segment_40_percent_over_budget_is_rejected() -> None:
    assert kinds(violations(full_length(CLEAN), round(SEGMENT_BUDGET_S * 1.4), Facts())) == {
        "length"
    }


def test_a_segment_whose_words_run_40_percent_over_is_rejected_whatever_it_claims() -> None:
    # 2.5 words a second, so 98 seconds is 245 words, under a claimed 70 seconds.
    text = " ".join(["rates"] * 245)

    found = violations(text, SEGMENT_BUDGET_S, Facts())

    assert len(found) == 1 and found[0].startswith("length:reads 98s")


def test_a_segment_that_reads_short_is_rejected_whatever_it_claims() -> None:
    # EAR-34's live run: segments declared 70 seconds in about 60 words, and
    # read in 24. 60 words is 24 seconds, under the budget's floor.
    text = " ".join(["rates"] * 60)

    assert violations(text, SEGMENT_BUDGET_S, Facts()) == [
        f"length:reads 24s, under {MIN_BUDGET_SECONDS} (60 words, at least {MIN_BUDGET_WORDS})"
    ]


@pytest.mark.parametrize(
    ("words", "ok"),
    [
        (MIN_BUDGET_WORDS - 2, False),
        (MIN_BUDGET_WORDS, True),
        (MAX_BUDGET_WORDS, True),
        (MAX_BUDGET_WORDS + 3, False),
    ],
)
def test_the_word_budget_the_prompt_asks_for_reads_within_the_budget(words: int, ok: bool) -> None:
    assert (violations(" ".join(["rates"] * words), SEGMENT_BUDGET_S, Facts()) == []) is ok


@pytest.mark.parametrize(
    ("seconds", "ok"),
    [
        (MIN_BUDGET_SECONDS - 1, False),
        (MIN_BUDGET_SECONDS, True),
        (MAX_BUDGET_SECONDS, True),
        (MAX_BUDGET_SECONDS + 1, False),
    ],
)
def test_the_budget_is_within_a_quarter_either_way(seconds: int, ok: bool) -> None:
    assert (violations(full_length(CLEAN), seconds, Facts()) == []) is ok


def test_a_segment_in_the_voice_of_the_show_passes() -> None:
    story = Facts(
        title="Senate passes $48 billion transit funding bill",
        summary=(
            "The Senate voted 61-38 to fund transit systems including Metro in Washington. "
            "The bill now goes to the House."
        ),
        entities=[{"name": "Senate", "type": "org"}, {"name": "Metro", "type": "org"}],
        source="NPR News",
        needs_attribution=True,
    )
    text = (
        "NPR is reporting that the Senate has passed a forty-eight billion dollar transit bill. "
        "The vote was sixty-one to thirty-eight. Supporters call it overdue. "
        "For riders in Washington, Metro is in line for part of that money. "
        "Opponents say the cost is too high. Next, the bill goes to the House. "
        "Commuters will be watching closely. Nothing changes on the platform yet."
    )

    assert violations(full_length(text), SEGMENT_BUDGET_S, story) == []


# ── Numbers ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "payload"),
    [
        ("three point one percent", "inflation was 3.1%"),
        ("twenty-four to seventeen", "won 24-17"),
        ("three point one billion dollars", "a $3.1 billion deal"),
        ("3.1 billion", "three point one billion"),
        ("about two hundred and forty people", "240 people"),
        ("ten thousand homes", "10,000 homes"),
        ("in twenty twenty-six", "in 2026"),
        ("nineteen ninety", "since 1990"),
        ("about two thirds of voters", "66% of voters"),
        ("two thirds", "two-thirds of voters"),
        ("five million", "raised $5m"),
        ("5 metres", "a 5m wall"),
        ("a million people", "1,000,000 people"),
        ("one of the largest", "no figures here"),
        ("the G7 met in 5G", "no figures here"),
        ("the third time", "no figures here"),
        # Spelled compound ordinals (EAR-B23).
        ("his three hundredth career goal", "his 300th career goal"),
        ("his three-hundredth career goal", "his 300th career goal"),
        ("the twenty-first century", "the 21st century"),
        ("the three hundred and fifth game", "the 305th game"),
        ("its two thousandth flight", "its 2,000th flight"),
        ("a thirty-second ad", "a 30-second ad"),  # the unit, not 32nd
        ("the twenty-second time", "the 22nd time"),
        ("one fifth of voters", "20% of voters"),  # still a fraction
        ("the hundredth time", "no figures here"),  # a lone ordinal
    ],
)
def test_numbers_that_are_grounded(text: str, payload: str) -> None:
    assert ungrounded_numbers(text, payload) == []


@pytest.mark.parametrize(
    ("text", "payload", "missing"),
    [
        ("forty-one people", "42 people", ["41"]),
        ("about forty", "41 people", ["40"]),
        ("three point two percent", "3.1%", ["3.2"]),
        ("twenty-four to sixteen", "won 24-17", ["16"]),
        ("two thirds of voters", "40% of voters", ["0.6666666666666666"]),
        ("two people", "people were hurt", ["2"]),
        ("his four hundredth career goal", "his 300th career goal", ["400"]),
        ("his three hundred fourth career goal", "his 300th career goal", ["304"]),
        ("the twenty-second time", "the 21st time", ["22"]),
        ("a thirty-second ad", "a 31-second ad", ["32"]),
    ],
)
def test_numbers_that_are_not(text: str, payload: str, missing: list[str]) -> None:
    assert ungrounded_numbers(text, payload) == missing


# ── Entities ───────────────────────────────────────────────────────────────

PHRASES = [
    "World Health Organization warns on measles in Austria",
    "Jerome Powell of the Federal Reserve spoke. Russian officials and the Steelers replied.",
    "Guardian",
]


@pytest.mark.parametrize(
    "text",
    [
        "Powell spoke.",  # a surname alone
        "Jerome Powell's remarks.",  # a possessive
        "It was the WHO that warned.",  # an acronym
        "The Fed held.",  # a short form
        "Then the Steeler replied.",  # a near match
        "Russia replied.",  # a near match
        "President Powell spoke.",  # an office is not part of the name
        "Officials said so.",  # capitalized only by the sentence
        "He said: The plan stands.",  # a quoted sentence
        "the Guardian reports.",
        "Supporters call it overdue.",  # a group, capitalized only by the sentence
        "Nothing changes yet.",
        "Then Austrian officials replied.",  # an adjective of a name in the story
    ],
)
def test_entities_that_are_grounded(text: str) -> None:
    assert ungrounded_entities(text, PHRASES) == []


@pytest.mark.parametrize(
    ("text", "missing"),
    [
        ("Biden spoke.", ["Biden"]),  # a name can start a sentence
        ("It reached Australia today.", ["Australia"]),  # close to Austria, not it
        ("Then Jerome Biden spoke.", ["Jerome Biden"]),  # every word has to be found
        ("It happened on Tuesday.", ["Tuesday"]),  # an added date
    ],
)
def test_entities_that_are_not(text: str, missing: list[str]) -> None:
    assert ungrounded_entities(text, PHRASES) == missing


# ── Attribution ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("source", "credit"),
    [
        ("The Guardian World", "the Guardian reports"),
        ("BBC News World", "the BBC reports"),
        ("ESPN NFL", "ESPN reports"),
        ("NPR News", "NPR reports"),
        ("PBS NewsHour Politics", "PBS reports"),
        ("PBS NewsHour Politics", "PBS NewsHour reports"),
        ("Baltimore Orioles (MLB.com)", "the Baltimore Orioles say"),
        ("Federal Reserve press releases", "the Federal Reserve says"),
        ("Google AI Blog", "Google says"),
    ],
)
def test_an_outlet_can_be_credited_the_way_a_host_says_it(source: str, credit: str) -> None:
    story = Facts(source=source, needs_attribution=True)

    assert "attribution" not in kinds(violations(full_length(credit), SEGMENT_BUDGET_S, story))


def test_a_feed_section_is_not_enough_to_credit_an_outlet() -> None:
    story = Facts(source="ESPN NFL", needs_attribution=True)

    assert "attribution" in kinds(
        violations(full_length("The NFL said so."), SEGMENT_BUDGET_S, story)
    )


def test_a_city_does_not_credit_a_team_named_after_it() -> None:
    assert outlet_names("Baltimore Ravens") == ["Baltimore Ravens"]


def test_the_cited_outlet_counts_as_the_attribution() -> None:
    story = Facts(source="Reuters", cites_source="Nature", needs_attribution=True)

    assert violations(full_length("Nature reports Powell spoke."), SEGMENT_BUDGET_S, story) == []


# ── The cited outlet (EAR-B21: science-and-sport story 2) ─────────────────

WEBB = Facts(
    title="James Webb telescope finds ancient water and carbon dioxide ice around Beta Pictoris",
    summary=(
        "Astronomers using the James Webb Space Telescope detected water and carbon dioxide "
        "ice in the debris disk surrounding the young star Beta Pictoris."
    ),
    entities=[
        {"name": "James Webb Space Telescope", "type": "product"},
        {"name": "Beta Pictoris", "type": "place"},
        {"name": "Space Telescope Science Institute", "type": "org"},
    ],
    source="Ars Technica",
    cites_source="Science",
    needs_attribution=True,
)


def test_crediting_only_the_carrying_outlet_is_rejected_for_the_cited_one() -> None:
    text = "Ars Technica reports the James Webb Space Telescope found ice around Beta Pictoris."

    assert violations(full_length(text), SEGMENT_BUDGET_S, WEBB) == ["attribution:Science"]


def test_the_cited_outlet_is_required_without_needs_attribution_too() -> None:
    story = Facts(source="Reuters", cites_source="Nature")

    assert violations(full_length(CLEAN), SEGMENT_BUDGET_S, story) == ["attribution:Nature"]


@pytest.mark.parametrize(
    "text",
    [
        "Ars Technica, citing the journal Science, says Webb found ice around Beta Pictoris.",
        "According to Science, the James Webb Space Telescope found ice around Beta Pictoris.",
        "Science reports the James Webb Space Telescope found ice around Beta Pictoris.",
    ],
)
def test_crediting_the_cited_journal_passes(text: str) -> None:
    assert violations(full_length(text), SEGMENT_BUDGET_S, WEBB) == []


@pytest.mark.parametrize(
    "text",
    [
        "Ars Technica reports a win for planetary science around Beta Pictoris.",
        "Ars Technica reports the Space Telescope Science Institute found ice at Beta Pictoris.",
    ],
)
def test_the_word_science_does_not_credit_the_journal(text: str) -> None:
    assert violations(full_length(text), SEGMENT_BUDGET_S, WEBB) == ["attribution:Science"]


def test_a_cited_outlet_with_a_long_name_still_counts_by_its_full_or_short_name() -> None:
    story = Facts(source="WTOP Local", cites_source="CNBC Top News", needs_attribution=True)

    for text in ("CNBC reports Powell spoke.", "Powell spoke, CNBC Top News is reporting."):
        assert violations(full_length(text), SEGMENT_BUDGET_S, story) == []


def test_an_outlet_nobody_supplied_is_rejected_as_an_entity() -> None:
    assert violations(
        full_length("Bloomberg reports Powell spoke."), SEGMENT_BUDGET_S, Facts()
    ) == ["entity:Bloomberg"]


# ── Credits (EAR-34's live run, episode 7152, segment 5) ──────────────────

F1 = Facts(
    title="Wolff says Mercedes will not rush its upgrade",
    summary=(
        "Mercedes Formula 1 team principal Toto Wolff said the team will bring its "
        "upgrade to the next race only when it is ready."
    ),
    entities=[
        {"name": "Toto Wolff", "type": "person"},
        {"name": "Mercedes", "type": "org"},
    ],
    source="Formula 1",
    needs_attribution=True,
)
REUTERS_CREDIT = (
    "Reuters is reporting that Toto Wolff will not rush the Mercedes upgrade. "
    "Reuters notes that the team will bring it to the next race only when it is ready."
)


def test_a_credit_to_an_outlet_the_story_is_not_from_is_rejected() -> None:
    found = violations(full_length(REUTERS_CREDIT), SEGMENT_BUDGET_S, F1)

    assert "credit:Reuters" in found


def test_a_sentence_opening_credit_is_caught_though_the_entity_check_skips_it() -> None:
    # Both mentions open a sentence, and "Reuters" looks like "Supporters" there.
    assert ungrounded_entities(REUTERS_CREDIT, [F1.title, F1.summary, "Formula 1"]) == []
    assert credited_names(REUTERS_CREDIT) == ["Reuters"]


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("That is from the Guardian. Nvidia reports record revenue.", ["Nvidia"]),
        ("Metro runs in Washington. Reuters reports the line opens.", ["Reuters"]),
        ("The U.S. Senate reports a deal.", ["US Senate"]),
        ("That is from Run Test Wire. Nvidia reports record revenue.", ["Nvidia"]),
        ("Dr. Smith says so.", ["Smith"]),
    ],
)
def test_a_credited_name_does_not_run_back_across_a_sentence_end(
    text: str, names: list[str]
) -> None:
    assert credited_names(text) == names


def test_an_outlet_inside_another_name_does_not_credit_it() -> None:
    text = (
        "Reuters is reporting that Mercedes Formula 1 boss Toto Wolff will not rush the "
        "upgrade. The team will bring it to the next race only when it is ready."
    )

    found = violations(full_length(text), SEGMENT_BUDGET_S, F1)

    assert "credit:Reuters" in found
    assert "attribution:Formula 1" in found


def test_a_team_name_alone_is_not_attribution() -> None:
    text = "Toto Wolff says Mercedes Formula 1 will bring the upgrade only when it is ready."

    assert violations(full_length(text), SEGMENT_BUDGET_S, F1) == ["attribution:Formula 1"]


@pytest.mark.parametrize(
    "text",
    [
        "Formula 1 is reporting that Toto Wolff will not rush the Mercedes upgrade.",
        "According to Formula 1, Toto Wolff will not rush the Mercedes upgrade.",
        "Formula 1 reports that Mercedes Formula 1 boss Toto Wolff will not rush it.",
        "Toto Wolff says Mercedes will not rush it, Formula 1 reports.",
    ],
)
def test_crediting_the_real_source_passes(text: str) -> None:
    assert violations(full_length(text), SEGMENT_BUDGET_S, F1) == []


def test_crediting_the_cited_source_passes() -> None:
    story = Facts(
        title=F1.title,
        summary=F1.summary,
        entities=F1.entities,
        source="Formula 1",
        cites_source="Reuters",
        needs_attribution=True,
    )

    assert violations(full_length(REUTERS_CREDIT), SEGMENT_BUDGET_S, story) == []


@pytest.mark.parametrize(
    "text",
    [
        "Supporters say the plan is overdue. Analysts report it may pass.",
        "Officials said the plan stands. Researchers report it works.",
        "Toto Wolff says the upgrade waits. According to Wolff, it is not ready.",
    ],
)
def test_groups_and_people_in_the_story_are_not_false_credits(text: str) -> None:
    story = Facts(title=F1.title, summary=F1.summary, entities=F1.entities, source="Formula 1")

    assert not [reason for reason in violations(full_length(text), SEGMENT_BUDGET_S, story)
                if reason.startswith("credit:")]  # fmt: skip


def test_a_credit_to_a_name_the_story_contains_passes() -> None:
    assert (
        violations(
            full_length("The Federal Reserve says rates stay at 4.25 percent, Reuters reports."),
            SEGMENT_BUDGET_S,
            Facts(),
        )
        == []
    )


# ── False rejections (EAR-B18, from EAR-B5's and EAR-B16's live runs) ────

DELAYS = Facts(
    title="FAA orders flight cuts at Chicago O'Hare International Airport",
    summary=(
        "The FAA ordered airlines to cut flights at Chicago O'Hare International Airport "
        "after a shortage of controllers, and Nvidia shares fell on chip export rules. "
        "ETF experts said investors pulled 2 billion dollars from technology funds."
    ),
    entities=[
        {"name": "FAA", "type": "org"},
        {"name": "Chicago O'Hare International Airport", "type": "place"},
        {"name": "Nvidia", "type": "org"},
    ],
    source="CNBC Top News",
    needs_attribution=True,
)


@pytest.mark.parametrize(
    "text",
    [
        # A curly apostrophe where the entry has a straight one.
        "CNBC reports the FAA ordered cuts at Chicago O\u2019Hare International Airport.",
        "CNBC reports flights at O\u2019Hare\u2019s gates were cut.",
        # The lowercase tail of a compound whose head is a known name.
        "CNBC reports Nvidia-related funds fell after FAA-wide flight cuts.",
        # A sentence opening on an inflected common word.
        "Taken together, the FAA cuts and the Nvidia slide hit investors, CNBC reports.",
        "CNBC reports the FAA cut flights. Missing from the order is an end date.",
        "CNBC reports the FAA cut flights. Details remain scarce. Fans of flying wait.",
        "CNBC reports the FAA cut flights. Regional airports wait. Repeated delays follow.",
        "CNBC reports the FAA cut flights. Attention turns to Nvidia. Coaches wait too.",
        "CNBC reports the FAA cut flights. Throughout the day, delays grew.",
        # The outlet named by the feed's whole name.
        "CNBC Top News reports the FAA cut flights at O'Hare.",
        "The FAA cut flights at O'Hare, according to CNBC Top News.",
        "Nvidia shares fell, ETF experts said, speaking to CNBC Top News.",
        "ETF experts, speaking to CNBC Top News, said investors pulled two billion dollars.",
    ],
)
def test_good_segments_are_not_rejected_over_spelling_or_sentence_openers(text: str) -> None:
    assert violations(full_length(text), SEGMENT_BUDGET_S, DELAYS) == []


@pytest.mark.parametrize(
    ("text", "missing"),
    [
        # A bare word, though the dictionary lists it, is still a name.
        ("Musk spoke.", ["Musk"]),
        # The dictionary also lists these as names.
        ("Kelly spoke.", ["Kelly"]),
        ("Paris hosted it.", ["Paris"]),
        # A derived word is not stripped from a name it starts mid-run.
        ("Then Regional Transit spoke.", ["Regional Transit"]),
        # Used as a name mid-sentence, so a name at the start too.
        ("Gates spoke. Then Bill Gates left.", ["Gates", "Bill Gates"]),
        # A capitalized tail of a compound is part of the name.
        ("Then Powell-Biden spoke.", ["Powell-Biden"]),
    ],
)
def test_names_stay_names_after_the_common_word_rule(text: str, missing: list[str]) -> None:
    assert ungrounded_entities(text, PHRASES) == missing


def test_a_compound_of_an_unknown_name_is_still_rejected() -> None:
    assert ungrounded_entities("Then Tesla-related funds fell.", PHRASES) == ["Tesla-related"]


def test_an_adjective_of_a_name_in_the_entry_is_grounded() -> None:
    phrases = ["Congress seeks export rules", "Europe agreed."]
    text = "Then Congressional interest grew, and the European tour began."

    assert ungrounded_entities(text, phrases) == []
    assert ungrounded_entities("Then Canadian interest grew.", phrases) == ["Canadian"]


def test_an_acronym_the_entry_writes_may_be_spelled_out() -> None:
    phrases = ["Analyst says the U.S. is shifting under Trump", "The FAA cut flights."]
    text = "Then the United States shifted. Then the Federal Aviation Administration acted."

    assert ungrounded_entities(text, phrases) == []
    assert ungrounded_entities("Then the United Kingdom shifted.", phrases) == ["United Kingdom"]


# ── EAR-B20: generic names and bare common nouns ───────────────────────────

#: The thin-day frozen payload's analysis and glasses stories, as the entry has them.
POLITICS = Facts(
    title="Analyst Says U.S. Is Becoming More Socialist Under Trump 2.0",
    summary=(
        "An analyst stated that the U.S. is shifting toward increased state control under "
        "the second Trump administration. The analyst also discussed what changes might "
        "occur with a Democratic-controlled Congress."
    ),
    entities=[{"name": "U.S.", "type": "place"}, {"name": "Trump", "type": "person"}],
    source="MarketWatch Top Stories",
    needs_attribution=True,
    claim_type="analysis",
)
GLASSES = Facts(
    title="Apple preparing to announce first smart glasses at WWDC in June 2024",
    summary=(
        "Apple\u2019s first smart glasses without augmented reality features are expected to "
        "be announced at WWDC in June 2024 with shipments later that year."
    ),
    entities=[
        {"name": "Apple", "type": "org"},
        {"name": "WWDC", "type": "event"},
        {"name": "Mark Gurman", "type": "person"},
    ],
    source="The Verge",
    cites_source="Bloomberg",
    needs_attribution=True,
)
CONGRESS = Facts(
    title="Congress seeks to tighten AI chip export rules",
    summary="Members of Congress from both parties called for stricter export controls.",
    entities=[],
    source="MarketWatch Top Stories",
    needs_attribution=True,
    claim_type="analysis",
)
SPACE = Facts(
    title="Probe reaches orbit around an asteroid",
    summary="NASA said the probe reached orbit after a three year trip.",
    entities=[{"name": "NASA", "type": "org"}],
    source="Ars Technica",
)


@pytest.mark.parametrize(
    ("text", "story"),
    [
        # A bare common noun opening a sentence.
        ("Industry observers highlighted by Bloomberg see a test for Apple.", GLASSES),
        ("Coverage suggests Apple is ready, Bloomberg reports.", GLASSES),
        # The country by its everyday names, for the entry's "U.S.".
        ("MarketWatch reports an analyst sees American policy shifting under Trump.", POLITICS),
        ("MarketWatch reports an analyst sees US policy shifting under Trump.", POLITICS),
        # A party by its members or full name, and Congress by where it sits.
        ("MarketWatch reports Democrats on Capitol Hill may change course.", POLITICS),
        ("MarketWatch reports the Democratic Party could take Congress.", POLITICS),
        # The country, for an entry about Congress.
        ("MarketWatch reports Congress may tighten US rules, says an analyst.", CONGRESS),
        # A sentence opening on the common head of a compound.
        (
            "MarketWatch reports the analyst's view. High-profile changes loom for Congress.",
            CONGRESS,
        ),
        # A body anyone may mention.
        ("Ars Technica reports NASA's probe left Earth, far from the Sun.", SPACE),
        # An acronym of the entry's lowercase phrase, and WWDC spelled out.
        ("Bloomberg reports the glasses drop AR at the Worldwide Developers Conference.", GLASSES),
    ],
)
def test_generic_names_and_bare_nouns_do_not_drop_a_good_segment(text: str, story: Facts) -> None:
    assert violations(full_length(text), SEGMENT_BUDGET_S, story) == []


@pytest.mark.parametrize(
    ("text", "missing"),
    [
        # Invented people and outlets, sentence-opening or not (Done when).
        ("Musk said the plan is sound.", ["Musk"]),
        ("Biden spoke.", ["Biden"]),
        ("Bloomberg reports Powell spoke.", ["Bloomberg"]),
        ("Then Congress acted.", ["Congress"]),
        # A generic name only with what it stands for in the entry.
        ("Then American officials spoke.", ["American"]),
        ("Then Democrats acted on Capitol Hill.", ["Democrats", "Capitol Hill"]),
        ("Then the Democratic Party acted.", ["Democratic Party"]),
        # An allowed body does not carry a name it starts.
        ("Then Moon Jae-in spoke.", ["Moon Jae-in"]),
        ("Then Sun Microsystems spoke.", ["Sun Microsystems"]),
        # A sentence-opening compound of a name is still that name.
        ("Musk-backed firms fell.", ["Musk-backed"]),
        # A bare dictionary word that is a name still is one.
        ("Pentagon officials spoke.", ["Pentagon"]),
        ("Trump spoke.", ["Trump"]),
    ],
)
def test_the_generic_name_rules_still_reject_names_the_entry_lacks(
    text: str, missing: list[str]
) -> None:
    assert ungrounded_entities(text, PHRASES) == missing


def test_a_generic_name_is_still_no_credit() -> None:
    found = violations(full_length("The Sun reports Powell spoke."), SEGMENT_BUDGET_S, Facts())
    assert found == ["credit:Sun"]
    found = violations(
        full_length("The Democratic Party says the U.S. shifts under Trump."),
        SEGMENT_BUDGET_S,
        POLITICS,
    )
    assert "credit:Democratic Party" in found


def test_an_acronym_of_a_lowercase_phrase_needs_content_words() -> None:
    phrases = ["Rules on augmented reality apply under new rules."]

    assert ungrounded_entities("Then AR apps grew.", phrases) == []
    assert ungrounded_entities("Then the UN acted.", phrases) == ["UN"]
    assert ungrounded_entities("Then VR apps grew.", phrases) == ["VR"]


def test_a_spelled_out_acronym_has_to_fit_letter_for_letter() -> None:
    phrases = ["Apple will speak at WWDC.", "The FAA acted."]

    assert ungrounded_entities("Then Worldwide Developers Conference.", phrases) == []
    assert ungrounded_entities("Then World Developers Conference.", phrases) == [
        "World Developers Conference"
    ]
    assert ungrounded_entities("Then Fake Alarm.", phrases) == ["Fake Alarm"]


# ── Spelled-out ordinals and wire services (EAR-B23) ───────────────────────

MILESTONE = Facts(
    title="Ovechkin aiming for his 300th career goal",
    summary="Alex Ovechkin is aiming for his 300th career goal against the Rangers.",
    entities=[{"name": "Alex Ovechkin", "type": "person"}],
    source="ESPN NHL",
)


@pytest.mark.parametrize("ordinal", ["three hundredth", "three-hundredth"])
def test_a_spelled_ordinal_grounds_the_entrys_figure(ordinal: str) -> None:
    text = f"Ovechkin is aiming for his {ordinal} career goal."

    assert "number" not in kinds(violations(full_length(text), SEGMENT_BUDGET_S, MILESTONE))


@pytest.mark.parametrize(
    ("ordinal", "number"), [("four hundredth", "400"), ("three hundred fourth", "304")]
)
def test_a_wrong_spelled_ordinal_is_still_rejected(ordinal: str, number: str) -> None:
    text = f"Ovechkin is aiming for his {ordinal} career goal."

    assert f"number:{number}" in violations(full_length(text), SEGMENT_BUDGET_S, MILESTONE)


def test_an_entrys_spelled_ordinal_grounds_its_cardinal() -> None:
    story = Facts(
        title="Rory McIlroy wins eighth Race to Dubai title",
        summary="Rory McIlroy secured his eighth Race to Dubai title, equaling the record.",
        entities=[{"name": "Rory McIlroy", "type": "person"}],
        source="BBC Sport Golf",
    )
    text = "Rory McIlroy has now won the Race to Dubai title eight times."
    assert "number" not in kinds(violations(full_length(text), SEGMENT_BUDGET_S, story))
    text = "Rory McIlroy has now won the Race to Dubai title nine times."
    assert "number:9" in violations(full_length(text), SEGMENT_BUDGET_S, story)


WIRE = Facts(
    title="Metro fare rise approved",
    summary="Metro approved a fare rise in Washington, officials said.",
    entities=[{"name": "Metro", "type": "org"}],
    source="WTOP Local",
    cites_source="AP",
    needs_attribution=True,
)


@pytest.mark.parametrize(
    "credit",
    [
        "WTOP, citing the Associated Press, reports that Metro approved a fare rise.",
        "WTOP, citing AP, reports that Metro approved a fare rise.",
        "According to the Associated Press, Metro approved a fare rise.",
        "The Associated Press reports that Metro approved a fare rise.",
    ],
)
def test_a_wire_service_may_be_credited_by_either_name(credit: str) -> None:
    assert violations(full_length(credit), SEGMENT_BUDGET_S, WIRE) == []


def test_the_aliases_run_both_ways_and_cover_other_wires() -> None:
    story = Facts(source="Agence France-Presse", needs_attribution=True)
    assert violations(full_length("AFP reports Powell spoke."), SEGMENT_BUDGET_S, story) == []
    story = Facts(source="Associated Press", needs_attribution=True)
    assert violations(full_length("AP reports Powell spoke."), SEGMENT_BUDGET_S, story) == []


@pytest.mark.parametrize(
    ("credit", "outlet"),
    [
        ("WTOP, citing Reuters, reports that Metro approved a fare rise.", "Reuters"),
        ("According to AFP, Metro approved a fare rise.", "AFP"),
        ("According to Agence France-Presse, Metro approved a fare rise.", "Agence France-Presse"),
        (
            "According to United Press International, Metro approved a fare rise.",
            "United Press International",
        ),
    ],
)
def test_a_wire_service_the_story_lacks_is_still_rejected(credit: str, outlet: str) -> None:
    # A name the entry lacks is rejected as an entity, which stands for the credit.
    found = violations(full_length(credit), SEGMENT_BUDGET_S, WIRE)
    assert {f"entity:{outlet}", f"credit:{outlet}"} & set(found)


def test_a_feed_name_inside_a_longer_name_still_does_not_credit_it() -> None:
    story = Facts(source="CNBC Top News", needs_attribution=True)

    assert "attribution" in kinds(
        violations(full_length("Powell spoke on CNBC Top News Asia."), SEGMENT_BUDGET_S, story)
    )


# ── Bare openers, implied countries and both parties (EAR-B22) ─────────────

SPY = Facts(
    title="Nvidia CEO Jensen Huang involved in Chinese spy plot investigation",
    summary=(
        "Nvidia CEO Jensen Huang has been reported as a possible target of a Chinese spy plot "
        "according to The New York Times. This has raised concerns about national security."
    ),
    entities=[
        {"name": "Jensen Huang", "type": "person"},
        {"name": "Nvidia", "type": "org"},
        {"name": "The New York Times", "type": "org"},
    ],
    source="The Verge",
    cites_source="The New York Times",
    needs_attribution=True,
)
RONALDINHO = Facts(
    title="Ronaldinho joins Italian Serie C team Ravenna",
    summary="Ronaldinho signed with Italian Serie C team Ravenna, the club said.",
    entities=[{"name": "Ronaldinho", "type": "person"}, {"name": "Ravenna", "type": "org"}],
    source="ESPN Soccer",
    needs_attribution=True,
)


@pytest.mark.parametrize(
    "opener",
    [
        "Multiple reports point the same way.",
        "Specific details remain unclear.",
        "Federal officials have not commented.",
        "Department officials have not commented.",
        "Future steps remain unclear.",
        "Nonetheless, the details remain unclear.",
        "Several questions remain.",
    ],
)
def test_a_sentence_may_open_on_a_bare_adjective_or_adverb(opener: str) -> None:
    text = f"The Verge, citing The New York Times, reports on Nvidia. {opener}"

    assert violations(full_length(text), SEGMENT_BUDGET_S, SPY) == []


def test_a_name_a_bare_opener_heads_still_has_its_other_words_checked() -> None:
    assert ungrounded_entities("Federal Bureau officials spoke.", PHRASES) == ["Bureau"]
    # Mid-sentence the word is a name again, and the entry has to have it.
    assert ungrounded_entities("Then Department officials spoke.", PHRASES) == ["Department"]


def test_a_country_counts_for_the_entrys_adjective() -> None:
    text = "The Verge, citing The New York Times, reports Nvidia's CEO was a target of China."
    assert violations(full_length(text), SEGMENT_BUDGET_S, SPY) == []
    text = "ESPN reports Ronaldinho will play in Italy for Ravenna."
    assert violations(full_length(text), SEGMENT_BUDGET_S, RONALDINHO) == []


@pytest.mark.parametrize(
    ("text", "story", "missing"),
    [
        # A nationality or country the entry only implies is the model's own
        # knowledge: the story never says the plot is about the U.S.
        ("Then American officials spoke about Nvidia.", SPY, "entity:American"),
        ("Then US officials spoke about Nvidia.", SPY, "entity:US"),
        ("Then Washington responded to the Chinese plot.", SPY, "entity:Washington"),
        ("ESPN reports the Brazilian joins Ravenna.", RONALDINHO, "entity:Brazilian"),
        ("ESPN reports Ronaldinho, from Brazil, joins Ravenna.", RONALDINHO, "entity:Brazil"),
        # The White House implies the president acted.
        ("Then the White House responded.", CONGRESS, "entity:White House"),
    ],
)
def test_a_country_the_entry_only_implies_is_still_rejected(
    text: str, story: Facts, missing: str
) -> None:
    assert missing in violations(full_length(text), SEGMENT_BUDGET_S, story)


def test_both_parties_of_congress_are_democrats_and_republicans() -> None:
    text = "MarketWatch reports Democratic and Republican members want rules, says an analyst."
    assert violations(full_length(text), SEGMENT_BUDGET_S, CONGRESS) == []
    # Not for "both parties" outside Congress, nor Congress without both parties.
    deal = Facts(summary="Both parties to the deal signed it in Washington.")
    assert "entity:Democrats" in violations(
        full_length("Then Democrats signed it."), SEGMENT_BUDGET_S, deal
    )
    assert ungrounded_entities(
        "Then Democrats acted.", ["Congress called for stricter export controls."]
    ) == ["Democrats"]


def test_a_wire_service_the_entry_names_may_be_credited_by_its_other_name() -> None:
    story = Facts(summary="Jerome Powell said the Federal Reserve held rates, the AP said.")
    text = "According to the Associated Press, Jerome Powell held rates, Reuters reports."
    assert violations(full_length(text), SEGMENT_BUDGET_S, story) == []
    text = "According to Agence France-Presse, Jerome Powell held rates, Reuters reports."
    assert "entity:Agence France-Presse" in violations(full_length(text), SEGMENT_BUDGET_S, story)


# ── The stage ──────────────────────────────────────────────────────────────


@pytest.fixture
def items(conn: Connection, new_source: NewSource) -> Items:
    # Four outlets in turn, so no story is passed over for the per-source cap.
    return Items(
        conn,
        *(
            new_source(name, source_class="outlet", trust_score=0.9)
            for name in ("Guardian", "BBC", "NPR", "PBS")
        ),
    )


async def run(
    conn: Connection, client: FakeLLMClient, report: ScriptReport | None = None
) -> ScriptReport:
    cluster(conn, episode_date=DAY)
    return await script(
        conn,
        client,
        episode_date=DAY,
        config=CONFIG,
        budget=TokenBudget(limit=10_000_000),
        report=report,
    )


def spoil(*positions: int) -> Callable[[list[dict[str, Any]]], list[dict[str, Any]]]:
    """Add an invented number to the segments at ``positions``."""

    def edit(segs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        for position in positions:
            segs[position]["text"] += " It cost 987654 dollars."
        return segs

    return edit


def aired(conn: Connection) -> list[dict[str, Any]]:
    return [r for r in segments(conn) if r["kind"] == "story"]


@pytest.mark.anyio
async def test_a_clean_draft_takes_one_call(conn: Connection, items: Items) -> None:
    items.many(6)

    report = await run(conn, FakeLLMClient([answer()]))

    assert report.completions == 1
    assert report.grounding_checked == 6
    assert report.grounding_rejected == 0
    assert report.grounding_rejection_rate == 0
    assert len(aired(conn)) == 6


@pytest.mark.anyio
async def test_a_failing_segment_is_regenerated_with_the_reason(
    conn: Connection, items: Items
) -> None:
    items.many(6)
    client = FakeLLMClient([answer(spoil(0)), answer()])

    report = await run(conn, client)

    assert report.completions == 2
    assert report.grounding_rejected == 1
    assert report.grounding_dropped == 0
    assert len(aired(conn)) == 6
    assert not any("987654" in r["script_text"] for r in aired(conn))
    first, second = (prompt_payload(r) for r in client.requests)
    assert "rejected" not in first
    assert second["rejected"] == [
        {"story_id": story_ids(client.requests[0])[0], "reasons": ["number:987654"]}
    ]


@pytest.mark.anyio
async def test_a_short_segment_is_regenerated_with_its_length(
    conn: Connection, items: Items
) -> None:
    items.many(6)

    def shorten(segs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        segs[0]["text"] = " ".join(segs[0]["text"].split()[:30])
        return segs

    client = FakeLLMClient([answer(shorten), answer()])

    report = await run(conn, client)

    assert report.grounding_rejected == 1
    assert len(aired(conn)) == 6
    reasons = prompt_payload(client.requests[1])["rejected"][0]["reasons"]
    assert [reason.split(" ")[0] for reason in reasons] == ["length:reads"]


@pytest.mark.anyio
async def test_a_segment_failing_twice_is_dropped_and_the_episode_runs_short(
    conn: Connection, items: Items
) -> None:
    items.many(MIN_SEGMENTS)
    bad = answer(spoil(0, 1))

    # Every story was picked, so nothing is left to backfill with: the episode
    # runs short, and one more call rewrites the open for the stories left.
    report = await run(conn, FakeLLMClient([bad, bad, reframed]))

    assert report.completions == 3
    assert report.backfill_calls == 0
    assert report.reframed
    assert report.grounding_dropped == 2
    assert len(aired(conn)) == MIN_SEGMENTS - 2
    assert episode_status(conn) == "scripted"
    assert report.segments_written == MIN_SEGMENTS - 2 + 2


@pytest.mark.anyio
async def test_a_regeneration_never_loses_a_segment_that_passed(
    conn: Connection, items: Items
) -> None:
    items.many(5)
    client = FakeLLMClient([answer(spoil(0)), answer(spoil(1))])

    report = await run(conn, client)

    assert report.grounding_rejected == 2
    assert report.grounding_dropped == 0
    assert len(aired(conn)) == 5
    assert not any("987654" in r["script_text"] for r in aired(conn))


@pytest.mark.anyio
async def test_an_unusable_regeneration_still_airs_what_passed(
    conn: Connection, items: Items
) -> None:
    items.many(5)

    report = await run(conn, FakeLLMClient([answer(spoil(0)), "not json", reframed]))

    assert report.completions == 3
    assert report.grounding_dropped == 1
    assert len(aired(conn)) == 4
    assert episode_status(conn) == "scripted"


@pytest.mark.anyio
async def test_there_is_no_third_attempt_after_a_rescued_unusable_draft(
    conn: Connection, items: Items
) -> None:
    items.many(5)

    client = FakeLLMClient(["not json", answer(spoil(0)), reframed])
    report = await run(conn, client)

    # The third call only reframes the open; it is not a third attempt.
    assert report.completions == 3
    assert "written" in prompt_payload(client.requests[2])
    assert report.grounding_dropped == 1
    assert len(aired(conn)) == 4


@pytest.mark.anyio
async def test_nothing_left_after_grounding_fails_the_episode(
    conn: Connection, items: Items
) -> None:
    items.many(5)
    bad = answer(spoil(0, 1, 2, 3, 4))

    with pytest.raises(ScriptError, match="no segment passed grounding"):
        await run(conn, FakeLLMClient([bad, bad]))

    assert segments(conn) == []
    assert episode_status(conn) == "failed"


@pytest.mark.anyio
async def test_the_rejection_rate_is_logged(
    conn: Connection, items: Items, caplog: pytest.LogCaptureFixture
) -> None:
    items.many(5)
    caplog.set_level(logging.INFO, logger="earbrief.script")

    report = await run(conn, FakeLLMClient([answer(spoil(0)), answer()]))

    assert report.grounding_checked == 10
    assert report.grounding_rejection_rate == pytest.approx(0.1)
    assert "grounding: 1 of 10 segments rejected (10.0%), 0 dropped (number:1)" in caplog.text


@pytest.mark.anyio
async def test_a_single_source_story_needs_its_outlet_named(conn: Connection, items: Items) -> None:
    items.many(5)

    def uncredited(request: LLMRequest) -> str:
        body = json.loads(answer()(request))
        first = prompt_payload(request)["stories"][0]
        body["segments"][0] = grounded(first) | {"text": f"{first['title']}."}
        return json.dumps(body)

    report = await run(conn, FakeLLMClient([uncredited, uncredited, reframed]))

    assert report.grounding_dropped == 1
    assert len(aired(conn)) == 4


# ── Speculation ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("guess", "hedge"),
    [
        ("The decision could signal more cuts.", "speculation:could"),
        ("It might hurt borrowers.", "speculation:might"),
        ("Officials may have to answer for it.", "speculation:may"),
        ("The next step is likely a hearing.", "speculation:likely"),
        ("Rates are expected to fall.", "speculation:expected"),
        ("It remains to be seen what follows.", "speculation:remains to be seen"),
    ],
)
def test_a_guess_on_a_plain_report_is_speculation(guess: str, hedge: str) -> None:
    assert violations(full_length(f"{CLEAN} {guess}"), SEGMENT_BUDGET_S, Facts()) == [hedge]


@pytest.mark.parametrize(
    "text",
    [
        "People could see it from the street.",  # "could" as ability, not a guess
        "Reuters reported it in May.",  # the month
    ],
)
def test_ordinary_words_are_not_speculation(text: str) -> None:
    assert hedges(text) == []
    assert speculation(text, Facts()) == []


def test_a_tentative_entry_may_be_told_tentatively() -> None:
    facts = Facts(summary="Jerome Powell said the Federal Reserve expects to cut rates.")
    assert speculation("Rates are expected to fall and may keep falling.", facts) == []


@pytest.mark.parametrize("claim_type", ["analysis", "opinion"])
def test_an_argument_may_be_told_as_one(claim_type: str) -> None:
    assert speculation("Rates could shift demand.", Facts(claim_type=claim_type)) == []
