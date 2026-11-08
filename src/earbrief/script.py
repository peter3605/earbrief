"""Stage 5: script.

Write one episode's script from the day's top stories as structured segments:
an open, 5-7 story segments and a sign-off (design sections 4 and 7). Each is
its own ``segments`` row, so TTS and listening data can work per segment later.

v0 cuts this down, per section 15:

- **No ranking.** Take the top items by ``importance`` from the episode's
  window and drop near-duplicate titles. Two hard rules from section 3 are
  cheap enough to apply now because ``claim_type`` already exists: no
  ``speculation``, and at most one ``analysis``. Items an earlier episode
  already aired are skipped.
- **One story per item.** Clustering (EAR-19) does not exist yet, but
  ``segments.story_id`` must point at a story. Each selected item gets a story
  of its own, reused if it already has one. EAR-19 replaces this with real
  clusters.
- **One script call, no judge.** The reply is validated outside the model. A
  segment with a bad id, empty text or an ``est_seconds`` outside 45-95 is
  dropped. A draft left with fewer than five segments (or, on a thin day, fewer
  than every story sent), or with no open or no sign-off, gets one retry. If
  that also fails, the episode is marked ``failed`` and nothing is written
  ("no garbage episodes", section 11).
- **A thin day is a short episode.** Five to seven stories is the aim, but
  fewer than five eligible items gives a shorter episode, never a failed run
  (section 11). Only a day with no eligible item at all has no episode.

The prompt's factual rules are in this module and the voice is in
``prompts/voice.md``, read on every run. That way the voice can change without
a deploy, and editing the voice file cannot loosen the "only facts in the
payload" rule. The deterministic grounding check comes in a later story.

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
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anyio
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from earbrief.db import database_url
from earbrief.llm import (
    BudgetExhaustedError,
    LLMClient,
    LLMRequest,
    ProviderNotConfiguredError,
    TokenBudget,
    client_from_env,
)

log = logging.getLogger(__name__)

TASK = "script"
#: The story segments a draft must keep, when at least this many were sent.
#: On a thin day the floor is every story sent instead (see :func:`required`).
MIN_SEGMENTS = 5
MAX_SEGMENTS = 7
#: Accepted ``est_seconds`` for a story segment. Section 4 says 45-90 seconds
#: and the prompt asks for that; validation allows a little over.
MIN_SEGMENT_SECONDS = 45
MAX_SEGMENT_SECONDS = 95
#: Speaking rate used to estimate the open and sign-off, which the model does
#: not time. 150 words a minute is a normal broadcast pace.
WORDS_PER_SECOND = 2.5
#: Candidates read from the database before dedup and the policy rules. Far
#: more than seven so that duplicates and skipped items cannot leave the
#: episode short, and still only titles and summaries, never vectors.
CANDIDATE_POOL = 200
#: Two titles are near-duplicates at or above this Jaccard similarity of their
#: content words.
DUPLICATE_THRESHOLD = 0.6
#: An item aired in an episode up to this many days earlier is not picked again.
AIRED_LOOKBACK_DAYS = 7
#: The two episode statuses after scripting. A script cannot be replaced once
#: its audio exists.
LOCKED_STATUSES = frozenset({"rendered", "published"})

DEFAULT_VOICE_PATH = Path(__file__).resolve().parents[2] / "prompts" / "voice.md"

RULES = f"""\
You write the script for one episode of a private daily news podcast.

Input is JSON: {{"date", "length_budget_s", "stories": [{{"story_id", "title",
"summary", "entities", "claim_type", "source", "cites_source"}}]}}.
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
- Each segment is one story, {MIN_SEGMENT_SECONDS}-90 seconds read aloud at about 150 words
  a minute. est_seconds is your estimate of that, as an integer.
- The open is about 15 seconds and the sign-off about 10. They contain no news
  beyond naming stories that are in the payload.
- Use each story_id once, exactly as given.

How the show sounds:

"""


@dataclass(frozen=True)
class ScriptConfig:
    model: str
    length_budget_s: int
    voice_path: Path

    @classmethod
    def from_env(cls) -> ScriptConfig:
        return cls(
            model=os.environ.get("SCRIPT_MODEL") or "large",
            length_budget_s=int(os.environ.get("SCRIPT_LENGTH_S") or 420),
            voice_path=Path(os.environ.get("SCRIPT_VOICE_PATH") or DEFAULT_VOICE_PATH),
        )

    def system_prompt(self) -> str:
        """The rules, then the voice guide as it is on disk right now."""
        return RULES + self.voice_path.read_text(encoding="utf-8").strip() + "\n"


@dataclass(frozen=True)
class Pick:
    """A selected item, carrying what the prompt needs and nothing heavier."""

    item_id: int
    title: str
    summary: str
    entities: list[dict[str, str]]
    claim_type: str
    cites_source: str | None
    importance: int
    source: str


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
    stories_created: int = 0
    completions: int = 0
    #: Story segments a reply contained that validation threw out, over all attempts.
    dropped_segments: int = 0
    segments_written: int = 0


class ScriptError(RuntimeError):
    """The stage could not produce a script. The episode is left without one."""


class NotEnoughStoriesError(ScriptError):
    """No eligible item in the window, so no episode. No model call was made."""


class EpisodeLockedError(ScriptError):
    """The episode already has audio, so its script cannot be replaced."""


# ── Selection ──────────────────────────────────────────────────────────────

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "into",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "over",
        "says",
        "said",
        "than",
        "that",
        "the",
        "their",
        "this",
        "to",
        "up",
        "was",
        "were",
        "will",
        "with",
        "after",
        "amid",
        "new",
    }
)
_WORD = re.compile(r"[a-z0-9]+")


def title_words(title: str) -> frozenset[str]:
    """The content words of a title, lowercased."""
    return frozenset(w for w in _WORD.findall(title.lower()) if w not in _STOPWORDS)


def near_duplicate(a: str, b: str) -> bool:
    """Whether two titles describe the same story, judged by their words.

    Jaccard similarity on content words. It catches the same wire story under
    two outlets' headlines without needing embeddings. Clustering (EAR-19) does
    this properly.
    """
    wa, wb = title_words(a), title_words(b)
    if not wa or not wb:
        return a.strip().lower() == b.strip().lower()
    return len(wa & wb) / len(wa | wb) >= DUPLICATE_THRESHOLD


def select(candidates: Sequence[Pick], limit: int = MAX_SEGMENTS) -> list[Pick]:
    """Up to ``limit`` picks in candidate order: no near-duplicates, one analysis.

    ``candidates`` arrive best first and with speculation already excluded.
    """
    picks: list[Pick] = []
    for candidate in candidates:
        if len(picks) >= limit:
            break
        if candidate.claim_type == "analysis" and any(p.claim_type == "analysis" for p in picks):
            continue
        if any(near_duplicate(candidate.title, p.title) for p in picks):
            continue
        picks.append(candidate)
    return picks


def window(episode_date: dt.date) -> tuple[dt.datetime, dt.datetime]:
    """The 48 hours of news an episode draws on: the day before, and the day itself.

    Matches clustering's rolling 48-hour window (section 7, stage 3). Items an
    earlier episode already aired are excluded separately, so the overlap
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


def spoken_seconds(script_text: str) -> int:
    """A rough read-aloud length, for the parts the model does not time."""
    return max(1, round(len(script_text.split()) / WORDS_PER_SECOND))


# ── Prompt ─────────────────────────────────────────────────────────────────


def build_prompt(
    episode_date: dt.date, length_budget_s: int, stories: Sequence[tuple[int, Pick]]
) -> str:
    return json.dumps(
        {
            "date": episode_date.isoformat(),
            "length_budget_s": length_budget_s,
            "stories": [
                {
                    "story_id": story_id,
                    "title": pick.title,
                    "summary": pick.summary,
                    "entities": pick.entities,
                    "claim_type": pick.claim_type,
                    "source": pick.source,
                    "cites_source": pick.cites_source,
                }
                for story_id, pick in stories
            ],
        },
        ensure_ascii=False,
    )


def prompt_payload(request: LLMRequest) -> dict[str, Any]:
    """What a script request carries. For responders and tests."""
    return json.loads(request.prompt)


# ── Database ───────────────────────────────────────────────────────────────

# Best first. A raw item with no published_at counts from when it was fetched.
_SELECT_CANDIDATES = text("""
    SELECT i.id AS item_id, i.title, i.summary, i.entities, i.claim_type,
           i.cites_source, i.importance, s.name AS source
    FROM items i
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
    WHERE COALESCE(r.published_at, r.fetched_at) >= :start
      AND COALESCE(r.published_at, r.fetched_at) < :end
      AND i.claim_type <> 'speculation'
      AND NOT EXISTS (
            SELECT 1
            FROM story_items si
            JOIN segments g ON g.story_id = si.story_id
            JOIN episodes e ON e.id = g.episode_id
            WHERE si.item_id = i.id
              AND e.episode_date < :date
              AND e.episode_date >= :aired_since)
    ORDER BY i.importance DESC, COALESCE(r.published_at, r.fetched_at) DESC, i.id DESC
    LIMIT :pool
""")

_UPSERT_EPISODE = text("""
    INSERT INTO episodes (episode_date, status) VALUES (:date, 'pending')
    ON CONFLICT (listener_id, episode_date) DO UPDATE SET status = episodes.status
    RETURNING id, status
""")

_EXISTING_STORY = text("""
    SELECT id FROM stories WHERE canonical_item_id = :item_id ORDER BY id LIMIT 1
""")

# The embedding is copied in SQL, so the vector is never read into Python.
_INSERT_STORY = text("""
    INSERT INTO stories (canonical_item_id, first_seen_at, last_seen_at,
                         independent_source_count, max_trust, embedding)
    SELECT i.id, COALESCE(r.published_at, r.fetched_at),
           COALESCE(r.published_at, r.fetched_at), 1, s.trust_score, i.embedding
    FROM items i
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
    WHERE i.id = :item_id
    RETURNING id
""")

_LINK_STORY = text("""
    INSERT INTO story_items (story_id, item_id) VALUES (:story_id, :item_id)
    ON CONFLICT DO NOTHING
""")

_INSERT_SEGMENT = text("""
    INSERT INTO segments (episode_id, story_id, kind, position, script_text, est_seconds)
    VALUES (:episode_id, :story_id, :kind, :position, :script_text, :est_seconds)
""")


def _candidates(conn: Connection, episode_date: dt.date) -> list[Pick]:
    start, end = window(episode_date)
    rows = conn.execute(
        _SELECT_CANDIDATES,
        {
            "start": start,
            "end": end,
            "date": episode_date,
            "aired_since": episode_date - dt.timedelta(days=AIRED_LOOKBACK_DAYS),
            "pool": CANDIDATE_POOL,
        },
    ).mappings()
    return [Pick(**row) for row in rows]


def _story_for(conn: Connection, item_id: int, report: ScriptReport) -> int:
    story_id = conn.execute(_EXISTING_STORY, {"item_id": item_id}).scalar()
    if story_id is None:
        story_id = conn.execute(_INSERT_STORY, {"item_id": item_id}).scalar_one()
        report.stories_created += 1
    conn.execute(_LINK_STORY, {"story_id": story_id, "item_id": item_id})
    return story_id


def _write(conn: Connection, episode_id: int, draft: Draft) -> int:
    rows: list[dict[str, Any]] = [
        {"story_id": None, "kind": "open", "script_text": draft.open,
         "est_seconds": spoken_seconds(draft.open)},
        *(
            {"story_id": s.story_id, "kind": "story", "script_text": s.text,
             "est_seconds": s.est_seconds}
            for s in draft.segments
        ),
        {"story_id": None, "kind": "signoff", "script_text": draft.signoff,
         "est_seconds": spoken_seconds(draft.signoff)},
    ]  # fmt: skip
    conn.execute(text("DELETE FROM segments WHERE episode_id = :id"), {"id": episode_id})
    for position, row in enumerate(rows):
        conn.execute(_INSERT_SEGMENT, {"episode_id": episode_id, "position": position, **row})
    conn.execute(text("UPDATE episodes SET status = 'scripted' WHERE id = :id"), {"id": episode_id})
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


async def script(
    conn: Connection,
    client: LLMClient,
    *,
    episode_date: dt.date,
    config: ScriptConfig,
    budget: TokenBudget,
    report: ScriptReport | None = None,
) -> ScriptReport:
    """Write the script for ``episode_date``'s episode.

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

    picks = select(_candidates(conn, episode_date))
    report.picked = len(picks)
    if not picks:
        _mark_failed(conn, episode_id)
        raise NotEnoughStoriesError(f"no eligible items for {episode_date}; no episode")
    if len(picks) < MIN_SEGMENTS:
        log.info("script: only %d eligible items; a short episode", len(picks))

    stories = [(_story_for(conn, p.item_id, report), p) for p in picks]
    sent = [story_id for story_id, _ in stories]
    system = config.system_prompt()
    prompt = build_prompt(episode_date, config.length_budget_s, stories)

    try:
        draft = await _ask(client, config, budget, system, prompt, sent, report)
        if draft is None:
            log.info("script: draft unusable, retrying once")
            draft = await _ask(client, config, budget, system, prompt, sent, report)
    except BudgetExhaustedError as exc:
        _mark_failed(conn, episode_id)
        raise ScriptError(f"{exc}; no script for {episode_date}") from exc
    if draft is None:
        _mark_failed(conn, episode_id)
        raise ScriptError(f"two unusable drafts for {episode_date}; publishing nothing")

    report.segments_written = _write(conn, episode_id, draft)
    return report


# ── Offline responder (LLM_PROVIDER=fake) ──────────────────────────────────


def offline_reply(request: LLMRequest) -> str:
    """A schema-valid script built from the payload alone. Deterministic.

    It lets ``python -m earbrief.script`` run end to end with no provider. Each
    segment is the story's own title and summary with a source credit, so it
    is grounded by construction and reads nothing like a real script. Its
    ``est_seconds`` is the word-count estimate clamped into range, so the
    timing of fake segments is not real.
    """
    payload = prompt_payload(request)
    stories = payload["stories"]
    segments = []
    for story in stories:
        body = f"{story['title']}. {story['summary']} That is from {story['source']}."
        est = min(90, max(MIN_SEGMENT_SECONDS, spoken_seconds(body)))
        segments.append({"story_id": story["story_id"], "text": body, "est_seconds": est})
    headlines = "; ".join(s["title"] for s in stories[:3])
    return json.dumps(
        {
            "open": f"This is the briefing for {payload['date']}. Coming up: {headlines}.",
            "segments": segments,
            "signoff": "That is the briefing. Until tomorrow.",
        }
    )


RESPONDERS = {TASK: offline_reply}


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
        f"episode {report.episode_id}: {report.picked} stories picked "
        f"({report.stories_created} new), {report.segments_written} segments written, "
        f"{report.dropped_segments} dropped\n"
        f"{report.completions} completions, {budget.used} of {budget.limit} tokens"
    )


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
                conn.commit()  # keeps the 'failed' status and any stories made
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
