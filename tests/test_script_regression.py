"""Script regression: write scripts for a frozen story set, then check invariants.

Every check below runs in two modes, on each payload in ``tests/fixtures/frozen/``:

- **replay** (the default suite, and CI): the model replies recorded for that
  payload in ``tests/fixtures/frozen/replies/`` are fed back through
  :func:`earbrief.script.compose` by :class:`ReplayLLMClient`. Validation,
  grounding, the regeneration and the judge's parsing all run for real; only the
  provider is replaced. It is free and deterministic, and CI never calls a paid
  model.
- **live** (``pytest -m script_regression``, local only): the same checks
  against the live provider. It costs a few cents and is not deterministic. Run
  it before changing the script or judge prompt, the voice guide, grounding or a
  model. The default run leaves it out (``pyproject.toml`` deselects the marker).

Recorded replies go stale whenever what is sent changes: the script or judge
prompt, the voice guide, the payloads, ``SCRIPT_LENGTH_S``, or grounding (its
reasons go into the regeneration prompt). Each recorded call is keyed by a hash
of its system prompt and prompt, so a stale recording fails replay naming the
call that has no reply instead of quietly passing. Re-record with the live run::

    set -a; source .env; set +a
    EARBRIEF_RECORD_REPLIES=1 uv run pytest -m script_regression

which rewrites ``replies/<payload>.json`` with whatever ``compose`` asked and
got back (reply text and token counts only; no key, no request ids). Commit the
new files with the change that made them necessary.

``scripts/record-replies.sh --missing-only`` (``EARBRIEF_RECORD_REPLIES=missing``)
re-records only what the old recording cannot answer: a call matching the
recorded entry at the same position (task, model, prompt hash) is answered from
it, and the rest go live, so a judge prompt change does not re-draw the script
model's replies. Unused entries are dropped. It prints, per payload, how many
calls were replayed and how many went live.

Each payload is a day's stories as the script stage sends them, so this
exercises :func:`earbrief.script.compose` (the script call, validation,
grounding, the one regeneration and the judge) without a database. Selection is
not under test here: the payload is the selection.

The checks are invariants of what would air, never wording:

- **grounding**: every aired segment passes :func:`earbrief.grounding.violations`
  again (numbers, entities, credits, attribution, speculation and length), and
  at least two thirds of the payload's stories kept their segment;
- **budget**: each segment reads within the per-segment budget, the open and
  sign-off stay short, and the stories add up to at least the floor's worth;
- **attribution**: a single-source story names its outlet, a story with a
  ``cites_source`` credits that outlet, and analysis or opinion is attributed;
- **no speculation**: a hedge ("could signal", "likely", "is expected to")
  appears only in a story whose own entry is tentative or an argument
  (:func:`earbrief.grounding.speculation`), and the open and sign-off add none;
- **no prompt talk**: nothing on air mentions "the entry" or the payload;
- **judge**: the aired script's judge score is at least 3.5 (in replay, the
  recorded judge reply's score);
- **the open** (EAR-43): the model's own open meets the code check (the date, every
  section, a last sentence naming the first) and compose did not fall back to the
  template, so a prompt change that makes the model fail the check shows up here
  rather than in production as a flat template every morning;
- **no label of its own**: no segment begins with its section's label ("In sports:",
  "In sports,"), because code speaks it;
- **the lead** (EAR-43): the first segment says why the story matters, not only what
  happened. This is a simple check, not the judge: the segment must contain a
  why-it-matters marker (:data:`WHY_IT_MATTERS`). Which story leads is checked in
  test_rank, not here.

Each frozen story carries ``section``, the label code would add, as the candidate
query assigns it from the source's first topic.

The live run needs ``LLM_PROVIDER`` (not ``fake``: offline replies pass by
construction), its key, ``SCRIPT_MODEL`` and ``JUDGE_MODEL``. Asking for the
marker without them fails rather than skips, so it cannot report green having
checked nothing.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import anyio
import pytest

from earbrief import opening
from earbrief.grounding import (
    MAX_BUDGET_SECONDS,
    MIN_BUDGET_SECONDS,
    credited_names,
    credits_outlet,
    hedges,
    names_outlet,
    speculation,
    spoken_seconds,
    tentative,
    violations,
)
from earbrief.guards import SpendConfig
from earbrief.judge import THRESHOLD, JudgeConfig, Verdict
from earbrief.llm import (
    Completion,
    Embeddings,
    LLMClient,
    LLMRequest,
    ProviderNotConfiguredError,
    TokenBudget,
    client_from_env,
)
from earbrief.script import (
    DEFAULT_VOICE_PATH,
    RESPONDERS,
    Draft,
    Pick,
    ScriptConfig,
    ScriptReport,
    compose,
)

#: The live checks. Replay and the fixture checks run in the default suite.
live_check = pytest.mark.script_regression

FROZEN = Path(__file__).resolve().parent / "fixtures" / "frozen"
PAYLOADS = sorted(FROZEN.glob("*.json"))
REPLIES = FROZEN / "replies"
#: Set to 1 on a live run to rewrite ``REPLIES`` from what the provider said.
RECORD_ENV = "EARBRIEF_RECORD_REPLIES"
RERECORD = (
    f"re-record with {RECORD_ENV}=1 pytest -m script_regression (see this module's docstring)"
)
#: The share of a payload's stories that must keep their segment. The stage
#: drops a segment that fails grounding twice rather than fail the episode, and
#: grounding favours false rejections (a nationality the entry only implies,
#: "American" in a story about a Chinese spy plot, stays rejected), so a drop
#: is not a failure; losing more than a third of a fixed story set is a
#: regression in the prompt, the model or grounding. Raised from 1/2 by EAR-B22,
#: once tech-and-politics aired at least 5 of 6 on three live runs in a row.
MIN_AIRED_SHARE = 2 / 3
#: The token cap when ``LLM_TOKEN_CAP`` is unset, for the whole session. A
#: payload takes about 5-10 thousand tokens on a cheap model.
DEFAULT_TOKEN_CAP = 150_000

#: Words about the prompt rather than the news. None of them belongs on air.
PROMPT_TALK = re.compile(
    r"\b(?:the|its|this|that) (?:story's )?(?:entry|payload)\b|\bstory_id\b|\bclaim_type\b",
    re.IGNORECASE,
)
#: A segment about analysis or opinion has to say whose it is, with one of these.
ATTRIBUTION_MARKERS = re.compile(
    r"\b(analys[ie]s|analyst|opinion|view|argu\w*|believ\w*|contend\w*|says|said|"
    r"according to|suggest\w*|think\w*|thinks|reflect\w*|recall\w*|remember\w*|"
    r"writes|wrote|stated?|claims?|in (?:his|her|their) (?:view|words))\b",
    re.IGNORECASE,
)


#: A sentence beyond the facts: the lead says why the story matters to the listener. A
#: marker list is a floor, not a judge of quality; the judge scores the whole script.
WHY_IT_MATTERS = re.compile(
    r"\b(matters?|means?|meaning|important|significan\w*|affects?|impacts?|because|"
    r"stakes?|implications?|consequences?|why|"
    r"for (?:you|listeners|anyone|people|those)|if you)\b",
    re.IGNORECASE,
)


# ── Payloads ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Payload:
    name: str
    episode_date: dt.date
    picks: list[Pick]
    yesterday: list[str]

    def picks_aired(self, draft: Draft) -> list[Pick]:
        """The picks whose segment aired, in the draft's order."""
        by_id = {pick.story_id: pick for pick in self.picks}
        return [by_id[segment.story_id] for segment in draft.segments]


def load(path: Path) -> Payload:
    document = json.loads(path.read_text(encoding="utf-8"))
    episode_date = dt.date.fromisoformat(document["episode_date"])
    seen = dt.datetime.combine(episode_date, dt.time(6), dt.UTC)
    picks = [
        Pick(
            story_id=story["story_id"],
            claim_type=story["claim_type"],
            independent_source_count=story["independent_source_count"],
            # Ranking fields: the payload is already the selection.
            max_trust=Decimal("0.8"),
            parent_story_id=None,
            last_seen_at=seen,
            last_aired_on=None,
            importance=3,
            embedding=[],
            topics=[],
            entities=story["entities"],
            title=story["title"],
            summary=story["summary"],
            cites_source=story["cites_source"],
            source=story["source"],
            section=story["section"],
        )
        for story in document["stories"]
    ]
    return Payload(path.stem, episode_date, picks, list(document.get("yesterday", [])))


# ── The live run ───────────────────────────────────────────────────────────


@dataclass
class Run:
    payload: Payload
    draft: Draft
    verdict: Verdict | None
    report: ScriptReport
    tokens: int

    def segments(self) -> Iterator[tuple[Pick, str, int]]:
        by_id = {pick.story_id: pick for pick in self.payload.picks}
        for segment in self.draft.segments:
            yield by_id[segment.story_id], segment.text, segment.est_seconds


def min_aired(sent: int) -> int:
    return math.ceil(sent * MIN_AIRED_SHARE)


def _required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        pytest.fail(f"{name} is not set; the script regression run needs it", pytrace=False)
    return value


@pytest.fixture(scope="session")
def live() -> tuple[LLMClient, ScriptConfig]:
    provider = _required_env("LLM_PROVIDER").lower()
    if provider == "fake":
        pytest.fail(
            "LLM_PROVIDER=fake writes grounded scripts by construction; "
            "the regression run needs a live provider",
            pytrace=False,
        )
    try:
        client = client_from_env(RESPONDERS)
    except ProviderNotConfiguredError as exc:
        pytest.fail(str(exc), pytrace=False)
    config = ScriptConfig.from_env()
    config = ScriptConfig(
        model=_required_env("SCRIPT_MODEL"),
        length_budget_s=config.length_budget_s,
        voice_path=config.voice_path,
        judge=JudgeConfig(model=_required_env("JUDGE_MODEL"), threshold=THRESHOLD),
    )
    return client, config


@pytest.fixture(scope="session")
def budget() -> TokenBudget:
    """One budget for the whole session, so the cap bounds the run, not a payload."""
    return TokenBudget(limit=int(os.environ.get("LLM_TOKEN_CAP") or DEFAULT_TOKEN_CAP))


@pytest.fixture(scope="session")
def spend() -> SpendConfig:
    return SpendConfig.from_env()


# ── Record and replay ──────────────────────────────────────────────────────


class MissingReplyError(AssertionError):
    """Replay asked for a reply the recording does not have."""


def prompt_key(request: LLMRequest) -> str:
    """What identifies a call: its task and everything the model reads."""
    text = "\x00".join((request.task, request.system or "", request.prompt))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def replies_path(payload: Payload) -> Path:
    return REPLIES / f"{payload.name}.json"


class RecordingLLMClient:
    """Pass every call to the live client and keep what came back."""

    def __init__(self, inner: LLMClient) -> None:
        self.inner = inner
        self.calls: list[dict[str, Any]] = []

    async def complete(self, request: LLMRequest) -> Completion:
        completion = await self.inner.complete(request)
        self.calls.append(
            {
                "task": request.task,
                "model": request.model,
                "prompt_sha256": prompt_key(request),
                "input_tokens": completion.input_tokens,
                "output_tokens": completion.output_tokens,
                "text": completion.text,
            }
        )
        return completion

    async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings:
        raise AssertionError("the script stage does not embed")

    def save(self, payload: Payload, config: ScriptConfig) -> Path:
        assert config.judge is not None
        path = replies_path(payload)
        path.parent.mkdir(parents=True, exist_ok=True)
        document = {
            "payload": f"{payload.name}.json",
            "recorded_on": dt.date.today().isoformat(),
            "script_model": config.model,
            "judge_model": config.judge.model,
            "length_budget_s": config.length_budget_s,
            "calls": self.calls,
        }
        path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", "utf-8")
        return path


class MissingOnlyLLMClient(RecordingLLMClient):
    """Re-record only the calls the base recording cannot answer (EAR-B33).

    ``base`` is the existing recording's calls, read before anything is written. A cursor
    starts at its first entry and moves on by one per call. A call whose task, model and
    prompt hash equal the entry at the cursor is answered from that entry, verbatim, and never
    reaches the live client; any other call, or a call past the end, goes live. A call never
    looks for a match elsewhere: order is part of the match, as in replay, so once the calls
    drift apart every later one goes live. ``calls`` is what was actually made, in order, so
    entries never used are dropped from the saved file.
    """

    def __init__(self, inner: LLMClient, base: Sequence[dict[str, Any]]) -> None:
        super().__init__(inner)
        self.base = list(base)
        self.cursor = 0
        self.replayed = 0
        self.live = 0

    async def complete(self, request: LLMRequest) -> Completion:
        entry = self.base[self.cursor] if self.cursor < len(self.base) else None
        self.cursor += 1
        if (
            entry is not None
            and entry["task"] == request.task
            and entry["model"] == request.model
            and entry["prompt_sha256"] == prompt_key(request)
        ):
            self.replayed += 1
            self.calls.append(dict(entry))
            return Completion(
                entry["text"],
                input_tokens=entry["input_tokens"],
                output_tokens=entry["output_tokens"],
            )
        self.live += 1
        return await super().complete(request)

    def summary(self, payload: Payload) -> str:
        return (
            f"[script_regression] missing-only {payload.name}: "
            f"{self.replayed} replayed, {self.live} live"
        )


def load_base_calls(path: Path) -> list[dict[str, Any]]:
    """The calls in the existing recording; none when there is no file."""
    if not path.exists():
        return []
    return list(json.loads(path.read_text(encoding="utf-8"))["calls"])


def recorder_for(
    client: LLMClient, payload: Payload, mode: str | None
) -> RecordingLLMClient | None:
    """The recording client for ``EARBRIEF_RECORD_REPLIES`` = ``mode``; none when unset."""
    if mode == "1":
        return RecordingLLMClient(client)
    if mode == "missing":
        return MissingOnlyLLMClient(client, load_base_calls(replies_path(payload)))
    return None


class ReplayLLMClient:
    """Answer each call with the recorded reply to the same prompt, in order.

    A call whose prompt was not recorded at that point, a call past the end of
    the recording, or a recording left partly unused all fail, naming the call:
    replay never invents a reply.
    """

    def __init__(self, path: Path) -> None:
        if not path.exists():
            raise MissingReplyError(f"no recorded replies at {path}; {RERECORD}")
        self.path = path
        self.document = json.loads(path.read_text(encoding="utf-8"))
        self.calls: list[dict[str, Any]] = self.document["calls"]
        self.made = 0

    async def complete(self, request: LLMRequest) -> Completion:
        n = self.made
        self.made += 1
        where = f"{self.path.name} call #{n + 1} ({request.task})"
        if n >= len(self.calls):
            raise MissingReplyError(
                f"{where}: compose made more calls than the {len(self.calls)} recorded; {RERECORD}"
            )
        recorded = self.calls[n]
        if recorded["task"] != request.task or recorded["prompt_sha256"] != prompt_key(request):
            raise MissingReplyError(
                f"{where}: no reply recorded for this prompt (recorded call #{n + 1} is "
                f"{recorded['task']} with a different prompt, so the prompt, voice guide, "
                f"payload or grounding changed since {self.document['recorded_on']}); {RERECORD}"
            )
        return Completion(
            recorded["text"],
            input_tokens=recorded["input_tokens"],
            output_tokens=recorded["output_tokens"],
        )

    async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings:
        raise AssertionError("the script stage does not embed")

    def config(self) -> ScriptConfig:
        """The config the replies were recorded under, so the prompts match."""
        defaults = ScriptConfig.from_env()
        return ScriptConfig(
            model=self.document["script_model"],
            length_budget_s=self.document["length_budget_s"],
            voice_path=DEFAULT_VOICE_PATH,
            ranking_path=defaults.ranking_path,
            judge=JudgeConfig(model=self.document["judge_model"], threshold=THRESHOLD),
        )

    def check_used_up(self) -> None:
        if self.made != len(self.calls):
            raise MissingReplyError(
                f"{self.path.name}: compose made {self.made} calls but {len(self.calls)} "
                f"were recorded; {RERECORD}"
            )


# ── One script per payload, live or replayed ───────────────────────────────


def _compose(
    client: LLMClient, config: ScriptConfig, budget: TokenBudget, payload: Payload
) -> tuple[Draft, Verdict | None, ScriptReport]:
    report = ScriptReport()

    async def go() -> tuple[Draft, Verdict | None]:
        return await compose(
            client,
            config,
            budget,
            episode_date=payload.episode_date,
            picks=payload.picks,
            yesterday=payload.yesterday,
            report=report,
        )

    draft, verdict = anyio.run(go)
    return draft, verdict, report


def _live_run(request: pytest.FixtureRequest, path: Path) -> Run:
    client, config = request.getfixturevalue("live")
    budget: TokenBudget = request.getfixturevalue("budget")
    spend: SpendConfig = request.getfixturevalue("spend")
    spent = spend.cents(tokens=budget.used)
    if spent >= spend.cap_cents:
        pytest.fail(
            f"spend cap reached before {path.stem}: "
            f"{spent:.1f} of {spend.cap_cents} cents ({budget.used} tokens)",
            pytrace=False,
        )
    payload = load(path)
    recorder = recorder_for(client, payload, os.environ.get(RECORD_ENV))
    before = budget.used
    draft, verdict, report = _compose(recorder or client, config, budget, payload)
    result = Run(payload, draft, verdict, report, budget.used - before)
    print(_summary(result, budget, spend))
    if recorder is not None:
        if isinstance(recorder, MissingOnlyLLMClient):
            print(recorder.summary(payload))
        print(
            f"[script_regression] recorded {len(recorder.calls)} replies to "
            f"{recorder.save(payload, config)}"
        )
    return result


def _replayed_run(path: Path) -> Run:
    payload = load(path)
    client = ReplayLLMClient(replies_path(payload))
    budget = TokenBudget(limit=DEFAULT_TOKEN_CAP)
    draft, verdict, report = _compose(client, client.config(), budget, payload)
    client.check_used_up()
    return Run(payload, draft, verdict, report, budget.used)


RUNS = [
    *(pytest.param(("live", p), marks=live_check, id=f"live-{p.stem}") for p in PAYLOADS),
    *(pytest.param(("replay", p), id=f"replay-{p.stem}") for p in PAYLOADS),
]


@pytest.fixture(scope="module", params=RUNS)
def run(request: pytest.FixtureRequest) -> Run:
    """One script for one payload, shared by every check on it."""
    mode, path = request.param
    return _live_run(request, path) if mode == "live" else _replayed_run(path)


def _summary(run: Run, budget: TokenBudget, spend: SpendConfig) -> str:
    score = "none" if run.verdict is None else f"{run.verdict.score:.1f} {dict(run.verdict.scores)}"
    seconds = sum(est for _, _, est in run.segments())
    return (
        f"\n[script_regression] {run.payload.name}: "
        f"{len(run.draft.segments)}/{len(run.payload.picks)} segments, {seconds}s, "
        f"judge {score}, "
        f"grounding {run.report.grounding_rejected}/{run.report.grounding_checked} rejected, "
        f"{run.report.completions} script + {run.report.judge_calls} judge calls"
        f"{', rewrite aired' if run.report.judge_rewrite_kept else ''}, "
        f"{run.tokens} tokens; session {budget.used}/{budget.limit} tokens, "
        f"~{spend.cents(tokens=budget.used):.1f} of {spend.cap_cents} cents"
    )


# ── Invariants ─────────────────────────────────────────────────────────────


def test_every_aired_segment_is_grounded(run: Run) -> None:
    for pick, text, est in run.segments():
        assert violations(text, est, pick) == [], f"story {pick.story_id}: {text}"
    aired, sent = len(run.draft.segments), len(run.payload.picks)
    assert aired >= min_aired(sent), f"only {aired} of {sent} stories kept their segment"
    assert [s.story_id for s in run.draft.segments] == sorted(
        (s.story_id for s in run.draft.segments),
        key=[p.story_id for p in run.payload.picks].index,
    ), "segments are out of running order"


def test_segments_read_within_budget(run: Run) -> None:
    for pick, text, est in run.segments():
        # Grounding's own reading of the words: a word or two under
        # MIN_BUDGET_WORDS still rounds to the floor in seconds.
        reads = spoken_seconds(text)
        assert MIN_BUDGET_SECONDS <= reads <= MAX_BUDGET_SECONDS, (
            f"story {pick.story_id} reads {reads}s ({len(text.split())} words)"
        )
        assert MIN_BUDGET_SECONDS <= est <= MAX_BUDGET_SECONDS
    # The open and sign-off are about fifteen and ten seconds: short, not a segment.
    assert spoken_seconds(run.draft.open) <= 30, run.draft.open
    assert spoken_seconds(run.draft.signoff) <= 20, run.draft.signoff
    total = sum(est for _, _, est in run.segments())
    floor = MIN_BUDGET_SECONDS * min_aired(len(run.payload.picks))
    assert total >= floor, f"stories read {total}s in all, under {floor}s"


def credits(text: str, outlet: str) -> bool:
    """Whether ``text`` names ``outlet``, alone or in a credit ("CNBC Top News is reporting")."""
    return names_outlet(text, outlet) or any(
        credits_outlet(name, outlet) for name in credited_names(text)
    )


def test_attribution_follows_the_payload(run: Run) -> None:
    for pick, text, _ in run.segments():
        outlets = [pick.source, *([pick.cites_source] if pick.cites_source else [])]
        if pick.needs_attribution:
            assert any(credits(text, o) for o in outlets), (
                f"story {pick.story_id} is single-source but names none of {outlets}: {text}"
            )
        if pick.cites_source:
            assert credits(text, pick.cites_source), (
                f"story {pick.story_id} does not credit {pick.cites_source}: {text}"
            )
        if pick.claim_type in {"analysis", "opinion"}:
            assert ATTRIBUTION_MARKERS.search(text), (
                f"story {pick.story_id} is {pick.claim_type} stated without attribution: {text}"
            )


def test_no_speculation_beyond_the_payload(run: Run) -> None:
    for pick, text, _ in run.segments():
        found = speculation(text, pick)
        assert not found, f"story {pick.story_id} speculates ({found}): {text}"
    # The open and sign-off are not grounded, so they are held to the stricter
    # rule: no hedge unless some story in the payload is tentative.
    if not any(tentative(p) for p in run.payload.picks):
        for part in (run.draft.open, run.draft.signoff):
            assert not hedges(part), f"speculates ({hedges(part)}): {part}"


def test_nothing_on_air_talks_about_the_prompt(run: Run) -> None:
    parts = [run.draft.open, *(text for _, text, _ in run.segments()), run.draft.signoff]
    for part in parts:
        assert not PROMPT_TALK.search(part), f"talks about its input: {part}"


def test_judge_scores_the_aired_script_at_least_the_threshold(run: Run) -> None:
    assert run.verdict is not None, "the judge returned no verdict"
    assert run.verdict.score >= THRESHOLD, f"{run.verdict.score}: {run.verdict.notes}"


def test_the_open_meets_the_code_check_without_the_template(run: Run) -> None:
    sections = opening.distinct(pick.section for pick in run.payload.picks_aired(run.draft))
    assert not run.report.open_template, f"the model's open failed the check: {run.draft.open}"
    assert opening.check(run.draft.open, run.payload.episode_date, sections) is None, run.draft.open


def test_no_segment_begins_with_a_section_label_of_its_own(run: Run) -> None:
    for pick, text, _ in run.segments():
        label = re.compile(rf"^\s*in {re.escape(pick.section)}\b", re.IGNORECASE)
        assert not label.match(text), f"story {pick.story_id} restates its section: {text}"


def test_the_lead_segment_says_why_it_matters(run: Run) -> None:
    first_pick, text, _ = next(iter(run.segments()))
    facts = f"{first_pick.title}. {first_pick.summary}"
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    beyond = [s for s in sentences if s not in facts and WHY_IT_MATTERS.search(s)]
    assert beyond, f"the lead (story {first_pick.story_id}) has no why-it-matters sentence: {text}"


# ── The fixtures themselves (no provider) ──────────────────────────────────


def _stories() -> list[dict[str, Any]]:
    return [s for path in PAYLOADS for s in json.loads(path.read_text())["stories"]]


def test_frozen_payloads_cover_what_the_checks_check() -> None:
    """The set must keep exercising each attribution rule, or a check goes vacuous."""
    stories = _stories()
    assert len(PAYLOADS) >= 3
    assert any(s["cites_source"] and s["cites_source"] != s["source"] for s in stories)
    assert any(s["independent_source_count"] > 1 for s in stories)
    assert all(s["section"] for s in stories)
    assert {"analysis", "opinion"} <= {s["claim_type"] for s in stories}
    assert any(re.search(r"\d", s["summary"]) for s in stories)
    for path in PAYLOADS:
        payload = load(path)
        assert payload.picks, path.name
        assert len({p.story_id for p in payload.picks}) == len(payload.picks), path.name


def test_replay_fails_naming_a_call_it_has_no_reply_for(tmp_path: Path) -> None:
    """A stale recording must fail replay, never answer a prompt it did not see."""
    payload = load(PAYLOADS[0])
    recorded = json.loads(replies_path(payload).read_text(encoding="utf-8"))
    recorded["calls"][0]["prompt_sha256"] = "0" * 64
    stale = tmp_path / replies_path(payload).name
    stale.write_text(json.dumps(recorded), encoding="utf-8")
    client = ReplayLLMClient(stale)
    with pytest.raises(MissingReplyError, match=r"call #1 \(script\).*re-record"):
        _compose(client, client.config(), TokenBudget(limit=DEFAULT_TOKEN_CAP), payload)

    with pytest.raises(MissingReplyError, match="no recorded replies"):
        ReplayLLMClient(tmp_path / "missing.json")
