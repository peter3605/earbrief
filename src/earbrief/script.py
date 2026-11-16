"""Stage 5: script.

Write one episode's script from the day's top stories as structured segments:
an open, 5-7 story segments and a sign-off (design sections 4 and 7). Each is
its own ``segments`` row, so TTS and listening data can work per segment later.

v0 cuts this down, per section 15:

- **Selection is** :mod:`earbrief.rank`, over every story in the episode's
  window, against the profile vector (:mod:`earbrief.profile`) once setup has
  seeded one, and without the similarity term until then.
  The listener's active preference rules (:mod:`earbrief.preferences`) apply
  there, and their ``style`` notes go into the prompt.
- **One script call, then the judge.** The reply is validated outside the model. A
  segment with a bad id, empty text or an ``est_seconds`` outside 45-95 is
  dropped. A draft left with fewer than five segments (or, on a thin day, fewer
  than every story sent), or with no open or no sign-off, gets one retry. If
  that also fails, the episode is marked ``failed`` and nothing is written
  ("no garbage episodes", section 11).
- **A thin day is a short episode.** Five to seven stories is the aim, but
  fewer than five eligible stories gives a shorter episode, never a failed run
  (section 11). Only a day with no eligible story at all has no episode.

The prompt's factual rules are in this module and the voice is in
``prompts/voice.md``, read on every run. That way the voice can change without
a deploy, and editing the voice file cannot loosen the "only facts in the
payload" rule.

**Grounding** (:mod:`earbrief.grounding`) checks each surviving segment against
its own story. A draft with a failing segment gets one regeneration, told why,
and any segment that still fails is dropped: the episode runs shorter rather
than not at all. Only a draft with no story segment left fails the episode.

**The judge** (:mod:`earbrief.judge`, when ``ScriptConfig.judge`` is set) then
scores the draft that would air. There is one regeneration per episode, not one
per check, and an unusable draft or a grounding failure has first claim on it:

- If grounding used it, the judged draft airs whatever its score. A low score
  is stored and logged; there is no third script call.
- If not, and the draft scores under the threshold, the regeneration is spent
  on the judge's notes. The rewrite goes back through grounding, a rewritten
  segment that fails it keeps the first draft's version (which passed), and the
  result is judged again. **It airs only if it scores higher**; otherwise the
  first draft airs. Either way the stored ``judge_score`` is the score of the
  script in ``segments``, so the judge makes at most two calls.
- No usable verdict (a malformed reply, a spent budget) is no score, never a
  failed episode: the script airs with ``judge_score`` NULL.

As with normalize, **the caller owns the transaction**.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import re
import sys
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anyio
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from earbrief import judge as judges
from earbrief.db import database_url
from earbrief.grounding import (
    MAX_BUDGET_SECONDS,
    MAX_BUDGET_WORDS,
    MIN_BUDGET_SECONDS,
    MIN_BUDGET_WORDS,
    WORDS_PER_SECOND,
    spoken_seconds,
    violations,
)
from earbrief.judge import JudgeConfig, Verdict
from earbrief.llm import (
    BudgetExhaustedError,
    LLMClient,
    LLMRequest,
    LLMUnavailableError,
    ProviderNotConfiguredError,
    TokenBudget,
    client_from_env,
)
from earbrief.local import LocalSegment
from earbrief.preferences import Rule, active_rules, style_notes
from earbrief.profile import embedding as profile_embedding
from earbrief.rank import DEFAULT_PATH as DEFAULT_RANKING_PATH
from earbrief.rank import Candidate, load_config, select

log = logging.getLogger(__name__)

TASK = "script"
#: The story segments a draft must keep, when at least this many were sent.
#: On a thin day the floor is every story sent instead (see :func:`required`).
MIN_SEGMENTS = 5
MAX_SEGMENTS = 7
#: The ``est_seconds`` a segment may have at all. This is a shape check, and
#: grounding then holds it to the tighter per-segment budget.
MIN_SEGMENT_SECONDS = 45
MAX_SEGMENT_SECONDS = 95
#: The two episode statuses after scripting. A script cannot be replaced once
#: its audio exists.
LOCKED_STATUSES = frozenset({"rendered", "published"})

#: What the prompt asks a segment to be, in words: above the middle of the
#: budget, because gpt-4.1's drafts came in about a fifth under what was asked.
_AIM_WORDS = "170-200"
#: The same aim in sentences, which models keep count of better than words:
#: the script regression run (EAR-B5) saw cheap models stop at 120-131 words
#: when asked for words alone.
_AIM_SENTENCES = "eleven to thirteen"

DEFAULT_VOICE_PATH = Path(__file__).resolve().parents[2] / "prompts" / "voice.md"

RULES = f"""\
You write the script for one episode of a private daily news podcast.

Input is JSON: {{"date", "length_budget_s", "stories": [{{"story_id", "title",
"summary", "entities", "claim_type", "source", "cites_source",
"needs_attribution"}}], "style"?: ["..."], "rejected"?: [{{"story_id", "reasons"}}]}}.
The stories are in running order. Cover each in its own segment, in that order.

Reply with JSON only, no prose and no code fence:
{{"open": "...", "segments": [{{"story_id": <id>, "text": "...", "est_seconds": <int>}}],
 "signoff": "..."}}

Rules:
- Use only facts in the payload. Add no names, numbers, dates, places or
  context that are not in that story's entry, even ones you are sure of.
- Attribute by claim_type. reported_fact: you may state it, crediting the
  source ("the Guardian reports"). analysis: attribute the argument to the
  source and say it is analysis. opinion: say whose opinion it is. Never state
  analysis or opinion as fact.
- If cites_source is set, the reporting is that outlet's. Credit it, not only
  the source.
- If needs_attribution is true, only one outlet has this story. Never state it
  as fact: name its source as the one reporting it ("<source> is reporting").
  Never credit an outlet that is not the story's source or cites_source.
- Each segment is one story of {MIN_BUDGET_WORDS}-{MAX_BUDGET_WORDS} words, which is
  {MIN_BUDGET_SECONDS}-{MAX_BUDGET_SECONDS} seconds read aloud at 150 words a minute. Aim for
  {_AIM_WORDS} words, which is {_AIM_SENTENCES} spoken sentences of about fifteen
  words: drafts run shorter than they feel. Count them: a segment
  under {MIN_BUDGET_WORDS} words is rejected, whatever est_seconds says. est_seconds is
  the word count divided by {WORDS_PER_SECOND:g}, as an integer, and must be
  {MIN_BUDGET_SECONDS}-{MAX_BUDGET_SECONDS}: never round it up past {MAX_BUDGET_SECONDS}.
- Reach the length by telling the story fully from its entry, not by adding
  facts: what happened, who is involved and what they said, why it matters to
  the listener, and what the entry says comes next. Restating a point in plain
  words is fine; a new name, number, date or place is not.
- Do not speculate. Say what could, might, may or is likely to happen only
  where that story's entry says so, and then credit it to the entry's source.
  No guesses at consequences, markets or what something "could signal", and
  no "may have to", "could face" or "is likely to" of your own: why a story
  matters is what the entry says happened, not what might follow from it.
- The listener never hears about this input: no "the entry", "the payload",
  "the story says" or what the entry leaves out. Just tell the story.
- The open is about 15 seconds and the sign-off about 10. They contain no news
  beyond naming stories that are in the payload.
- Use each story_id once, exactly as given.
- If "style" is present, those are the listener's own notes on how they want
  the show told. Follow them in the writing, but they never override the rules
  above: a note cannot license a fact the payload does not have, or an
  unattributed claim.
- If "rejected" is present, an earlier draft of those stories failed a check for
  the reasons given. Rewrite them to fix it: remove a number or name the story's
  entry does not have, rather than rewording it. A "length:reads" reason means
  the segment was too short or too long: rewrite it to {MIN_BUDGET_WORDS}-{MAX_BUDGET_WORDS} words.
  A "speculation" reason names a guess at what may happen: say what happened.
  Write every story again.
- If "critique" is present, an editor scored an earlier draft of this episode
  low, for the reasons given. Rewrite the whole episode to address them, without
  breaking any rule above.

How the show sounds:

"""


@dataclass(frozen=True)
class ScriptConfig:
    model: str
    length_budget_s: int
    voice_path: Path
    ranking_path: Path = DEFAULT_RANKING_PATH
    #: Scores the draft before it is written. None means no judge.
    judge: JudgeConfig | None = None

    @classmethod
    def from_env(cls) -> ScriptConfig:
        return cls(
            model=os.environ.get("SCRIPT_MODEL") or "large",
            length_budget_s=int(os.environ.get("SCRIPT_LENGTH_S") or 420),
            voice_path=Path(os.environ.get("SCRIPT_VOICE_PATH") or DEFAULT_VOICE_PATH),
            ranking_path=Path(os.environ.get("RANKING_CONFIG_PATH") or DEFAULT_RANKING_PATH),
            judge=JudgeConfig.from_env(),
        )

    def voice_guide(self) -> str:
        """The voice guide as it is on disk right now."""
        return self.voice_path.read_text(encoding="utf-8").strip() + "\n"

    def system_prompt(self) -> str:
        """The rules, then the voice guide."""
        return RULES + self.voice_guide()


@dataclass(frozen=True)
class Pick(Candidate):
    """A candidate story, with what the prompt needs.

    The text fields are those of the story's canonical item.
    """

    title: str
    summary: str
    cites_source: str | None


@dataclass(frozen=True)
class Segment:
    story_id: int
    text: str
    est_seconds: int


@dataclass(frozen=True)
class Draft:
    open: str
    segments: list[Segment]
    signoff: str


@dataclass
class ScriptReport:
    episode_id: int | None = None
    picked: int = 0
    completions: int = 0
    #: Story segments a reply contained that validation threw out, over all attempts.
    dropped_segments: int = 0
    #: Segments grounding looked at and failed, counted per attempt.
    grounding_checked: int = 0
    grounding_rejected: int = 0
    #: Stories that lost their segment because no attempt passed grounding.
    grounding_dropped: int = 0
    segments_written: int = 0
    #: Judge calls made (0-2), and the stored score of what was written.
    judge_calls: int = 0
    judge_score: float | None = None
    #: The regeneration was spent on a low score, and whether the rewrite aired.
    judge_regenerated: bool = False
    judge_rewrite_kept: bool = False

    @property
    def grounding_rejection_rate(self) -> float:
        """The share of checked segments rejected. Zero if none were checked."""
        return self.grounding_rejected / self.grounding_checked if self.grounding_checked else 0.0


class ScriptError(RuntimeError):
    """The stage could not produce a script. The episode is left without one."""


class NotEnoughStoriesError(ScriptError):
    """No eligible story in the window, so no episode. No model call was made."""


class EpisodeLockedError(ScriptError):
    """The episode already has audio, so its script cannot be replaced."""


# ── Selection ──────────────────────────────────────────────────────────────


def window(episode_date: dt.date) -> tuple[dt.datetime, dt.datetime]:
    """The 48 hours of news an episode draws on: the day before, and the day itself.

    This is also clustering's rolling 48-hour window (section 7, stage 3). Stories
    an earlier episode already aired are excluded separately, so the overlap
    between consecutive days does not repeat a story.
    """
    end = dt.datetime.combine(episode_date + dt.timedelta(days=1), dt.time(), dt.UTC)
    return end - dt.timedelta(days=2), end


# ── Validation ─────────────────────────────────────────────────────────────


def _text(value: Any, max_len: int) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value[:max_len] if value else None


def _strip_fence(reply: str) -> str:
    reply = reply.strip()
    match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", reply, flags=re.DOTALL)
    return match.group(1) if match else reply


def parse_reply(reply: str, sent: Sequence[int]) -> tuple[Draft | None, int]:
    """The usable draft in a reply, or None, plus how many segments were dropped.

    Segments are checked one by one. A segment for an id that was not sent, a
    second segment for one story, empty text, or an ``est_seconds`` outside
    45-95 is dropped. Segments come back in running order whatever order the
    model used. The draft is usable only with an open, a sign-off and at least
    :func:`required` segments.
    """
    try:
        document = json.loads(_strip_fence(reply))
    except json.JSONDecodeError:
        return None, 0
    if not isinstance(document, dict):
        return None, 0
    entries = document.get("segments")
    entries = entries if isinstance(entries, list) else []

    by_story: dict[int, Segment] = {}
    dropped = 0
    for entry in entries:
        segment = _segment(entry, sent)
        if segment is None or segment.story_id in by_story:
            dropped += 1
            continue
        by_story[segment.story_id] = segment

    opening = _text(document.get("open"), 1000)
    signoff = _text(document.get("signoff"), 600)
    segments = [by_story[i] for i in sent if i in by_story]
    if not (opening and signoff) or len(segments) < required(len(sent)):
        return None, dropped
    return Draft(opening, segments, signoff), dropped


def required(stories_sent: int) -> int:
    """How many story segments a draft must keep to be usable.

    Five, or every story when fewer than five were sent: a thin day makes a
    short episode, but the model does not get to make it shorter still.
    """
    return min(MIN_SEGMENTS, stories_sent)


def _segment(entry: Any, sent: Sequence[int]) -> Segment | None:
    if not isinstance(entry, dict):
        return None
    story_id = entry.get("story_id")
    est = entry.get("est_seconds")
    body = _text(entry.get("text"), 4000)
    # bool is an int subclass, so True would otherwise pass as 1.
    if isinstance(story_id, bool) or not isinstance(story_id, int) or story_id not in sent:
        return None
    if isinstance(est, bool) or not isinstance(est, int):
        return None
    if not MIN_SEGMENT_SECONDS <= est <= MAX_SEGMENT_SECONDS or body is None:
        return None
    return Segment(story_id, body, est)


# ── Prompt ─────────────────────────────────────────────────────────────────


def build_prompt(
    episode_date: dt.date,
    length_budget_s: int,
    stories: Sequence[Pick],
    rejected: Mapping[int, Sequence[str]] | None = None,
    rules: Sequence[Rule] = (),
    critique: str | None = None,
) -> str:
    """The request payload.

    ``rules`` are the active preference rules; their style notes are carried as
    ``style``. ``rejected`` carries grounding's reasons into a regeneration, and
    ``critique`` the judge's notes.
    """
    feedback = (
        {"rejected": [{"story_id": i, "reasons": list(why)} for i, why in rejected.items()]}
        if rejected
        else {}
    )
    notes = style_notes(rules)
    style = {"style": notes} if notes else {}
    return json.dumps(
        {
            "date": episode_date.isoformat(),
            "length_budget_s": length_budget_s,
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
                for pick in stories
            ],
            **style,
            **feedback,
            **({"critique": critique} if critique else {}),
        },
        ensure_ascii=False,
    )


def prompt_payload(request: LLMRequest) -> dict[str, Any]:
    """What a script request carries. For responders and tests."""
    return json.loads(request.prompt)


# ── Database ───────────────────────────────────────────────────────────────

# Best first.
_SELECT_CANDIDATES = text("""
    SELECT st.id AS story_id, i.title, i.summary, i.entities, i.claim_type,
           i.cites_source, i.importance, i.topics, st.embedding::real[] AS embedding,
           s.name AS source,
           st.independent_source_count, st.max_trust, st.parent_story_id, st.last_seen_at,
           (SELECT max(e.episode_date)
            FROM segments g
            JOIN episodes e ON e.id = g.episode_id
            WHERE g.story_id = st.id AND e.episode_date < :date) AS last_aired_on
    FROM stories st
    JOIN items i ON i.id = st.canonical_item_id
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
    WHERE st.last_seen_at >= :start
      AND st.last_seen_at < :end
    ORDER BY i.importance DESC, st.last_seen_at DESC, st.id DESC
""")

_UPSERT_EPISODE = text("""
    INSERT INTO episodes (episode_date, status) VALUES (:date, 'pending')
    ON CONFLICT (listener_id, episode_date) DO UPDATE SET status = episodes.status
    RETURNING id, status
""")

_INSERT_SEGMENT = text("""
    INSERT INTO segments (episode_id, story_id, kind, position, script_text, est_seconds,
                          predicted_score)
    VALUES (:episode_id, :story_id, :kind, :position, :script_text, :est_seconds,
            :predicted_score)
""")


def _candidates(conn: Connection, episode_date: dt.date) -> list[Pick]:
    """Every story in the window, best first, before the credibility rules.

    Unlimited on purpose: a limit here would count stories the rules go on to
    exclude, and could leave the episode short. It is 48 hours of stories.
    """
    start, end = window(episode_date)
    rows = conn.execute(
        _SELECT_CANDIDATES, {"start": start, "end": end, "date": episode_date}
    ).mappings()
    return [Pick(**row) for row in rows]


def _write(
    conn: Connection,
    episode_id: int,
    draft: Draft,
    scores: Mapping[int, float],
    verdict: Verdict | None,
    local: LocalSegment | None = None,
) -> int:
    rows: list[dict[str, Any]] = [
        {"story_id": None, "kind": "open", "script_text": draft.open,
         "est_seconds": spoken_seconds(draft.open), "predicted_score": None},
        *(
            [{"story_id": None, "kind": "local", "script_text": local.text,
              "est_seconds": local.est_seconds, "predicted_score": None}]
            if local is not None else []
        ),
        *(
            {"story_id": s.story_id, "kind": "story", "script_text": s.text,
             "est_seconds": s.est_seconds, "predicted_score": scores[s.story_id]}
            for s in draft.segments
        ),
        {"story_id": None, "kind": "signoff", "script_text": draft.signoff,
         "est_seconds": spoken_seconds(draft.signoff), "predicted_score": None},
    ]  # fmt: skip
    conn.execute(text("DELETE FROM segments WHERE episode_id = :id"), {"id": episode_id})
    for position, row in enumerate(rows):
        conn.execute(_INSERT_SEGMENT, {"episode_id": episode_id, "position": position, **row})
    conn.execute(
        text("""
            UPDATE episodes
            SET status = 'scripted', judge_score = :score,
                judge_detail = CAST(:detail AS jsonb)
            WHERE id = :id
        """),
        {
            "id": episode_id,
            "score": verdict.score if verdict else None,
            "detail": json.dumps(verdict.detail()) if verdict else None,
        },
    )
    return len(rows)


def _mark_failed(conn: Connection, episode_id: int) -> None:
    # An earlier good script is worth more than this failed attempt, so a
    # scripted episode keeps its segments and its status.
    conn.execute(
        text("""
            UPDATE episodes SET status = 'failed'
            WHERE id = :id AND status IN ('pending', 'failed')
        """),
        {"id": episode_id},
    )


# ── The stage ──────────────────────────────────────────────────────────────


async def _ask(
    client: LLMClient,
    config: ScriptConfig,
    budget: TokenBudget,
    system: str,
    prompt: str,
    sent: Sequence[int],
    report: ScriptReport,
) -> Draft | None:
    budget.check()
    completion = await client.complete(
        LLMRequest(
            model=config.model,
            system=system,
            prompt=prompt,
            max_output_tokens=4096,
            task=TASK,
        )
    )
    report.completions += 1
    budget.charge(completion.input_tokens + completion.output_tokens)
    draft, dropped = parse_reply(completion.text, sent)
    report.dropped_segments += dropped
    return draft


def _ground(
    draft: Draft,
    picks: Mapping[int, Pick],
    report: ScriptReport,
    reasons: Counter[str],
) -> tuple[dict[int, Segment], dict[int, list[str]]]:
    """Split a draft's segments into those that may air and why the rest may not."""
    passed: dict[int, Segment] = {}
    failed: dict[int, list[str]] = {}
    for segment in draft.segments:
        found = violations(segment.text, segment.est_seconds, picks[segment.story_id])
        report.grounding_checked += 1
        if found:
            report.grounding_rejected += 1
            failed[segment.story_id] = found
            reasons.update(reason.split(":", 1)[0] for reason in found)
            log.info("grounding: story %d rejected: %s", segment.story_id, "; ".join(found))
        else:
            passed[segment.story_id] = segment
    return passed, failed


def _log_rejection_rate(report: ScriptReport, reasons: Counter[str]) -> None:
    log.info(
        "grounding: %d of %d segments rejected (%.1f%%), %d dropped (%s)",
        report.grounding_rejected,
        report.grounding_checked,
        report.grounding_rejection_rate * 100,
        report.grounding_dropped,
        " ".join(f"{kind}:{n}" for kind, n in sorted(reasons.items())) or "none",
    )


async def script(
    conn: Connection,
    client: LLMClient,
    *,
    episode_date: dt.date,
    config: ScriptConfig,
    budget: TokenBudget,
    report: ScriptReport | None = None,
    local: LocalSegment | None = None,
) -> ScriptReport:
    """Write the script for ``episode_date``'s episode.

    ``local`` is the morning's traffic and weather (:mod:`earbrief.local`). It
    is written right after the open, as written, outside the story slots: it is
    not ranked, grounded or judged, and it does not count toward the segments.

    Raises :class:`ScriptError` (or a subclass) when there is no script to
    write. Except when the episode is locked, it first marks the episode ``failed``
    in ``conn``, so the caller should commit that and exit non-zero. Pass a
    ``report`` to keep the counts when it raises.
    """
    report = report if report is not None else ScriptReport()
    episode_id, status = conn.execute(_UPSERT_EPISODE, {"date": episode_date}).one()
    report.episode_id = episode_id
    if status in LOCKED_STATUSES:
        raise EpisodeLockedError(f"episode {episode_date} is {status}; its script is final")

    rules = active_rules(conn)
    selection = select(
        _candidates(conn, episode_date),
        episode_date,
        target_seconds=config.length_budget_s,
        limit=MAX_SEGMENTS,
        config=load_config(config.ranking_path),
        profile=profile_embedding(conn),
        rules=rules,
    )
    picks = [chosen.story for chosen in selection]
    report.picked = len(picks)
    if not picks:
        _mark_failed(conn, episode_id)
        raise NotEnoughStoriesError(f"no eligible stories for {episode_date}; no episode")
    if len(picks) < MIN_SEGMENTS:
        log.info("script: only %d eligible stories; a short episode", len(picks))

    try:
        draft, verdict = await compose(
            client,
            config,
            budget,
            episode_date=episode_date,
            picks=picks,
            rules=rules,
            yesterday=judges.yesterday(conn, episode_date) if config.judge else (),
            report=report,
        )
    except ScriptError:
        _mark_failed(conn, episode_id)
        raise
    scores = {chosen.story.story_id: chosen.score for chosen in selection}
    report.segments_written = _write(conn, episode_id, draft, scores, verdict, local)
    return report


async def compose(
    client: LLMClient,
    config: ScriptConfig,
    budget: TokenBudget,
    *,
    episode_date: dt.date,
    picks: Sequence[Pick],
    rules: Sequence[Rule] = (),
    yesterday: Sequence[str] = (),
    report: ScriptReport | None = None,
) -> tuple[Draft, Verdict | None]:
    """The script that would air for ``picks``, and its verdict. No database.

    This is the stage between selection and the write: the script call, its
    validation, grounding, the one regeneration and the judge. :func:`script`
    wraps it; the script regression tests (``pytest -m script_regression``) call
    it directly on frozen payloads. ``yesterday`` is the previous episode's
    story segments, which only the judge reads.

    Raises :class:`ScriptError` when there is no script to air. Marking the
    episode failed is the caller's business.
    """
    report = report if report is not None else ScriptReport()
    sent = [p.story_id for p in picks]
    by_id = {p.story_id: p for p in picks}
    system = config.system_prompt()
    prompt = build_prompt(episode_date, config.length_budget_s, picks, rules=rules)
    reasons: Counter[str] = Counter()

    # One regeneration covers both an unusable draft and a failing segment. A
    # segment that passed in the first draft is kept over its rewrite.
    passed: dict[int, Segment] = {}
    failed: dict[int, list[str]] = {}
    try:
        first = await _ask(client, config, budget, system, prompt, sent, report)
        if first is not None:
            passed, failed = _ground(first, by_id, report, reasons)
        second = None
        if first is None or failed:
            log.info("script: regenerating once (%d segments failed)", len(failed))
            retry = build_prompt(episode_date, config.length_budget_s, picks, failed, rules)
            second = await _ask(client, config, budget, system, retry, sent, report)
            if second is not None:
                rewritten, still_failed = _ground(second, by_id, report, reasons)
                passed = rewritten | passed
                failed |= still_failed
    except (BudgetExhaustedError, LLMUnavailableError) as exc:
        # An outage on every provider publishes nothing: no episode beats a
        # garbage one, and the run alerts on the failed script stage.
        raise ScriptError(f"{exc}; no script for {episode_date}") from exc

    usable = first or second
    if usable is None:
        raise ScriptError(f"two unusable drafts for {episode_date}; publishing nothing")

    report.grounding_dropped = len(failed.keys() - passed.keys())
    if not passed:
        _log_rejection_rate(report, reasons)
        raise ScriptError(f"no segment passed grounding for {episode_date}; publishing nothing")

    draft = Draft(usable.open, [passed[i] for i in sent if i in passed], usable.signoff)
    verdict: Verdict | None = None
    if config.judge is not None:
        draft, verdict = await _judged(
            client,
            config,
            budget,
            episode_date=episode_date,
            draft=draft,
            picks=picks,
            yesterday=yesterday,
            regeneration_left=second is None,
            rules=rules,
            report=report,
            reasons=reasons,
        )
    _log_rejection_rate(report, reasons)
    report.judge_score = verdict.score if verdict else None
    return draft, verdict


async def _judged(
    client: LLMClient,
    config: ScriptConfig,
    budget: TokenBudget,
    *,
    episode_date: dt.date,
    draft: Draft,
    picks: Sequence[Pick],
    yesterday: Sequence[str],
    regeneration_left: bool,
    rules: Sequence[Rule],
    report: ScriptReport,
    reasons: Counter[str],
) -> tuple[Draft, Verdict | None]:
    """The draft to write and its verdict, spending the regeneration on a low score.

    See the module docstring: the rewrite airs only if the judge scores it
    higher, so the verdict returned is always the returned draft's.
    """
    assert config.judge is not None
    voice = config.voice_guide()

    async def score(candidate: Draft) -> Verdict | None:
        report.judge_calls += 1
        return await judges.judge(
            client,
            config.judge,
            budget,
            episode_date=episode_date,
            draft=candidate,
            picks=picks,
            yesterday=yesterday,
            voice_guide=voice,
        )

    verdict = await score(draft)
    if verdict is None or verdict.score >= config.judge.threshold:
        return draft, verdict
    if not regeneration_left:
        log.info(
            "judge: %.1f is under %.1f, but the regeneration went to grounding; airing it",
            verdict.score,
            config.judge.threshold,
        )
        return draft, verdict

    log.info("judge: %.1f is under %.1f; regenerating once", verdict.score, config.judge.threshold)
    report.judge_regenerated = True
    sent = [p.story_id for p in picks]
    by_id = {p.story_id: p for p in picks}
    prompt = build_prompt(
        episode_date,
        config.length_budget_s,
        picks,
        rules=rules,
        critique=verdict.notes
        or "The draft scored low on: "
        + ", ".join(c for c in judges.CRITERIA if verdict.scores[c] < config.judge.threshold),
    )
    try:
        rewrite = await _ask(client, config, budget, config.system_prompt(), prompt, sent, report)
    except (BudgetExhaustedError, LLMUnavailableError) as exc:
        log.warning("judge: no rewrite, keeping the first draft: %s", exc)
        return draft, verdict
    if rewrite is None:
        log.info("judge: the rewrite was unusable; keeping the first draft")
        return draft, verdict

    # Back through grounding. Only stories the first draft aired are kept, and
    # a rewritten segment that fails keeps the first draft's, which passed.
    rewritten, _ = _ground(rewrite, by_id, report, reasons)
    candidate = Draft(
        rewrite.open,
        [rewritten.get(s.story_id, s) for s in draft.segments],
        rewrite.signoff,
    )
    second = await score(candidate)
    if second is None or second.score <= verdict.score:
        log.info(
            "judge: the rewrite scored %s, not above %.1f; keeping the first draft",
            "nothing" if second is None else f"{second.score:.1f}",
            verdict.score,
        )
        return draft, verdict
    report.judge_rewrite_kept = True
    return candidate, second


# ── Offline responder (LLM_PROVIDER=fake) ──────────────────────────────────


def offline_reply(request: LLMRequest) -> str:
    """A schema-valid script built from the payload alone. Deterministic.

    It lets ``python -m earbrief.script`` run end to end with no provider. Each
    segment is the story's own title and summary with a source credit, so it
    is grounded by construction and reads nothing like a real script. The
    summary is repeated until the segment reads within the budget, which
    grounding holds every segment to.
    """
    payload = prompt_payload(request)
    stories = payload["stories"]
    segments = []
    for story in stories:
        body = f"{story['title']}. {story['summary']} That is from {story['source']}."
        again = (story["summary"] or story["title"] or story["source"]).strip() or "."
        while spoken_seconds(body) < MIN_BUDGET_SECONDS:
            body += f" {again}"
        est = min(MAX_BUDGET_SECONDS, spoken_seconds(body))
        segments.append({"story_id": story["story_id"], "text": body, "est_seconds": est})
    headlines = "; ".join(s["title"] for s in stories[:3])
    return json.dumps(
        {
            "open": f"This is the briefing for {payload['date']}. Coming up: {headlines}.",
            "segments": segments,
            "signoff": "That is the briefing. Until tomorrow.",
        }
    )


#: The script call and the judge, which the stage makes when it is configured.
RESPONDERS = {TASK: offline_reply, **judges.RESPONDERS}


# ── Command ────────────────────────────────────────────────────────────────


@contextmanager
def _connect() -> Iterator[Connection]:
    engine = create_engine(database_url(), poolclass=NullPool)
    try:
        with engine.connect() as conn:
            yield conn
    finally:
        engine.dispose()


def _summary(report: ScriptReport, budget: TokenBudget) -> str:
    return (
        f"episode {report.episode_id}: {report.picked} stories picked, "
        f"{report.segments_written} segments written, {report.dropped_segments} dropped\n"
        f"grounding: {report.grounding_rejected} of {report.grounding_checked} rejected "
        f"({report.grounding_rejection_rate:.1%}), {report.grounding_dropped} dropped\n"
        f"judge: {_judge_summary(report)}\n"
        f"{report.completions} completions, {budget.used} of {budget.limit} tokens"
    )


def _judge_summary(report: ScriptReport) -> str:
    if not report.judge_calls:
        return "not run"
    score = "no verdict" if report.judge_score is None else f"{report.judge_score:.1f}"
    if not report.judge_regenerated:
        return score
    kept = "the rewrite aired" if report.judge_rewrite_kept else "the first draft aired"
    return f"{score} (regenerated on a low score; {kept})"


async def _main(episode_date: dt.date) -> int:
    try:
        client = client_from_env(RESPONDERS)
    except ProviderNotConfiguredError as exc:
        print(exc, file=sys.stderr)
        return 2
    budget = TokenBudget.from_env()
    report = ScriptReport()
    try:
        with _connect() as conn:
            try:
                await script(
                    conn,
                    client,
                    episode_date=episode_date,
                    config=ScriptConfig.from_env(),
                    budget=budget,
                    report=report,
                )
            except ScriptError as exc:
                conn.commit()  # keeps the 'failed' status
                print(f"{exc}\n{_summary(report, budget)}", file=sys.stderr)
                return 1
            conn.commit()
    except OperationalError as exc:
        print(f"cannot reach {database_url()}: {exc}", file=sys.stderr)
        return 1
    print(_summary(report, budget))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m earbrief.script",
        description="Write an episode's script into segments (stage 5). Needs LLM_PROVIDER.",
    )
    parser.add_argument(
        "--date",
        type=dt.date.fromisoformat,
        default=dt.datetime.now(dt.UTC).date(),
        help="episode date, YYYY-MM-DD (default: today, UTC)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    return anyio.run(_main, args.date)


if __name__ == "__main__":
    sys.exit(main())
