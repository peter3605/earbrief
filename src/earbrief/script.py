"""Stage 5: script.

Write one episode's script from the day's top stories as structured segments:
an open, 5-7 story segments and a sign-off (design sections 4 and 7). Each is
its own ``segments`` row, so TTS and listening data can work per segment later.

v0 cuts this down, per section 15:

- **Selection is** :mod:`earbrief.rank`, over every story in the episode's
  window, against the profile vector (:mod:`earbrief.profile`) once setup has
  seeded one, and without the similarity term until then.
  Once setup has run, some slots explore topic arms by Thompson sampling
  (:mod:`earbrief.bandit`): 3 on the first days, 1 from day 14. Those segments
  are written with ``was_exploration``, which makes their thumbs the arms'
  trials. A topic in the window with no arm yet gets one first.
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

**Sections, the open and the lead** (EAR-43). Every story has a section chosen by code
from its source's first topic (:mod:`earbrief.sections`), and :func:`_write` prepends
``In <section>: `` to its segment after grounding and the judge, so neither sees it.
The model writes the open, but :mod:`earbrief.opening` checks it (date, every section,
a handoff to the first story) and a failing one is replaced by a code template, never
retried. :mod:`earbrief.rank` puts the most important corroborated story first, and the
rules tell the model it is the lead and must say why it matters.

The prompt's factual rules are in this module and the voice is in
``prompts/voice.md``, read on every run. That way the voice can change without
a deploy, and editing the voice file cannot loosen the "only facts in the
payload" rule.

**Grounding** (:mod:`earbrief.grounding`) checks each surviving segment against
its own story. A draft with a failing segment gets one regeneration, told why,
and any segment that still fails is dropped. Only a draft with no story
segment left fails the episode.

**Backfill** (EAR-B17). One story segment is about a sixth of the episode, so
a dropped story would take it well under ``SCRIPT_LENGTH_S``. Its slot goes to
the next-ranked eligible story instead (:func:`earbrief.rank.select` with
``keep``/``skip``, so the source cap, the analysis limit and the topic floor
still hold), written by a call of its own and grounded like the rest, for at
most :data:`MAX_BACKFILL_ROUNDS` rounds. When the pool, the token cap or the
spend cap runs out first, the episode airs what it has. The open previews the
stories and segments may carry transitions, so whenever what airs differs from
what the draft was written for, one more call rewrites the open, sign-off and
transitions around the final segments (``written`` in the prompt).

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
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import anyio
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from earbrief import bandit, opening, topic_mix
from earbrief import candidates as candidate_log
from earbrief import judge as judges
from earbrief import profile as profiles
from earbrief import sections as section_map
from earbrief.db import database_url, display_database_url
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
from earbrief.listeners import PRIMARY
from earbrief.llm import (
    BudgetExhaustedError,
    LLMClient,
    LLMRequest,
    LLMUnavailableError,
    ProviderNotConfiguredError,
    TokenBudget,
    client_from_env,
)
from earbrief.local import TIMEZONE, LocalSegment
from earbrief.normalize import NormalizeConfig
from earbrief.preferences import Rule, active_rules, style_notes
from earbrief.rank import DEFAULT_PATH as DEFAULT_RANKING_PATH
from earbrief.rank import Candidate, Selection, load_config, select_with_reasons
from earbrief.signals import SIGNALS_CTE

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
#: Backfill calls an episode may make for stories grounding dropped (EAR-B17).
#: Each is one script call for that round's replacements, and a replacement
#: that fails is replaced again in the next round rather than regenerated.
MAX_BACKFILL_ROUNDS = 2
#: The open that airs when the model's fails the check (:mod:`earbrief.opening`), and
#: when the episode's set of stories changed and the reframing call could not run or
#: gave nothing usable. Fields: ``date_spoken``, ``sections`` and ``first``.
FALLBACK_OPEN = opening.TEMPLATE
FALLBACK_SIGNOFF = "That is the briefing. Until tomorrow."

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

Input is JSON: {{"date", "date_spoken", "sections", "length_budget_s", "stories":
[{{"story_id", "title", "summary", "entities", "claim_type", "source", "cites_source",
"needs_attribution", "section"}}], "style"?: ["..."], "rejected"?: [{{"story_id", "reasons"}}],
"critique"?: "...", "written"?: [{{"story_id", "text"}}]}}.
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
- The open must do three things, and is replaced by a fixed one if it does not:
  say the date as given in "date_spoken"; name every section in "sections", in
  that order; and end with a sentence that hands off to the first story by naming
  its section, such as "We start in politics."
- Code speaks each story's "section" label ("In sports: ...") before its segment.
  Start a segment with the story's subject. Never write the label yourself, never
  begin "In sports," or "In politics:", and do not restate the section.
- The first story is the lead. After what happened, its segment says in at least
  one sentence why it matters to the listener, using only what that story's entry
  says. This is not a guess at consequences: the no-speculation rule still holds.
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
- If "written" is present, every story segment is already written and final,
  and "stories" is exactly what airs, in that order. Return each written text
  as given, changing only a transition at its start: drop one that points at a
  story not in this list. Then write the open and the sign-off for these stories
  only, with the open meeting the three requirements above.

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

    The text fields are those of the story's representative item: the canonical item,
    or for a listener who cannot see it, the best item they can (EAR-50).
    """

    title: str
    summary: str
    cites_source: str | None
    #: The spoken label for the story's section, from its source's first topic
    #: (:mod:`earbrief.sections`). Keyword-only so tests can build a Pick without one.
    section: str = field(default=section_map.FALLBACK_SECTION, kw_only=True)
    #: The representative item's id, which ``segments.item_id`` records. Keyword-only
    #: and optional so tests can build a Pick without one.
    item_id: int | None = field(default=None, kw_only=True)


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
    #: Every story whose segment failed grounding on some attempt (EAR-39's log reads it).
    grounding_failed: set[int] = field(default_factory=set)
    #: Backfill calls made, and the replacement stories that aired from them.
    backfill_calls: int = 0
    backfilled: int = 0
    #: The open and sign-off were rewritten for a changed set of stories.
    reframed: bool = False
    segments_written: int = 0
    #: Judge calls made (0-2), and the stored score of what was written.
    judge_calls: int = 0
    judge_score: float | None = None
    #: The regeneration was spent on a low score, and whether the rewrite aired.
    judge_regenerated: bool = False
    judge_rewrite_kept: bool = False
    #: The open failed the check (:mod:`earbrief.opening`) and the template aired.
    open_template: bool = False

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


def window(
    episode_date: dt.date, end: dt.datetime | None = None
) -> tuple[dt.datetime, dt.datetime]:
    """The 48 hours of news an episode draws on: the day before, and the day itself.

    This is also clustering's rolling 48-hour window (section 7, stage 3). Stories
    an earlier episode already aired are excluded separately, so the overlap
    between consecutive days does not repeat a story.

    ``end`` is given by a delivery tick (EAR-B32b): the window then ends there, so no story
    from after the tick is used, and keeps its 48 hours. Without it the window ends at midnight
    UTC after ``episode_date``, as before.
    """
    if end is None:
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


def _read_reply(
    reply: str, sent: Sequence[int]
) -> tuple[str | None, list[Segment], str | None, int] | None:
    """A reply's open, its valid segments in running order, its sign-off and drops.

    None when the reply is not a JSON object. See :func:`parse_reply` for which
    segments are dropped.
    """
    try:
        document = json.loads(_strip_fence(reply))
    except json.JSONDecodeError:
        return None
    if not isinstance(document, dict):
        return None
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
    return opening, [by_story[i] for i in sent if i in by_story], signoff, dropped


def parse_reply(reply: str, sent: Sequence[int]) -> tuple[Draft | None, int]:
    """The usable draft in a reply, or None, plus how many segments were dropped.

    Segments are checked one by one. A segment for an id that was not sent, a
    second segment for one story, empty text, or an ``est_seconds`` outside
    45-95 is dropped. Segments come back in running order whatever order the
    model used. The draft is usable only with an open, a sign-off and at least
    :func:`required` segments.
    """
    read = _read_reply(reply, sent)
    if read is None:
        return None, 0
    opening, segments, signoff, dropped = read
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
    written: Mapping[int, str] | None = None,
) -> str:
    """The request payload.

    ``rules`` are the active preference rules; their style notes are carried as
    ``style``. ``rejected`` carries grounding's reasons into a regeneration,
    ``critique`` the judge's notes, and ``written`` the final story segments
    that a reframing call writes the open and sign-off around.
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
            "date_spoken": opening.date_spoken(episode_date),
            "sections": opening.distinct(pick.section for pick in stories),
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
                    "section": pick.section,
                }
                for pick in stories
            ],
            **style,
            **feedback,
            **({"critique": critique} if critique else {}),
            **(
                {"written": [{"story_id": i, "text": t} for i, t in written.items()]}
                if written
                else {}
            ),
        },
        ensure_ascii=False,
    )


def prompt_payload(request: LLMRequest) -> dict[str, Any]:
    """What a script request carries. For responders and tests."""
    return json.loads(request.prompt)


# ── Database ───────────────────────────────────────────────────────────────

# What a candidate story is loaded as. Offline replay (eval/replay.py) loads the
# stories an episode aired through it too, so both read a story the same way.
# ``last_aired_on`` is the listener's own: a story another listener heard
# yesterday is still news to this one. ``follow_up`` is the listener's own too (EI-4).
_CANDIDATE_COLUMNS = (
    SIGNALS_CTE
    + """
    SELECT st.id AS story_id, i.id AS item_id, i.title, i.summary, i.entities, i.claim_type,
           i.cites_source, i.importance, i.topics, st.embedding::real[] AS embedding,
           s.name AS source, s.topics[1] AS source_topic,
           st.independent_source_count, st.max_trust, st.parent_story_id, st.last_seen_at,
           (SELECT max(e.episode_date)
            FROM segments g
            JOIN episodes e ON e.id = g.episode_id
            WHERE g.story_id = st.id AND e.listener_id = :listener
              AND e.episode_date < :date) AS last_aired_on,
           -- Decisions 0002 and 0019: the latest signal (a thumb, else an app complete or skip)
           -- on a segment of the parent, from the listener's own episodes before this date,
           -- is positive.
           COALESCE((SELECT sg.value = 1
                     FROM signals sg
                     JOIN segments g ON g.id = sg.segment_id
                     JOIN episodes e ON e.id = g.episode_id
                     WHERE g.story_id = st.parent_story_id AND e.listener_id = :listener
                       AND e.episode_date < :date
                     ORDER BY sg.at DESC, sg.segment_id DESC
                     LIMIT 1), false) AS follow_up
    FROM stories st
    JOIN items i ON i.id = st.canonical_item_id
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
"""
)

# Best first.
_SELECT_CANDIDATES = text(
    _CANDIDATE_COLUMNS
    + """
    WHERE st.last_seen_at >= :start
      AND st.last_seen_at < :end
    ORDER BY i.importance DESC, st.last_seen_at DESC, st.id DESC
"""
)

_SELECT_STORIES = text(
    _CANDIDATE_COLUMNS
    + """
    WHERE st.id = ANY(:ids)
    ORDER BY i.importance DESC, st.last_seen_at DESC, st.id DESC
"""
)

_UPSERT_EPISODE = text("""
    INSERT INTO episodes (listener_id, episode_date, status) VALUES (:listener, :date, 'pending')
    ON CONFLICT (listener_id, episode_date) DO UPDATE SET status = episodes.status
    RETURNING id, status
""")

_INSERT_SEGMENT = text("""
    INSERT INTO segments (episode_id, story_id, kind, position, script_text, est_seconds,
                          predicted_score, was_exploration, item_id)
    VALUES (:episode_id, :story_id, :kind, :position, :script_text, :est_seconds,
            :predicted_score, :was_exploration, :item_id)
""")


def load_candidates(
    conn: Connection,
    episode_date: dt.date,
    *,
    listener_id: int = PRIMARY,
    rated_before: dt.datetime | None = None,
    window_end: dt.datetime | None = None,
) -> list[Pick]:
    """Every story in the window, best first, before the credibility rules.

    Unlimited on purpose: a limit here would count stories the rules go on to
    exclude, and could leave the episode short. It is 48 hours of stories.

    ``rated_before`` limits the ratings behind ``follow_up`` to those updated before it
    (offline replay); None counts every rating so far. ``window_end``: see :func:`window`.
    """
    start, end = window(episode_date, window_end)
    rows = conn.execute(
        _SELECT_CANDIDATES,
        {
            "start": start,
            "end": end,
            "date": episode_date,
            "listener": listener_id,
            "rated_before": rated_before,
        },
    ).mappings()
    return _as_listener_sees(conn, [dict(row) for row in rows], listener_id, window_start=start)


def visible_raw_item(listener: str = ":listener") -> str:
    """The one visibility rule (EI-4) as SQL, for the listener that ``listener`` names.

    A raw item (alias ``r``) is shared, or the listener's own; and its source (alias ``s``) is not
    ``primary_only``, unless the listener is the primary (EAR-70). Never NULL, so ``NOT`` gives
    exactly the hidden items. ``listener`` is SQL, never input: the default parameter, or the
    episode's own column in a query that has only episode ids (EAR-B54).
    """
    return (
        f"((r.listener_id IS NULL OR r.listener_id = {listener})"
        f" AND (NOT s.primary_only OR {listener} = {PRIMARY}))"
    )


#: :func:`visible_raw_item` for the ``:listener`` parameter. ``why.py`` uses it too, so the sources
#: a listener is shown are the ones ranking counted.
VISIBLE_RAW_ITEM = visible_raw_item()

# A story's members that listener ``:listener`` may hear.
_VISIBLE_MEMBERS = text(f"""
    SELECT si.story_id, i.id AS item_id, i.title, i.summary, i.entities, i.claim_type,
           i.cites_source, i.importance, i.topics, s.name AS source, s.topics[1] AS source_topic,
           s.trust_score AS trust, length(i.summary) AS summary_length,
           COALESCE(r.published_at, r.fetched_at) AS seen_at, i.embedding::real[] AS embedding
    FROM story_items si
    JOIN items i ON i.id = si.item_id
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
    WHERE si.story_id = ANY(:ids) AND {VISIBLE_RAW_ITEM}
""")

# Of these stories, the ones with a member this listener may not hear.
_HAS_HIDDEN_MEMBER = text(f"""
    SELECT DISTINCT si.story_id
    FROM story_items si
    JOIN items i ON i.id = si.item_id
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
    WHERE si.story_id = ANY(:ids) AND NOT {VISIBLE_RAW_ITEM}
""")

_ITEM_FIELDS = (
    "item_id", "title", "summary", "entities", "claim_type", "cites_source", "importance",
    "topics", "source", "source_topic", "embedding",
)  # fmt: skip


def _as_listener_sees(
    conn: Connection,
    rows: list[dict[str, Any]],
    listener_id: int,
    *,
    window_start: dt.datetime | None = None,
) -> list[Pick]:
    """Candidate rows as the listener sees each story (EAR-50, docs/specs/private-items.md).

    A story with every member visible keeps its stored values, so the primary listener, who owns
    the private items and may hear ``primary_only`` sources (EAR-70), sees exactly what it always
    did. A story with a member hidden from this listener is recomputed over the visible
    members: their representative item supplies the text, and the outlet count and top trust count
    only what they can see. A story with no visible member is not a candidate. Cluster's own rules
    do the counting, so there is one rule (decisions 0001, 0004, 0025).

    Recency and the vector are theirs too (EAR-50b): ``last_seen_at`` is the latest visible
    member's, and a story whose visible ``last_seen_at`` is before ``window_start`` is left out,
    so a private newsletter cannot keep a story in another listener's window, raise its recency
    or bring back a follow-up they heard. The stored values are never lower, so stories can
    only drop out. ``window_start`` None (``load_stories``) applies no window.
    """
    from earbrief import cluster  # cluster imports this module for ``window``

    ids = [row["story_id"] for row in rows]
    hidden = (
        set(conn.execute(_HAS_HIDDEN_MEMBER, {"ids": ids, "listener": listener_id}).scalars())
        if ids
        else set()
    )
    visible: dict[int, list[Mapping[str, Any]]] = {}
    if hidden:
        for member in conn.execute(
            _VISIBLE_MEMBERS, {"ids": sorted(hidden), "listener": listener_id}
        ).mappings():
            visible.setdefault(member["story_id"], []).append(member)
    aliases = cluster.publisher_aliases(conn) if hidden else {}

    seen: list[dict[str, Any]] = []
    for row in rows:
        if row["story_id"] in hidden:
            members = visible.get(row["story_id"], [])
            if not members:
                continue
            found = [
                cluster.Member(
                    m["item_id"], m["source"], m["trust"], m["summary_length"],
                    m["cites_source"], m["seen_at"],
                )
                for m in members
            ]  # fmt: skip
            # The stored canonical item stays the representative when they can see it.
            rep_id = (
                row["item_id"]
                if any(m["item_id"] == row["item_id"] for m in members)
                else cluster.canonical(found).item_id
            )
            rep = next(m for m in members if m["item_id"] == rep_id)
            row = {
                **row,
                **{k: rep[k] for k in _ITEM_FIELDS},
                "independent_source_count": cluster.independent_source_count(found, aliases),
                "max_trust": max(m.trust for m in found),
                "last_seen_at": max(m.seen_at for m in found),
            }
            if window_start is not None and row["last_seen_at"] < window_start:
                continue
        seen.append(row)
    # The query's order, on the representative's importance: unchanged where it is canonical.
    seen.sort(key=lambda r: (r["importance"], r["last_seen_at"], r["story_id"]), reverse=True)
    return [_pick(row) for row in seen]


def _pick(row: Mapping[str, Any]) -> Pick:
    """A candidate row as a Pick, its section chosen by code from the source's first topic."""
    fields = dict(row)
    topic = fields.pop("source_topic")
    return Pick(**fields, section=section_map.load().section(topic))


def load_stories(
    conn: Connection,
    story_ids: Collection[int],
    episode_date: dt.date,
    *,
    listener_id: int = PRIMARY,
    rated_before: dt.datetime | None = None,
) -> list[Pick]:
    """These stories as candidates for ``episode_date``, wherever they sit now, best first.

    ``last_aired_on`` counts only episodes before ``episode_date``, as it does for
    :func:`load_candidates`, and so does ``rated_before``.
    """
    if not story_ids:
        return []
    rows = conn.execute(
        _SELECT_STORIES,
        {
            "ids": list(story_ids),
            "date": episode_date,
            "listener": listener_id,
            "rated_before": rated_before,
        },
    ).mappings()
    return _as_listener_sees(conn, [dict(row) for row in rows], listener_id)


def label(section: str, text: str) -> str:
    """``text`` as spoken: the section label first (EAR-43)."""
    return f"{section_map.spoken(section)}: {text}"


def _write(
    conn: Connection,
    episode_id: int,
    draft: Draft,
    scores: Mapping[int, float],
    verdict: Verdict | None,
    local: LocalSegment | None = None,
    explored: Collection[int] = (),
    sections: Mapping[int, str] | None = None,
    items: Mapping[int, int | None] | None = None,
) -> int:
    """Write the episode's segments.

    Each story segment is stored as ``In <section>: `` and the model's text. The label
    goes on here, after grounding and the judge, so neither ever sees it and it counts
    toward no word limit (EAR-43). The open, local segment and sign-off get none.
    """
    sections = sections or {}
    items = items or {}
    # After the check and the judge, so neither sees it (EAR-62).
    spoken_open = opening.disclosed(draft.open)
    rows: list[dict[str, Any]] = [
        {"story_id": None, "kind": "open", "script_text": spoken_open,
         "est_seconds": spoken_seconds(spoken_open), "predicted_score": None,
         "was_exploration": False},
        *(
            [{"story_id": None, "kind": "local", "script_text": local.text,
              "est_seconds": local.est_seconds, "predicted_score": None,
              "was_exploration": False}]
            if local is not None else []
        ),
        *(
            {"story_id": s.story_id, "kind": "story",
             "script_text": label(sections.get(s.story_id, section_map.FALLBACK_SECTION), s.text),
             "est_seconds": s.est_seconds, "predicted_score": scores[s.story_id],
             "was_exploration": s.story_id in explored, "item_id": items.get(s.story_id)}
            for s in draft.segments
        ),
        {"story_id": None, "kind": "signoff", "script_text": draft.signoff,
         "est_seconds": spoken_seconds(draft.signoff), "predicted_score": None,
         "was_exploration": False},
    ]  # fmt: skip
    conn.execute(text("DELETE FROM segments WHERE episode_id = :id"), {"id": episode_id})
    for position, row in enumerate(rows):
        conn.execute(
            _INSERT_SEGMENT,
            {"episode_id": episode_id, "position": position, "item_id": None, **row},
        )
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
    *,
    partial: bool = False,
) -> Draft | None:
    """One script call and its validated draft.

    With ``partial``, any valid segments come back, with an open or sign-off
    that may be empty, and None only when the reply is not JSON at all: a
    backfill or reframing call keeps what it can.
    """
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
    if partial:
        read = _read_reply(completion.text, sent)
        if read is None:
            return None
        opening, segments, signoff, dropped = read
        report.dropped_segments += dropped
        return Draft(opening or "", segments, signoff or "")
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
            report.grounding_failed.add(segment.story_id)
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
    can_spend: Callable[[int], bool] | None = None,
    listener_id: int = PRIMARY,
    window_end: dt.datetime | None = None,
    embed_model: str | None = None,
) -> ScriptReport:
    """Write the script for ``listener_id``'s ``episode_date`` episode.

    The candidates are the day's shared stories; the profile, the rules, the
    exploration arms and what already aired are the listener's own.

    ``can_spend`` says whether a call of about that many tokens still fits the
    day's spend cap; the pipeline passes its spend guard's. It gates only the
    optional calls (backfill and reframing), since the stage itself was
    checked before it started.

    Topics the listener turned on or off since sign-up nudge the profile and the arms
    (:mod:`earbrief.topic_mix`), for this episode only. ``embed_model`` is the model their
    vectors must come from; None reads it as normalize does.

    ``local`` is the morning's traffic and weather (:mod:`earbrief.local`). It
    is written right after the open, as written, outside the story slots: it is
    not ranked, grounded or judged, and it does not count toward the segments.

    Raises :class:`ScriptError` (or a subclass) when there is no script to
    write. Except when the episode is locked, it first marks the episode ``failed``
    in ``conn``, so the caller should commit that and exit non-zero. Pass a
    ``report`` to keep the counts when it raises.
    """
    report = report if report is not None else ScriptReport()
    episode_id, status = conn.execute(
        _UPSERT_EPISODE, {"listener": listener_id, "date": episode_date}
    ).one()
    report.episode_id = episode_id
    if status in LOCKED_STATUSES:
        raise EpisodeLockedError(f"episode {episode_date} is {status}; its script is final")

    rules = active_rules(conn, listener_id=listener_id)
    candidates = load_candidates(conn, episode_date, listener_id=listener_id, window_end=window_end)
    ranking = load_config(config.ranking_path)
    loaded = profiles.load(conn, listener_id=listener_id)
    profile, changes = topic_mix.apply(
        conn,
        loaded.embedding if loaded else None,
        listener_id=listener_id,
        model=embed_model or NormalizeConfig.from_env().embed_model,
    )
    explore, explore_slots = _exploration(
        conn, episode_date, loaded, candidates, changes, listener_id=listener_id
    )
    explored: set[int] = set()
    #: The full selection, whose reasons the candidate log records. Backfills only add picks.
    first: list[Selection[Pick]] = []

    def choose(
        keep: Sequence[Pick] = (),
        skip: Collection[int] = (),
        explore: Sequence[str] = (),
        explore_slots: int = 0,
    ) -> list[Pick]:
        selection = select_with_reasons(
            candidates,
            episode_date,
            target_seconds=config.length_budget_s,
            limit=MAX_SEGMENTS,
            config=ranking,
            profile=profile,
            rules=rules,
            keep=keep,
            skip=skip,
            explore=explore,
            explore_slots=explore_slots,
        )
        if not first:
            first.append(selection)
        for c in selection.picks:
            scores.setdefault(c.story.story_id, c.score)
            if c.exploration:
                explored.add(c.story.story_id)
        return [c.story for c in selection.picks]

    scores: dict[int, float] = {}
    picks = choose(explore=explore, explore_slots=explore_slots)
    # Everything sent to the model once, so a backfill never retries a story.
    tried = {p.story_id for p in picks}

    def backfill(aired: Sequence[Pick]) -> list[Pick]:
        fresh = choose(keep=aired, skip=tried)[len(aired) :]
        tried.update(p.story_id for p in fresh)
        return fresh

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
            yesterday=(
                judges.yesterday(conn, episode_date, listener_id=listener_id)
                if config.judge
                else ()
            ),
            report=report,
            backfill=backfill,
            can_spend=can_spend,
        )
    except ScriptError:
        _mark_failed(conn, episode_id)
        raise
    report.segments_written = _write(
        conn,
        episode_id,
        draft,
        scores,
        verdict,
        local,
        explored,
        {c.story_id: c.section for c in candidates},
        {c.story_id: c.item_id for c in candidates},
    )
    _log_candidates(
        conn, listener_id, episode_date, episode_id, candidates_in=candidates,
        selection=first[0], tried=tried,
        grounding_failed=report.grounding_failed,
    )  # fmt: skip
    return report


def _log_candidates(
    conn: Connection,
    listener_id: int,
    episode_date: dt.date,
    episode_id: int,
    *,
    candidates_in: Sequence[Pick],
    selection: Selection[Pick],
    tried: Collection[int],
    grounding_failed: Collection[int],
) -> None:
    """Record why each story in the window did or did not air, from the segments as written.

    Best effort (EI-11): :func:`earbrief.candidates.write` logs a failure and the
    episode stands. Reading the positions back from ``segments`` means the rows
    describe exactly what airs.
    """

    def build() -> list[candidate_log.Entry]:
        aired = {
            story_id: (position, exploring)
            for story_id, position, exploring in conn.execute(
                text("""
                    SELECT story_id, position, was_exploration FROM segments
                    WHERE episode_id = :id AND kind = 'story'
                """),
                {"id": episode_id},
            )
        }
        return candidate_log.entries(
            (c.story_id for c in candidates_in),
            scores=selection.scores,
            left_out=selection.left_out,
            aired=aired,
            tried=tried,
            grounding_failed=grounding_failed,
            terms=selection.terms,
            sources={c.story_id: c.independent_source_count for c in candidates_in},
        )

    candidate_log.write(conn, listener_id, episode_date, build)


def _exploration(
    conn: Connection,
    episode_date: dt.date,
    loaded: profiles.Profile | None,
    candidates: Sequence[Pick],
    changes: topic_mix.Adjustment | None = None,
    *,
    listener_id: int = PRIMARY,
) -> tuple[list[str], int]:
    """The arms to explore today in Thompson order, and how many slots to give them.

    Nothing before setup: an episode without a profile is the general brief
    (section 9.0, point 7), and its arms do not exist yet. After setup, a
    topic in the window that has no arm gets one at the "everything else"
    prior first, so a topic that appeared after setup can be explored too.
    """
    if loaded is None or loaded.seeded_at is None:
        return [], 0
    added = profiles.add_arms(
        conn, (c.topic for c in candidates if c.topic), listener_id=listener_id
    )
    if added:
        log.info("script: %d new topic arms: %s", len(added), ", ".join(added))
    seeded_on = loaded.seeded_at.astimezone(TIMEZONE).date()
    day = bandit.day_number(episode_date, seeded_on)
    slots = bandit.exploration_slots(day)
    arms = profiles.load_arms(conn, listener_id=listener_id)
    if changes:
        arms = topic_mix.demote(conn, arms, candidates, changes, listener_id=listener_id)
    order = bandit.thompson_order(arms, bandit.episode_rng(episode_date))
    log.info("script: day %s since setup, %d exploration slots", day, slots)
    return order, slots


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
    backfill: Callable[[Sequence[Pick]], Sequence[Pick]] | None = None,
    can_spend: Callable[[int], bool] | None = None,
) -> tuple[Draft, Verdict | None]:
    """The script that would air for ``picks``, and its verdict. No database.

    This is the stage between selection and the write: the script call, its
    validation, grounding, the one regeneration and the judge. :func:`script`
    wraps it; the script regression tests (``pytest -m script_regression``) call
    it directly on frozen payloads. ``yesterday`` is the previous episode's
    story segments, which only the judge reads.

    **Backfill** (EAR-B17): ``backfill`` is given the stories airing so far, in
    running order, and returns the next-ranked eligible stories for the slots
    grounding emptied (see :func:`earbrief.rank.select`). Up to
    :data:`MAX_BACKFILL_ROUNDS` calls write them; whatever is still missing
    when the rounds or the pool run out, the episode airs without. Whenever the
    aired set is not the set the draft was written for, one reframing call
    rewrites the open, the sign-off and any transition for the final set, so
    the open never previews a story that does not air.

    Raises :class:`ScriptError` when there is no script to air. Marking the
    episode failed is the caller's business.
    """
    report = report if report is not None else ScriptReport()
    spent_before = budget.used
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

    aired = [by_id[i] for i in sent if i in passed]
    # About what one more script call costs, for the spend check.
    per_call = (budget.used - spent_before) // max(1, report.completions)
    affordable = (lambda: can_spend(per_call)) if can_spend else (lambda: True)
    if backfill is not None and len(aired) < len(picks):
        aired = await _backfill(
            client,
            config,
            budget,
            episode_date=episode_date,
            aired=aired,
            slots=len(picks),
            passed=passed,
            backfill=backfill,
            affordable=affordable,
            rules=rules,
            report=report,
            reasons=reasons,
        )

    draft = Draft(usable.open, [passed[p.story_id] for p in aired], usable.signoff)
    reframed = [p.story_id for p in aired] != sent
    if reframed:
        draft = await _reframe(
            client,
            config,
            budget,
            episode_date=episode_date,
            draft=draft,
            aired=aired,
            affordable=affordable,
            rules=rules,
            report=report,
            reasons=reasons,
        )
    # After a reframe too: its open is checked against the stories that actually air.
    draft = replace(draft, open=_checked_open(draft.open, episode_date, aired, report))
    verdict: Verdict | None = None
    if config.judge is not None:
        draft, verdict = await _judged(
            client,
            config,
            budget,
            episode_date=episode_date,
            draft=draft,
            picks=aired,
            yesterday=yesterday,
            regeneration_left=second is None and not reframed,
            rules=rules,
            report=report,
            reasons=reasons,
        )
    _log_rejection_rate(report, reasons)
    report.judge_score = verdict.score if verdict else None
    return draft, verdict


def _checked_open(
    text: str,
    episode_date: dt.date,
    aired: Sequence[Pick],
    report: ScriptReport,
    *,
    log_failure: bool = True,
) -> str:
    """``text`` if it meets the open's three requirements for the stories airing, else the template.

    The model is never asked again (EI-11). The log line names the date and the reason,
    never the text.
    """
    sections = opening.distinct(p.section for p in aired)
    reason = opening.check(text, episode_date, sections)
    if reason is None:
        return text
    if log_failure:
        log.info(
            "script: the open for %s failed its check (%s); using the template",
            episode_date,
            reason,
        )
    report.open_template = True
    return opening.template(episode_date, sections)


async def _backfill(
    client: LLMClient,
    config: ScriptConfig,
    budget: TokenBudget,
    *,
    episode_date: dt.date,
    aired: Sequence[Pick],
    slots: int,
    passed: dict[int, Segment],
    backfill: Callable[[Sequence[Pick]], Sequence[Pick]],
    affordable: Callable[[], bool],
    rules: Sequence[Rule],
    report: ScriptReport,
    reasons: Counter[str],
) -> list[Pick]:
    """The stories that air once the emptied slots are refilled, in running order.

    Replacements go after the stories already airing, in rank order, and their
    passing segments are added to ``passed``. A round stops the backfill when
    the pool, the token cap or the spend cap runs out; none of them fails the
    episode.
    """
    aired = list(aired)
    for _ in range(MAX_BACKFILL_ROUNDS):
        short = slots - len(aired)
        if short <= 0:
            break
        fresh = list(backfill(aired))[:short]
        if not fresh:
            log.info("backfill: no eligible story left; airing %d of %d", len(aired), slots)
            break
        if not affordable():
            log.info("backfill: the spend cap leaves no room; airing %d of %d", len(aired), slots)
            break
        sent = [p.story_id for p in fresh]
        log.info("backfill: %d slots empty; writing stories %s", short, sent)
        # The episode budget, scaled to these stories, so the model does not
        # stretch one segment to fill the whole show.
        length = max(1, config.length_budget_s * len(fresh) // slots)
        prompt = build_prompt(episode_date, length, fresh, rules=rules)
        try:
            draft = await _ask(
                client, config, budget, config.system_prompt(), prompt, sent, report, partial=True
            )
        except (BudgetExhaustedError, LLMUnavailableError) as exc:
            log.warning("backfill: stopping, %s", exc)
            break
        report.backfill_calls += 1
        ok: dict[int, Segment] = {}
        if draft is not None:
            ok, _ = _ground(draft, {p.story_id: p for p in fresh}, report, reasons)
        for pick in fresh:
            if pick.story_id in ok:
                aired.append(pick)
                passed[pick.story_id] = ok[pick.story_id]
                report.backfilled += 1
            else:
                report.grounding_dropped += 1
    return aired


async def _reframe(
    client: LLMClient,
    config: ScriptConfig,
    budget: TokenBudget,
    *,
    episode_date: dt.date,
    draft: Draft,
    aired: Sequence[Pick],
    affordable: Callable[[], bool],
    rules: Sequence[Rule],
    report: ScriptReport,
    reasons: Counter[str],
) -> Draft:
    """``draft`` with its open, sign-off and transitions written for ``aired``.

    One call, given the final segments as ``written``. A returned segment
    airs only if it passes grounding; otherwise the written one does. If the
    call cannot run or gives no open and sign-off, a fixed open and sign-off
    that name no story air instead of the stale ones.
    """
    report.reframed = True
    written = {s.story_id: s for s in draft.segments}
    fallback = Draft(
        opening.template(episode_date, opening.distinct(p.section for p in aired)),
        list(draft.segments),
        FALLBACK_SIGNOFF,
    )
    if not affordable():
        log.info("script: the spend cap leaves no room to reframe; using the fixed open")
        report.open_template = True
        return fallback
    sent = [p.story_id for p in aired]
    prompt = build_prompt(
        episode_date,
        config.length_budget_s,
        aired,
        rules=rules,
        written={i: s.text for i, s in written.items()},
    )
    log.info("script: reframing the open and sign-off for the %d stories airing", len(aired))
    try:
        reply = await _ask(
            client, config, budget, config.system_prompt(), prompt, sent, report, partial=True
        )
    except (BudgetExhaustedError, LLMUnavailableError) as exc:
        log.warning("script: no reframe, using the fixed open: %s", exc)
        report.open_template = True
        return fallback
    if reply is None or not (reply.open and reply.signoff):
        log.info("script: the reframe was unusable; using the fixed open")
        report.open_template = True
        return fallback
    rewritten, _ = _ground(reply, {p.story_id: p for p in aired}, report, reasons)
    return Draft(reply.open, [rewritten.get(i, written[i]) for i in sent], reply.signoff)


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
    # The open is checked with a throwaway report: the run's report and log only
    # say "template" if the rewrite is kept and its open was replaced.
    opened = _checked_open(rewrite.open, episode_date, picks, ScriptReport(), log_failure=False)
    candidate = Draft(
        opened,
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
    if opened != rewrite.open:
        report.open_template = True
        reason = opening.check(
            rewrite.open, episode_date, opening.distinct(p.section for p in picks)
        )
        log.info(
            "script: the open for %s failed its check in the judge's rewrite (%s); "
            "using the template",
            episode_date,
            reason,
        )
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
    # The sections and the date are in the payload so the open can meet its check.
    sections = payload["sections"]
    return json.dumps(
        {
            "open": (
                f"Good morning, it's {payload['date_spoken']}. Today's sections are "
                f"{opening.join(sections)}. {headlines}. We begin in {sections[0]}."
            ),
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
        f"backfill: {report.backfilled} aired from {report.backfill_calls} calls"
        f"{', open and sign-off reframed' if report.reframed else ''}\n"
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
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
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
