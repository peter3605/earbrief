"""Measure what one morning run costs and how long it takes, from ``pipeline_runs`` (EAR-47).

    uv run python -m eval.run_costs --snapshot-url \\
        postgresql+psycopg://earbrief:earbrief@localhost:5433/earbrief_snapshot

Prints a Markdown report of aggregates only: days covered, runs and distinct listeners per day
(counts, never ids), and median, p90 and max of run time per stage and in total, and of tokens,
TTS characters and cost per run. Shared stages (ingest, normalize, cluster) are separated from the
per-listener ones (rank, script, tts, publish and the steps before the pipeline) by ``stage_ms``.
Cost, tokens and characters are one total per run, so they split only by whether the run built the
day's shared stories, and the report says so.

The snapshot is read-only and reached only through the guard in :mod:`eval.cluster_threshold`
(``--snapshot-url`` is required, no environment fallback, the database name must end
``_snapshot``). No row, id, email or per-run date leaves this module.
"""

from __future__ import annotations

import argparse
import datetime as dt
import math
import statistics
import sys
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from earbrief.worker.pipeline import SHARED_STAGES
from eval.cluster_threshold import UsageError, snapshot_connection


@dataclass(frozen=True)
class RunRow:
    """One ``pipeline_runs`` row, reduced to what the aggregation needs."""

    listener_id: int
    episode_date: dt.date
    outcome: str
    total_ms: int | None  # None: the run has no finished_at
    stage_ms: dict[str, int]
    tokens: int
    tts_characters: int
    cost_cents: float

    @property
    def built_shared(self) -> bool:
        return any(stage in SHARED_STAGES for stage in self.stage_ms)

    @property
    def has_stages(self) -> bool:
        """False for a first-episode job row, which records no stages at all."""
        return bool(self.stage_ms)

    @property
    def shared_ms(self) -> int:
        return sum(ms for stage, ms in self.stage_ms.items() if stage in SHARED_STAGES)

    @property
    def listener_ms(self) -> int:
        return sum(ms for stage, ms in self.stage_ms.items() if stage not in SHARED_STAGES)


@dataclass(frozen=True)
class Spread:
    """Median, 90th percentile and maximum of a list of numbers."""

    n: int
    median: float
    p90: float
    max: float


def spread(values: Iterable[float]) -> Spread | None:
    xs = sorted(values)
    if not xs:
        return None
    rank = 0.9 * (len(xs) - 1)  # linear interpolation between closest ranks
    lo, hi = math.floor(rank), math.ceil(rank)
    p90 = xs[lo] + (xs[hi] - xs[lo]) * (rank - lo)
    return Spread(len(xs), statistics.median(xs), p90, xs[-1])


@dataclass
class Aggregates:
    days: int = 0
    runs: int = 0
    outcomes: dict[str, int] = field(default_factory=dict)
    runs_per_day: Spread | None = None
    listeners_per_day: Spread | None = None
    days_with_two_listeners: int = 0
    stage_ms: dict[str, Spread] = field(default_factory=dict)
    total_ms: Spread | None = None
    shared_ms: Spread | None = None
    listener_ms: Spread | None = None
    tokens: Spread | None = None
    tts_characters: Spread | None = None
    cost_cents: Spread | None = None
    #: Runs that built the day's shared stories, and runs that did not.
    built_shared: int = 0
    reused_shared: int = 0
    cost_built_shared: Spread | None = None
    cost_reused_shared: Spread | None = None
    #: Runs with no stage timings (first-episode jobs) and runs with no finished_at.
    no_stages: int = 0
    unfinished: int = 0


def aggregate(rows: Sequence[RunRow]) -> Aggregates:
    """The pure aggregation: counts per day, then spreads per stage and in total."""
    out = Aggregates(runs=len(rows))
    by_day: dict[dt.date, list[RunRow]] = defaultdict(list)
    stages: dict[str, list[int]] = defaultdict(list)
    for row in rows:
        by_day[row.episode_date].append(row)
        out.outcomes[row.outcome] = out.outcomes.get(row.outcome, 0) + 1
        for stage, ms in row.stage_ms.items():
            stages[stage].append(ms)
    out.days = len(by_day)
    out.runs_per_day = spread(len(day) for day in by_day.values())
    listeners = [len({r.listener_id for r in day}) for day in by_day.values()]
    out.listeners_per_day = spread(listeners)
    out.days_with_two_listeners = sum(1 for n in listeners if n >= 2)
    out.stage_ms = {stage: s for stage, xs in stages.items() if (s := spread(xs))}
    out.unfinished = sum(1 for r in rows if r.total_ms is None)
    out.no_stages = sum(1 for r in rows if not r.has_stages)
    out.total_ms = spread(r.total_ms for r in rows if r.total_ms is not None)
    out.shared_ms = spread(r.shared_ms for r in rows if r.built_shared)
    out.listener_ms = spread(r.listener_ms for r in rows if r.has_stages)
    out.tokens = spread(r.tokens for r in rows)
    out.tts_characters = spread(r.tts_characters for r in rows)
    out.cost_cents = spread(r.cost_cents for r in rows)
    built = [r for r in rows if r.built_shared]
    reused = [r for r in rows if r.has_stages and not r.built_shared]
    out.built_shared, out.reused_shared = len(built), len(reused)
    out.cost_built_shared = spread(r.cost_cents for r in built)
    out.cost_reused_shared = spread(r.cost_cents for r in reused)
    return out


# ── The report ─────────────────────────────────────────────────────────────


def _s(ms: float) -> str:
    return f"{ms / 1000:.1f}"


def _time_row(label: str, s: Spread | None) -> str:
    if s is None:
        return f"| {label} | 0 | | | |"
    return f"| {label} | {s.n} | {_s(s.median)} | {_s(s.p90)} | {_s(s.max)} |"


def _num_row(label: str, s: Spread | None, fmt: str) -> str:
    if s is None:
        return f"| {label} | | | |"
    return f"| {label} | {s.median:{fmt}} | {s.p90:{fmt}} | {s.max:{fmt}} |"


def render(agg: Aggregates) -> str:
    """The Markdown report. Aggregates only."""
    if agg.runs == 0:
        return "No pipeline_runs rows in the snapshot.\n"
    rpd, lpd = agg.runs_per_day, agg.listeners_per_day
    assert rpd is not None and lpd is not None
    outcomes = ", ".join(f"{n} {name}" for name, n in sorted(agg.outcomes.items()))
    lines = [
        "# Run costs and times",
        "",
        f"- Days covered: {agg.days}; runs: {agg.runs} ({outcomes}).",
        f"- Runs per day: median {rpd.median:g}, max {rpd.max:g}.",
        f"- Distinct listeners per day: median {lpd.median:g}, max {lpd.max:g}; "
        f"days with two or more: {agg.days_with_two_listeners}.",
        "",
        "## Run time, seconds",
        "",
        "| Stage | Runs | Median | p90 | Max |",
        "|---|---|---|---|---|",
    ]
    ordered = sorted(agg.stage_ms.items(), key=lambda kv: (kv[0] not in SHARED_STAGES, kv[0]))
    for stage, s in ordered:
        kind = "shared" if stage in SHARED_STAGES else "per listener"
        lines.append(_time_row(f"{stage} ({kind})", s))
    lines += [
        _time_row("shared stages, summed (runs that built them)", agg.shared_ms),
        _time_row("per-listener stages, summed", agg.listener_ms),
        _time_row("whole run, start to finish", agg.total_ms),
        "",
        "## Usage and cost per run",
        "",
        "| Measure | Median | p90 | Max |",
        "|---|---|---|---|",
        _num_row("tokens", agg.tokens, ",.0f"),
        _num_row("TTS characters", agg.tts_characters, ",.0f"),
        _num_row("cost, cents", agg.cost_cents, ".2f"),
        "",
        "## What cannot be separated",
        "",
        "- Tokens, TTS characters and cost are one total per run, not per stage. "
        "They split only by whether the run built the day's shared stories:",
        f"  - runs that built them: {agg.built_shared}" + _cost_suffix(agg.cost_built_shared) + ".",
        f"  - runs that reused them: {agg.reused_shared}"
        + _cost_suffix(agg.cost_reused_shared)
        + ".",
    ]
    if agg.reused_shared == 0:
        lines.append(
            "- With one listener every run built the shared stories, so the shared and "
            "per-listener cost cannot be told apart: no run reused another's."
        )
    if agg.no_stages:
        lines.append(
            f"- {agg.no_stages} run(s) recorded no stage times (first-episode jobs); they are "
            "counted in neither group above and are left out of the stage and summed times."
        )
    if agg.unfinished:
        lines.append(
            f"- {agg.unfinished} run(s) have no finish time; they are left out of the "
            "whole-run time."
        )
    lines += [
        "- The time between stages (waiting, concurrency) is in the whole-run time only.",
    ]
    return "\n".join(lines) + "\n"


def _cost_suffix(s: Spread | None) -> str:
    return "" if s is None else f", median {s.median:.2f} cents, max {s.max:.2f}"


# ── The snapshot ───────────────────────────────────────────────────────────

_QUERY = text("""
    SELECT listener_id, episode_date, outcome, stage_ms, tokens, tts_characters,
           cost_cents::float AS cost_cents,
           (extract(epoch FROM finished_at - started_at) * 1000)::bigint AS total_ms
    FROM pipeline_runs
""")


def load_rows(url: str) -> list[RunRow]:
    with snapshot_connection(url) as conn:
        found: list[Any] = list(conn.execute(_QUERY).mappings())
    return [
        RunRow(
            listener_id=r["listener_id"],
            episode_date=r["episode_date"],
            outcome=r["outcome"],
            total_ms=None if r["total_ms"] is None else int(r["total_ms"]),
            stage_ms={k: int(v) for k, v in (r["stage_ms"] or {}).items()},
            tokens=int(r["tokens"] or 0),
            tts_characters=int(r["tts_characters"] or 0),
            cost_cents=float(r["cost_cents"] or 0),
        )
        for r in found
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m eval.run_costs",
        description="Aggregate pipeline_runs on the snapshot (EAR-47).",
    )
    parser.add_argument("--snapshot-url", required=True, help="database name ends _snapshot")
    args = parser.parse_args(argv)
    try:
        print(render(aggregate(load_rows(args.snapshot_url))), end="")
    except UsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OperationalError as exc:
        print(f"cannot reach the snapshot: {type(exc.orig).__name__}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
