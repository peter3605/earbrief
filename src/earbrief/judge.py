"""The automated judge: score a script draft before it is voiced (design section 7, stage 5).

Grounding (:mod:`earbrief.grounding`) is the deterministic check that every
name and number is in the payload. The judge is the part code cannot do: a
small model reads the whole draft and scores it 1-5 on four things,

- **voice**: does it sound like one show, in the voice guide's register;
- **transitions**: does the episode flow when read with the section labels code
  speaks before each story (code speaks them, so a draft is not marked down for
  lacking bridges of its own);
- **repetition**: does it retell what yesterday's episode already said;
- **grounding**: does it claim more than its sources, or state analysis,
  opinion or a single-source report as plain fact.

``judge_score`` is their mean, to one decimal, and is what ``episodes`` stores;
the four scores and the judge's notes go in ``judge_detail`` beside it, so a low
score can be read back and argued with. A draft under :data:`THRESHOLD` (3.5,
design section 10) is worth a rewrite.

**How it shares the one regeneration** is the script stage's business
(:func:`earbrief.script.script`): there is one regeneration per episode, and an
unusable draft or a grounding failure has first claim on it. This module only
scores.

**The judge never fails an episode.** A reply that is not a valid verdict, or a
spent token budget, gives no score: the script still airs, with ``judge_score``
NULL, and the reason is logged. A provider error is not caught here: it fails
the stage the way a failing script call does.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from sqlalchemy import Connection, text

from earbrief import sections as section_map
from earbrief.listeners import PRIMARY
from earbrief.llm import (
    BudgetExhaustedError,
    LLMClient,
    LLMRequest,
    LLMUnavailableError,
    TokenBudget,
)

if TYPE_CHECKING:
    from earbrief.script import Draft, Pick

log = logging.getLogger(__name__)

TASK = "judge"
#: The scores a verdict carries, in this order.
CRITERIA = ("voice", "transitions", "repetition", "grounding")
#: A draft scoring under this is regenerated, if the episode has a regeneration left.
THRESHOLD = 3.5
MAX_NOTES = 1000

SYSTEM = """\
You are the editor of a private daily news podcast. You read one episode's
script before it is voiced and score it. You do not rewrite it.

Input is JSON: {"date", "draft": {"open", "segments": [{"story_id", "section", "text"}],
"signoff"}, "stories": [{"story_id", "title", "summary", "entities",
"claim_type", "source", "cites_source", "needs_attribution"}], "yesterday":
["..."]}. "stories" is everything the writer was allowed to say. "yesterday"
is the previous episode's story segments, and may be empty. A segment's "section"
is the label code speaks aloud before it ("In sports"); the writer does not write
it.

Score each criterion from 1 (bad) to 5 (good), as an integer:
- voice: one consistent, plain, spoken register, like one host on one show.
- transitions: code speaks each segment's "section" label before it, and those
  labels are the episode's transitions. The writer was told not to write its own,
  so do not mark a draft down for missing bridges between stories. Score whether
  the episode flows when read with the labels: no segment restating its label
  ("In sports, ..."), no list-like run of disconnected sentences inside a segment,
  and a coherent open and signoff.
- repetition: 5 if it repeats nothing from "yesterday" and nothing within itself;
  lower for each retold story or recycled phrase.
- grounding: 5 if every claim is in that story's entry and attributed as its
  claim_type requires (analysis and opinion attributed, a needs_attribution story
  credited to its outlet); lower for anything stated beyond its source.

Reply with JSON only, no prose and no code fence:
{"voice": <int>, "transitions": <int>, "repetition": <int>, "grounding": <int>,
 "notes": "..."}
"notes" says, in at most three short sentences, what most needs fixing. The
writer reads it if the draft is rewritten.

The voice guide the writer was given, which "voice" is scored against:

"""


@dataclass(frozen=True)
class JudgeConfig:
    model: str
    threshold: float = THRESHOLD

    @classmethod
    def from_env(cls) -> JudgeConfig:
        return cls(
            model=os.environ.get("JUDGE_MODEL") or "small",
            threshold=float(os.environ.get("JUDGE_THRESHOLD") or THRESHOLD),
        )


@dataclass(frozen=True)
class Verdict:
    scores: Mapping[str, int]
    notes: str

    @property
    def score(self) -> float:
        """The ``judge_score``: the mean of the four criteria, to one decimal."""
        return round(sum(self.scores[c] for c in CRITERIA) / len(CRITERIA), 1)

    def detail(self) -> dict[str, Any]:
        """What ``episodes.judge_detail`` stores."""
        return {**{c: self.scores[c] for c in CRITERIA}, "notes": self.notes}


# ── Validation ─────────────────────────────────────────────────────────────


def _strip_fence(reply: str) -> str:
    reply = reply.strip()
    match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", reply, flags=re.DOTALL)
    return match.group(1) if match else reply


def parse_verdict(reply: str) -> Verdict | None:
    """The verdict in a reply, or None unless every criterion is an integer 1-5."""
    try:
        document = json.loads(_strip_fence(reply))
    except json.JSONDecodeError:
        return None
    if not isinstance(document, dict):
        return None
    scores: dict[str, int] = {}
    for criterion in CRITERIA:
        value = document.get(criterion)
        # bool is an int subclass, so True would otherwise pass as 1.
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 5:
            return None
        scores[criterion] = value
    notes = document.get("notes")
    notes = notes.strip()[:MAX_NOTES] if isinstance(notes, str) else ""
    return Verdict(scores, notes)


# ── Prompt ─────────────────────────────────────────────────────────────────


def build_prompt(
    episode_date: dt.date, draft: Draft, picks: Sequence[Pick], yesterday: Sequence[str]
) -> str:
    sent = {segment.story_id for segment in draft.segments}
    # The same wording the voicing path speaks, and the same fallback for a story
    # with no pick (script._write), so the judge sees what the listener hears.
    sections = {pick.story_id: pick.section for pick in picks}
    return json.dumps(
        {
            "date": episode_date.isoformat(),
            "draft": {
                "open": draft.open,
                "segments": [
                    {
                        "story_id": s.story_id,
                        "section": section_map.spoken(
                            sections.get(s.story_id, section_map.FALLBACK_SECTION)
                        ),
                        "text": s.text,
                    }
                    for s in draft.segments
                ],
                "signoff": draft.signoff,
            },
            "stories": [
                {
                    "story_id": pick.story_id,
                    "title": pick.title,
                    "summary": pick.summary,
                    "entities": pick.entities,
                    "claim_type": pick.claim_type,
                    "source": pick.source,
                    "cites_source": pick.cites_source,
                    "needs_attribution": pick.needs_attribution,
                }
                for pick in picks
                if pick.story_id in sent
            ],
            "yesterday": list(yesterday),
        },
        ensure_ascii=False,
    )


def prompt_payload(request: LLMRequest) -> dict[str, Any]:
    """What a judge request carries. For responders and tests."""
    return json.loads(request.prompt)


_YESTERDAY = text("""
    SELECT g.script_text
    FROM segments g
    JOIN episodes e ON e.id = g.episode_id
    WHERE e.listener_id = :listener AND e.episode_date = :day AND g.kind = 'story'
    ORDER BY g.position
""")


def yesterday(conn: Connection, episode_date: dt.date, *, listener_id: int = PRIMARY) -> list[str]:
    """The listener's previous day's story segments, as scripted. Empty if there was none."""
    day = episode_date - dt.timedelta(days=1)
    return list(conn.execute(_YESTERDAY, {"listener": listener_id, "day": day}).scalars())


# ── The call ───────────────────────────────────────────────────────────────


async def judge(
    client: LLMClient,
    config: JudgeConfig,
    budget: TokenBudget,
    *,
    episode_date: dt.date,
    draft: Draft,
    picks: Sequence[Pick],
    yesterday: Sequence[str],
    voice_guide: str = "",
) -> Verdict | None:
    """Score ``draft``. One small-model call; None if there is no usable verdict."""
    try:
        budget.check()
    except BudgetExhaustedError as exc:
        log.warning("judge: not scored: %s", exc)
        return None
    try:
        completion = await client.complete(
            LLMRequest(
                model=config.model,
                system=SYSTEM + voice_guide.strip() + "\n",
                prompt=build_prompt(episode_date, draft, picks, yesterday),
                max_output_tokens=400,
                task=TASK,
            )
        )
    except LLMUnavailableError as exc:
        # The draft already passed grounding; an outage only costs the score.
        log.warning("judge: not scored: %s", exc)
        return None
    budget.charge(completion.input_tokens + completion.output_tokens)
    verdict = parse_verdict(completion.text)
    if verdict is None:
        log.warning("judge: not scored: the reply was not a verdict: %r", completion.text[:200])
        return None
    log.info(
        "judge: %.1f (%s)%s",
        verdict.score,
        " ".join(f"{c}:{verdict.scores[c]}" for c in CRITERIA),
        f": {verdict.notes}" if verdict.notes else "",
    )
    return verdict


# ── Offline responder (LLM_PROVIDER=fake) ──────────────────────────────────


def offline_reply(request: LLMRequest) -> str:
    """A deterministic verdict, so an offline run stores a score. Not a judgement.

    It passes every draft, marking repetition down only when a segment is word for
    word one of yesterday's, which the offline script does for a story that airs
    two days running.
    """
    payload = prompt_payload(request)
    repeated = {s["text"] for s in payload["draft"]["segments"]} & set(payload["yesterday"])
    return json.dumps(
        {
            "voice": 4,
            "transitions": 4,
            "repetition": 2 if repeated else 5,
            "grounding": 5,
            "notes": "Offline judge: a fixed verdict, not a reading of the script.",
        }
    )


RESPONDERS = {TASK: offline_reply}
