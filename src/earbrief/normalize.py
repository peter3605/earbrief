"""Stage 2 — normalize.

Turn ``raw_items`` into ``items``: a clean title, a two-sentence summary,
topics, entities, an event type, the claim type and the cited source, and an
importance score, then an embedding of ``title + summary``. Design section 7
fixes the shape:

- **Batches of 10** to a small model with structured output.
- **Validated outside the model.** Each entry is checked against the schema
  below. Invalid entries get one retry and are then dropped, never retried
  indefinitely.
- **Cached by** ``content_hash`` + ``model_version`` (the ``normalize_cache``
  table), so a re-run makes no calls. That includes entries already dropped.
- **One embeddings call per batch.**

``claim_type`` and ``cites_source`` are extracted here, not inferred later,
because the credibility rules (section 3) and the no-laundering rule key on
them. ``claim_type`` also carries ``not_news``: a quiz, puzzle, listicle or
"guess the ..." game is not a story at all, and eligibility drops it. It is a
closed value rather than an ``event_type``, which is free text the model
invents.

Three choices here are about running on a small shared box:

- **The episode's window first, then newest first, a page at a time.** Given
  the episode's 48-hour window, every item published inside it is normalized
  before any item outside it, newest publication first. Ingest order is no
  guide: a source added after an outage brings weeks of backlog with the
  highest ids. The backlog is never held in memory, and when the token cap
  stops a run early, today's news is what got normalized.
- **A reserve is kept for the stages after it.** The pipeline passes
  ``reserve``, and normalize stops while that many tokens of the cap are still
  unspent. It also passes ``can_spend``, which says whether the day's spend cap
  still fits the script and the episode's audio. So a backlog can cost the
  episode some old items but never its script.
- **Items are written from the cache in SQL**, so a 1536-float vector is never
  read back into Python.
- **The caller owns the transaction**, as with ingest. ``on_batch`` is the hook
  the command uses to commit after each batch, so an interrupted run keeps what
  it paid for.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import logging
import os
import re
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import anyio
from sqlalchemy import Connection, TextClause, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from earbrief.db import database_url, display_database_url
from earbrief.llm import (
    EMBEDDING_DIMS,
    BudgetExhaustedError,
    LLMClient,
    LLMRequest,
    ProviderNotConfiguredError,
    TokenBudget,
    client_from_env,
)

log = logging.getLogger(__name__)

TASK = "normalize"
BATCH_SIZE = 10
#: Bump when the prompt or the schema changes. It is part of ``model_version``,
#: so a new prompt misses the cache instead of mixing old and new extractions.
PROMPT_VERSION = "n2"
#: Body characters sent per item. Feeds sometimes carry a whole article in
#: ``content:encoded``; the summary needs the lede, not the article.
MAX_BODY_CHARS = 1500
#: Candidates read from the database per round trip.
PAGE_SIZE = 50

#: ``not_news`` is not a credibility grade: it marks an item that is not news
#: (quiz, puzzle, listicle, trivia), which eligibility never lets run.
NOT_NEWS = "not_news"
CLAIM_TYPES = frozenset({"reported_fact", "analysis", "opinion", "speculation", NOT_NEWS})
ENTITY_TYPES = frozenset({"person", "org", "place", "product", "event", "other"})

SYSTEM_PROMPT = f"""\
You normalize news items for a daily audio briefing.

Input is JSON: {{"items": [{{"raw_item_id", "source", "title", "body"}}]}}.
Reply with JSON only, no prose and no code fence:
{{"items": [{{
  "raw_item_id": <the id you were given>,
  "title": "clean headline, no clickbait punctuation",
  "summary": "two sentences, factual, no adjectives of judgement",
  "topics": ["snake_case_topic", ...],      // 1-5
  "entities": [{{"name": "...", "type": "person|org|place|product|event|other"}}],
  "event_type": "short snake_case label, e.g. signing, election, earnings",
  "claim_type": "reported_fact|analysis|opinion|speculation|not_news",
  "cites_source": "outlet the item credits for its information, or null",
  "importance": 1-5
}}]}}

Rules:
- One entry per input item, with its raw_item_id unchanged.
- Use only facts in the item. Do not add context you were not given.
- cites_source is another outlet the item attributes its reporting to ("as first
  reported by The Athletic"). The item's own source is never its cites_source.
- claim_type not_news: the item is not news but a game or a list: a quiz,
  puzzle, crossword, trivia, "guess the ..." or "can you name ..." challenge,
  poll, or listicle ("10 best ...", "ranked: ..."). Use it whatever the topic,
  and even when the item is accurate. Reporting, interviews, reviews, analysis
  and opinion are never not_news.
- importance: 5 = major news most people would want today; 1 = minor or niche.
- Use at most {BATCH_SIZE} entries.
"""


@dataclass(frozen=True)
class NormalizeConfig:
    model: str
    embed_model: str

    @classmethod
    def from_env(cls) -> NormalizeConfig:
        return cls(
            model=os.environ.get("NORMALIZE_MODEL") or "small",
            embed_model=os.environ.get("EMBED_MODEL") or "embed",
        )

    @property
    def model_version(self) -> str:
        return f"{self.model}+{self.embed_model}+{PROMPT_VERSION}"


@dataclass(frozen=True)
class Candidate:
    raw_item_id: int
    source: str
    title: str
    body: str | None
    content_hash: str


@dataclass
class NormalizeReport:
    considered: int = 0
    written: int = 0
    cache_hits: int = 0
    rejected: int = 0
    #: Left for the next run: invalid once, and the cap ran out before the retry.
    deferred: int = 0
    completions: int = 0
    embed_calls: int = 0
    budget_exhausted: bool = False
    rejected_ids: list[int] = field(default_factory=list)


# ── Validation ─────────────────────────────────────────────────────────────


def _nonempty_str(value: Any, max_len: int) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value[:max_len] if value else None


def validate_entry(entry: Any) -> dict[str, Any] | None:
    """The cached extraction for one model entry, or None if it is invalid.

    ``raw_item_id`` is checked by the caller, which knows which ids it sent.
    Strings are trimmed and capped. Anything else wrong drops the entry.
    """
    if not isinstance(entry, dict):
        return None
    title = _nonempty_str(entry.get("title"), 300)
    summary = _nonempty_str(entry.get("summary"), 1000)
    event_type = _nonempty_str(entry.get("event_type"), 60)
    if not (title and summary and event_type):
        return None

    topics = entry.get("topics")
    if not isinstance(topics, list) or not 1 <= len(topics) <= 5:
        return None
    clean_topics = [_nonempty_str(t, 60) for t in topics]
    if any(t is None for t in clean_topics):
        return None

    entities = entry.get("entities")
    if not isinstance(entities, list):
        return None
    clean_entities = []
    for entity in entities:
        if not isinstance(entity, dict):
            return None
        name = _nonempty_str(entity.get("name"), 200)
        kind = entity.get("type")
        if name is None or kind not in ENTITY_TYPES:
            return None
        clean_entities.append({"name": name, "type": kind})

    claim_type = entry.get("claim_type")
    if claim_type not in CLAIM_TYPES:
        return None

    cites_source = entry.get("cites_source")
    if cites_source is not None:
        if not isinstance(cites_source, str):
            return None
        cites_source = cites_source.strip()[:200] or None

    importance = entry.get("importance")
    # bool is an int subclass; True is not an importance score.
    if isinstance(importance, bool) or not isinstance(importance, int):
        return None
    if not 1 <= importance <= 5:
        return None

    return {
        "title": title,
        "summary": summary,
        "topics": clean_topics,
        "entities": clean_entities,
        "event_type": event_type,
        "claim_type": claim_type,
        "cites_source": cites_source,
        "importance": importance,
    }


def _strip_fence(reply: str) -> str:
    reply = reply.strip()
    match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", reply, flags=re.DOTALL)
    return match.group(1) if match else reply


def parse_reply(reply: str, sent: set[int]) -> dict[int, dict[str, Any]]:
    """The valid extractions in a model reply, by ``raw_item_id``.

    Entries for ids that were not sent are ignored; so is a second entry for
    the same id. A reply that is not JSON yields nothing, and the caller treats
    every id as invalid.
    """
    try:
        document = json.loads(_strip_fence(reply))
    except json.JSONDecodeError:
        return {}
    entries = document.get("items") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        return {}

    valid: dict[int, dict[str, Any]] = {}
    seen: set[int] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        raw_id = entry.get("raw_item_id")
        if isinstance(raw_id, bool) or not isinstance(raw_id, int) or raw_id not in sent:
            continue
        if raw_id in seen:
            continue
        seen.add(raw_id)
        extraction = validate_entry(entry)
        if extraction is not None:
            valid[raw_id] = extraction
    return valid


# ── Prompt ─────────────────────────────────────────────────────────────────

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def plain_text(value: str | None, limit: int = MAX_BODY_CHARS) -> str:
    """Feed HTML reduced to the text a model should read."""
    if not value:
        return ""
    flat = _SPACE.sub(" ", html.unescape(_TAG.sub(" ", value))).strip()
    return flat[:limit]


def build_prompt(batch: Sequence[Candidate]) -> str:
    return json.dumps(
        {
            "items": [
                {
                    "raw_item_id": c.raw_item_id,
                    "source": c.source,
                    "title": plain_text(c.title, 300),
                    "body": plain_text(c.body),
                }
                for c in batch
            ]
        },
        ensure_ascii=False,
    )


def prompt_items(request: LLMRequest) -> list[dict[str, Any]]:
    """The items a normalize request carries. For responders and tests."""
    return json.loads(request.prompt)["items"]


# ── Database ───────────────────────────────────────────────────────────────

# What clustering calls an item's time: when it was published, or when it was
# fetched if the feed gave no date. NOT NULL, because fetched_at is.
_SEEN_AT = "COALESCE(r.published_at, r.fetched_at)"
_IN_WINDOW = f"({_SEEN_AT} >= :start AND {_SEEN_AT} < :end)"

#: The phases of one run: the episode's window, then everything else. Without
#: a window there is one phase over every row.
_PHASES = {"window": _IN_WINDOW, "rest": f"NOT {_IN_WINDOW}", "all": "TRUE"}


def _select_candidates(phase: str) -> TextClause:
    """Newest first by publication time, keyset-paged on (seen_at, id).

    Skips rows already normalized under this model_version and rows whose text
    the model has already been rejected on.
    """
    return text(f"""
        SELECT r.id AS raw_item_id, s.name AS source, r.raw_title AS title,
               r.raw_body AS body, r.content_hash, {_SEEN_AT} AS seen_at
        FROM raw_items r
        JOIN sources s ON s.id = r.source_id
        LEFT JOIN items i ON i.raw_item_id = r.id
        WHERE ({_SEEN_AT}, r.id) < (:before_at, :before_id)
          AND {_PHASES[phase]}
          AND (i.id IS NULL OR i.model_version <> :mv)
          AND NOT EXISTS (
                SELECT 1 FROM normalize_cache c
                WHERE c.content_hash = r.content_hash
                  AND c.model_version = :mv
                  AND c.extraction IS NULL)
        ORDER BY {_SEEN_AT} DESC, r.id DESC
        LIMIT :page
    """)


_SELECT_CACHED = text("""
    SELECT extraction IS NOT NULL AS accepted FROM normalize_cache
    WHERE model_version = :mv AND content_hash = :content_hash
""")

_INSERT_CACHE = text("""
    INSERT INTO normalize_cache (content_hash, model_version, extraction, embedding)
    VALUES (:content_hash, :mv, CAST(:extraction AS jsonb), CAST(:embedding AS vector))
    ON CONFLICT (content_hash, model_version) DO NOTHING
""")

# Every item is written from its cache row, hit or fresh, so there is one write
# path and the vector stays in the database.
_WRITE_ITEM = text("""
    INSERT INTO items (raw_item_id, title, summary, topics, entities, event_type,
                       claim_type, cites_source, importance, embedding, model_version)
    SELECT :raw_item_id,
           c.extraction->>'title',
           c.extraction->>'summary',
           ARRAY(SELECT jsonb_array_elements_text(c.extraction->'topics')),
           c.extraction->'entities',
           c.extraction->>'event_type',
           c.extraction->>'claim_type',
           c.extraction->>'cites_source',
           (c.extraction->>'importance')::int,
           c.embedding,
           c.model_version
    FROM normalize_cache c
    WHERE c.content_hash = :content_hash AND c.model_version = :mv
      AND c.extraction IS NOT NULL
    ON CONFLICT (raw_item_id) DO UPDATE SET
      title = EXCLUDED.title, summary = EXCLUDED.summary, topics = EXCLUDED.topics,
      entities = EXCLUDED.entities, event_type = EXCLUDED.event_type,
      claim_type = EXCLUDED.claim_type, cites_source = EXCLUDED.cites_source,
      importance = EXCLUDED.importance, embedding = EXCLUDED.embedding,
      model_version = EXCLUDED.model_version
""")


#: The keyset's starting point: later than any item's time.
_FAR_FUTURE = dt.datetime(9999, 1, 1, tzinfo=dt.UTC)


def _candidates(
    conn: Connection, mv: str, window: tuple[dt.datetime, dt.datetime] | None
) -> Iterator[Candidate]:
    phases = ("window", "rest") if window else ("all",)
    start, end = window or (None, None)
    for phase in phases:
        query = _select_candidates(phase)
        before_at, before_id = _FAR_FUTURE, 2**63 - 1
        while True:
            params = {
                "before_at": before_at,
                "before_id": before_id,
                "start": start,
                "end": end,
                "mv": mv,
                "page": PAGE_SIZE,
            }
            rows = conn.execute(query, params).mappings().all()
            if not rows:
                break
            for row in rows:
                yield Candidate(**{k: v for k, v in row.items() if k != "seen_at"})
            before_at, before_id = rows[-1]["seen_at"], rows[-1]["raw_item_id"]


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(repr(float(x)) for x in vector) + "]"


# ── The stage ──────────────────────────────────────────────────────────────


class _Run:
    def __init__(
        self,
        conn: Connection,
        client: LLMClient,
        config: NormalizeConfig,
        budget: TokenBudget,
        on_batch: Callable[[], None] | None,
        window: tuple[dt.datetime, dt.datetime] | None = None,
        reserve: int = 0,
        can_spend: Callable[[], bool] | None = None,
    ) -> None:
        self.conn = conn
        self.client = client
        self.config = config
        self.budget = budget
        self.window = window
        self.reserve = reserve
        self.can_spend = can_spend or (lambda: True)
        self.on_batch = on_batch or (lambda: None)
        self.mv = config.model_version
        self.report = NormalizeReport()

    def write(self, candidates: Sequence[Candidate]) -> None:
        for c in candidates:
            self.conn.execute(
                _WRITE_ITEM,
                {"raw_item_id": c.raw_item_id, "content_hash": c.content_hash, "mv": self.mv},
            )
        self.report.written += len(candidates)

    def stop_reason(self) -> str | None:
        """Why no further call may be made, or None while one may."""
        used, limit = self.budget.used, self.budget.limit
        if used >= limit - self.reserve:
            return f"token cap reached: {used} of {limit} used, {self.reserve} kept for the script"
        if not self.can_spend():
            return "daily spend cap reached: the rest is kept for the script and TTS"
        return None

    def check(self) -> None:
        reason = self.stop_reason()
        if reason is not None:
            raise BudgetExhaustedError(reason)

    async def ask(self, batch: Sequence[Candidate]) -> dict[int, dict[str, Any]]:
        self.check()
        completion = await self.client.complete(
            LLMRequest(
                model=self.config.model,
                system=SYSTEM_PROMPT,
                prompt=build_prompt(batch),
                max_output_tokens=4096,
                task=TASK,
            )
        )
        self.report.completions += 1
        self.budget.charge(completion.input_tokens + completion.output_tokens)
        valid = parse_reply(completion.text, {c.raw_item_id for c in batch})
        if not valid:
            # A whole reply lost is rare and not reproducible on replay; keep
            # enough of it to tell truncation from malformed JSON from refusal.
            log.warning(
                "normalize: no valid entry in a reply for %d items (%d output tokens): %.300r",
                len(batch),
                completion.output_tokens,
                completion.text,
            )
        return valid

    async def resolve(self, groups: dict[str, list[Candidate]]) -> None:
        """Extract, embed and cache one batch of distinct texts, then write them.

        ``groups`` maps a content hash to every candidate carrying that text; the
        model sees the first of each.
        """
        heads = [members[0] for members in groups.values()]
        valid = await self.ask(heads)
        missing = [c for c in heads if c.raw_item_id not in valid]
        retried = False
        if missing and self.stop_reason() is None:
            log.info("normalize: retrying %d invalid entries", len(missing))
            valid |= await self.ask(missing)
            retried = True

        accepted = [c for c in heads if c.raw_item_id in valid]
        if accepted:
            # Not budget-checked: the extraction is already paid for, and an
            # embedding call is a rounding error next to it.
            texts = [
                f"{valid[c.raw_item_id]['title']}\n{valid[c.raw_item_id]['summary']}"
                for c in accepted
            ]
            embeddings = await self.client.embed(texts, model=self.config.embed_model)
            self.report.embed_calls += 1
            self.budget.charge(embeddings.input_tokens)
            if len(embeddings.vectors) != len(accepted):
                raise ValueError(
                    f"embed returned {len(embeddings.vectors)} vectors for {len(accepted)} texts"
                )
            for c, vector in zip(accepted, embeddings.vectors, strict=True):
                if len(vector) != EMBEDDING_DIMS:
                    raise ValueError(
                        f"{self.config.embed_model} returned {len(vector)} dims; "
                        f"items.embedding is vector({EMBEDDING_DIMS})"
                    )
                self.conn.execute(
                    _INSERT_CACHE,
                    {
                        "content_hash": c.content_hash,
                        "mv": self.mv,
                        "extraction": json.dumps(valid[c.raw_item_id]),
                        "embedding": _vector_literal(vector),
                    },
                )
                self.write(groups[c.content_hash])

        for c in heads:
            if c.raw_item_id in valid:
                continue
            if not retried:
                # Never given its retry. Leave it uncached for the next run.
                self.report.deferred += len(groups[c.content_hash])
                continue
            # Twice invalid: remember the verdict so no later run asks again.
            self.conn.execute(
                _INSERT_CACHE,
                {
                    "content_hash": c.content_hash,
                    "mv": self.mv,
                    "extraction": None,
                    "embedding": None,
                },
            )
            members = groups[c.content_hash]
            self.report.rejected += len(members)
            self.report.rejected_ids.extend(m.raw_item_id for m in members)
        self.on_batch()

    async def run(self, limit: int | None) -> NormalizeReport:
        pending: dict[str, list[Candidate]] = {}
        page_hits: list[Candidate] = []
        try:
            for candidate in _candidates(self.conn, self.mv, self.window):
                if limit is not None and self.report.considered >= limit:
                    break
                self.report.considered += 1
                if candidate.content_hash in pending:
                    pending[candidate.content_hash].append(candidate)
                    continue
                cached = self.conn.execute(
                    _SELECT_CACHED, {"mv": self.mv, "content_hash": candidate.content_hash}
                ).scalar()
                if cached is False:
                    # Rejected earlier in this run under another raw item.
                    self.report.rejected += 1
                    self.report.rejected_ids.append(candidate.raw_item_id)
                    continue
                if cached is True:
                    page_hits.append(candidate)
                    self.report.cache_hits += 1
                    if len(page_hits) >= PAGE_SIZE:
                        self.write(page_hits)
                        page_hits = []
                        self.on_batch()
                    continue
                pending[candidate.content_hash] = [candidate]
                if len(pending) >= BATCH_SIZE:
                    await self.resolve(pending)
                    pending = {}
            if page_hits:
                self.write(page_hits)
                page_hits = []
                self.on_batch()
            if pending:
                await self.resolve(pending)
        except BudgetExhaustedError as exc:
            # Whatever was resolved is cached and written; the rest waits for
            # the next run. Not an error: a capped run still yields an episode.
            log.warning("normalize: %s; stopping early", exc)
            self.report.budget_exhausted = True
            if page_hits:
                self.write(page_hits)
            self.on_batch()
        return self.report


async def normalize(
    conn: Connection,
    client: LLMClient,
    *,
    config: NormalizeConfig,
    budget: TokenBudget,
    limit: int | None = None,
    on_batch: Callable[[], None] | None = None,
    window: tuple[dt.datetime, dt.datetime] | None = None,
    reserve: int = 0,
    can_spend: Callable[[], bool] | None = None,
) -> NormalizeReport:
    """Normalize up to ``limit`` raw items, newest publication first.

    With ``window`` (the episode's, from :func:`earbrief.script.window`), every
    item inside it comes before any item outside it. ``reserve`` tokens of the
    budget are left unspent for the stages after this one, and the stage stops
    as soon as ``can_spend`` returns False.

    Opens no transaction of its own (the caller owns it). ``on_batch`` runs
    after each batch is written, and the command passes ``conn.commit``.
    """
    return await _Run(conn, client, config, budget, on_batch, window, reserve, can_spend).run(limit)


# ── Offline responder (LLM_PROVIDER=fake) ──────────────────────────────────

_CAPITALIZED = re.compile(r"\b(?:[A-Z][\w'\u2019-]+)(?:\s+[A-Z][\w'\u2019-]+)*")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def offline_reply(request: LLMRequest) -> str:
    """A schema-valid answer built from the input alone. Deterministic.

    It exists so ``python -m earbrief.normalize`` can run end to end before any
    provider account exists. Its summaries are the item's own first sentences
    and its entities are capitalized runs from the title, so nobody will mistake
    its output for a model's.
    """
    entries = []
    for item in prompt_items(request):
        title = item["title"] or "Untitled"
        sentences = _SENTENCE.split(item["body"]) if item["body"] else []
        summary = " ".join(sentences[:2]) or title
        names = list(dict.fromkeys(_CAPITALIZED.findall(title)))[:3]
        entries.append(
            {
                "raw_item_id": item["raw_item_id"],
                "title": title,
                "summary": summary[:1000],
                "topics": ["general"],
                "entities": [{"name": n, "type": "other"} for n in names],
                "event_type": "news",
                "claim_type": "reported_fact",
                "cites_source": None,
                "importance": 3,
            }
        )
    return json.dumps({"items": entries})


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


def _summary(report: NormalizeReport, budget: TokenBudget) -> str:
    lines = [
        f"considered {report.considered}, wrote {report.written} items "
        f"({report.cache_hits} from cache), rejected {report.rejected}, "
        f"deferred {report.deferred}",
        f"{report.completions} completions, {report.embed_calls} embedding calls, "
        f"{budget.used} of {budget.limit} tokens",
    ]
    if report.budget_exhausted:
        lines.append("stopped early: token cap reached")
    return "\n".join(lines)


async def _main(limit: int | None) -> int:
    try:
        client = client_from_env(RESPONDERS)
    except ProviderNotConfiguredError as exc:
        print(exc, file=sys.stderr)
        return 2
    budget = TokenBudget.from_env()
    try:
        with _connect() as conn:
            report = await normalize(
                conn,
                client,
                config=NormalizeConfig.from_env(),
                budget=budget,
                limit=limit,
                on_batch=conn.commit,
            )
            conn.commit()
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        return 1
    print(_summary(report, budget))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m earbrief.normalize",
        description="Normalize raw_items into items (stage 2). Needs LLM_PROVIDER.",
    )
    parser.add_argument("--limit", type=int, default=None, help="at most this many raw items")
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    return anyio.run(_main, args.limit)


if __name__ == "__main__":
    sys.exit(main())
