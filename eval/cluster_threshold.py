"""Tune the clustering threshold from a blind, labelled sample (EAR-44, decision 0023).

    uv run python -m eval.cluster_threshold sample --snapshot-url URL --from 2026-11-22 \\
        --to 2026-12-10 --per-bin 18 --seed 44
    uv run python -m eval.cluster_threshold metrics
    uv run python -m eval.cluster_threshold recluster --snapshot-url URL --from 2026-11-24 \\
        --to 2026-12-10 --old 0.82 --new 0.92

The contract is ``docs/specs/cluster-threshold-eval.md``. In short:

- ``sample`` draws a seeded, binned sample of cross-origin item pairs (the only merges that change
  ``independent_source_count``) from a restore of production, and writes the committed
  ``pairs.csv`` and ``population.json`` plus a git-ignored labelling worksheet that shows no
  similarity and no bin, so the labellers cannot anchor on the score.
- ``metrics`` (no database) turns the labelled ``pairs.csv`` into precision and recall per
  threshold, each bin weighted by its population, and :func:`choose_threshold` applies Peter's
  rule: the lowest threshold with precision at least 0.95, or the next one up when it is close.
- ``recluster`` replays the greedy stage in memory (:func:`cluster_in_memory`, proved equal to
  :func:`earbrief.cluster.cluster` in the tests) at two thresholds and reports aggregates.

**The snapshot is read-only and only this module reads it.** Every command that touches it takes
``--snapshot-url`` and nothing else (no default, no environment fallback), refuses a database whose
name does not end ``_snapshot`` (exit 2, before any engine exists), and opens read-only
transactions. Private items (a listener's, or from an email source) are never sampled (decision
0004) but are re-clustered, as production does, because only aggregates leave that.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import random
import sys
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, OperationalError
from sqlalchemy.pool import NullPool

from earbrief.cluster import (
    Member,
    canonical,
    independent_source_count,
    publisher_aliases,
)
from earbrief.script import window

DEFAULT_DIR = Path("eval/cluster_pairs")
DEFAULT_WORKSHEET = Path("var/eval/cluster_worksheet.md")

#: Bins of the sample: 0.02 wide from 0.70 to 0.92, labelled by the lower edge.
BIN_WIDTH = 0.02
BIN_LOW = 0.70
BIN_COUNT = 11
BINS = tuple(f"{BIN_LOW + BIN_WIDTH * k:.2f}" for k in range(BIN_COUNT))
#: Candidate thresholds are the bin edges 0.70 ... 0.90.
THRESHOLDS = tuple(round(BIN_LOW + BIN_WIDTH * k, 2) for k in range(BIN_COUNT))
PAIR_WINDOW = dt.timedelta(hours=48)

#: The rule for the threshold (PLAN.md, "Ninth run"; decision 0023).
PRECISION_TARGET = 0.95
CLEAR_PRECISION = 0.97
LOWER_PRECISION_WARNING = 0.93
MIN_BIN_PAIRS = 15
_EPS = 1e-9

LABELS = ("same", "different")
PAIR_FIELDS = [
    *("pair_id", "item_a", "item_b", "outlet_a", "outlet_b", "headline_a", "headline_b"),
    *("similarity", "bin", "label"),
]


class UsageError(Exception):
    """A bad invocation; the command exits 2."""


# ── The snapshot guard ─────────────────────────────────────────────────────


def require_snapshot_url(url: str) -> str:
    """The URL, if its database name ends ``_snapshot``; else :class:`UsageError`.

    Checked before any engine is created, so a mistyped URL (the loop's own database, or
    production's) never gets a connection.
    """
    try:
        name = make_url(url).database
    except ArgumentError as exc:
        raise UsageError(f"--snapshot-url is not a database URL: {exc}") from None
    if not name or not name.endswith("_snapshot"):
        raise UsageError("--snapshot-url must name a database whose name ends in _snapshot")
    return url


@contextmanager
def snapshot_connection(url: str) -> Iterator[Connection]:
    """A read-only connection to the snapshot (spec: both the session and the transaction)."""
    engine = create_engine(
        require_snapshot_url(url),
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"options": "-c default_transaction_read_only=on"},
    )
    try:
        with engine.begin() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            yield conn
    finally:
        engine.dispose()


# ── Pairs and bins ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Pair:
    pair_id: str
    item_a: int
    item_b: int
    outlet_a: str
    outlet_b: str
    headline_a: str
    headline_b: str
    similarity: float
    bin: str
    label: str = ""

    def row(self) -> dict[str, str | int]:
        return {
            "pair_id": self.pair_id,
            "item_a": self.item_a,
            "item_b": self.item_b,
            "outlet_a": self.outlet_a,
            "outlet_b": self.outlet_b,
            "headline_a": self.headline_a,
            "headline_b": self.headline_b,
            "similarity": f"{self.similarity:.4f}",
            "bin": self.bin,
            "label": self.label,
        }


@dataclass(frozen=True)
class Candidate:
    """A cross-origin pair before it is given an id."""

    item_a: int
    item_b: int
    outlet_a: str
    outlet_b: str
    headline_a: str
    headline_b: str
    similarity: float
    bin: str


def bin_of(similarity: float) -> str | None:
    """The bin label a similarity falls in, or None outside [0.70, 0.92).

    The product is rounded first so a similarity a float's width below an edge lands on the edge.
    """
    k = math.floor(round(similarity * 50, 6)) - round(BIN_LOW * 50)
    return BINS[k] if 0 <= k < BIN_COUNT else None


def utc_midnight(day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, dt.time(), dt.UTC)


_SEEN_AT = "COALESCE(r{n}.published_at, r{n}.fetched_at)"

# Both items are public (no listener, not an email source) and seen in the range; the 48 hour test
# is on the two ``seen_at`` values. Similarity is computed by pgvector, not here, and the bounds
# are a hair wider than the bins so :func:`bin_of` makes the final call at the edges.
_CANDIDATE_PAIRS = text(f"""
    SELECT a.id AS item_a, b.id AS item_b,
           sa.name AS source_a, sb.name AS source_b,
           a.cites_source AS cites_a, b.cites_source AS cites_b,
           a.title AS title_a, b.title AS title_b,
           1 - (a.embedding <=> b.embedding) AS similarity
    FROM items a
    JOIN raw_items r1 ON r1.id = a.raw_item_id
    JOIN sources sa ON sa.id = r1.source_id
    JOIN items b ON b.id > a.id
    JOIN raw_items r2 ON r2.id = b.raw_item_id
    JOIN sources sb ON sb.id = r2.source_id
    WHERE r1.listener_id IS NULL AND sa.kind <> 'email'
      AND r2.listener_id IS NULL AND sb.kind <> 'email'
      AND {_SEEN_AT.format(n=1)} >= :start AND {_SEEN_AT.format(n=1)} < :end
      AND {_SEEN_AT.format(n=2)} >= :start AND {_SEEN_AT.format(n=2)} < :end
      AND abs(extract(epoch FROM {_SEEN_AT.format(n=1)} - {_SEEN_AT.format(n=2)})) < :seconds
      AND 1 - (a.embedding <=> b.embedding) >= :low
      AND 1 - (a.embedding <=> b.embedding) < :high
""")


def candidate_pairs(conn: Connection, start: dt.date, end: dt.date) -> list[Candidate]:
    """Every cross-origin pair of public items seen in [start, end), under 48 hours apart,
    with similarity in [0.70, 0.92).

    Cross-origin is as :func:`earbrief.cluster.independent_source_count` counts it: the pair would
    add an independent source if merged. A credit and a feed of one publisher count once.
    """
    aliases = publisher_aliases(conn)
    rows = conn.execute(
        _CANDIDATE_PAIRS,
        {
            "start": utc_midnight(start),
            "end": utc_midnight(end),
            "seconds": PAIR_WINDOW.total_seconds(),
            "low": BIN_LOW - 0.001,
            "high": BIN_LOW + BIN_WIDTH * BIN_COUNT + 0.001,
        },
    ).mappings()
    found: list[Candidate] = []
    for row in rows:
        label = bin_of(row["similarity"])
        if label is None:
            continue
        pair = [
            _member(row["item_a"], row["source_a"], row["cites_a"]),
            _member(row["item_b"], row["source_b"], row["cites_b"]),
        ]
        if independent_source_count(pair, aliases) < 2:
            continue
        found.append(
            Candidate(
                row["item_a"], row["item_b"], row["source_a"], row["source_b"],
                row["title_a"], row["title_b"], float(row["similarity"]), label,
            )
        )  # fmt: skip
    return found


def _member(item_id: int, source: str, cites: str | None) -> Member:
    return Member(item_id, source, Decimal(0), 0, cites, dt.datetime(2000, 1, 1, tzinfo=dt.UTC))


def population(candidates: Sequence[Candidate]) -> dict[str, int]:
    counts = dict.fromkeys(BINS, 0)
    for c in candidates:
        counts[c.bin] += 1
    return counts


def draw_sample(
    candidates: Sequence[Candidate], per_bin: int, seed: int
) -> tuple[list[Pair], list[str]]:
    """``per_bin`` pairs from each bin, seeded; a short bin gives all it has (named in the notes).

    Candidates are sorted by ``(item_a, item_b)`` before the draw, so the same data and seed give
    the same sample whatever order the database returned them in.
    """
    rng = random.Random(seed)
    pairs: list[Pair] = []
    notes: list[str] = []
    for label in BINS:
        pool = sorted((c for c in candidates if c.bin == label), key=lambda c: (c.item_a, c.item_b))
        if len(pool) < per_bin:
            notes.append(f"bin {label}: {len(pool)} candidates, fewer than {per_bin}; took all")
            chosen = pool
        else:
            chosen = sorted(rng.sample(pool, per_bin), key=lambda c: (c.item_a, c.item_b))
        for c in chosen:
            pairs.append(
                Pair(
                    f"p{len(pairs) + 1:03d}", c.item_a, c.item_b, c.outlet_a, c.outlet_b,
                    c.headline_a, c.headline_b, c.similarity, c.bin,
                )
            )  # fmt: skip
    return pairs, notes


# ── Files ──────────────────────────────────────────────────────────────────


def write_pairs(path: Path, pairs: Sequence[Pair]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=PAIR_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(p.row() for p in pairs)


def read_pairs(path: Path) -> list[Pair]:
    with path.open(newline="", encoding="utf-8") as fh:
        return [
            Pair(
                row["pair_id"], int(row["item_a"]), int(row["item_b"]), row["outlet_a"],
                row["outlet_b"], row["headline_a"], row["headline_b"], float(row["similarity"]),
                row["bin"], row["label"].strip(),
            )
            for row in csv.DictReader(fh)
        ]  # fmt: skip


@dataclass(frozen=True)
class ItemDetail:
    outlet: str
    seen_on: dt.date
    headline: str
    summary: str


_DETAILS = text(f"""
    SELECT i.id, s.name AS outlet, {_SEEN_AT.format(n="")} AS seen_at, i.title AS headline,
           i.summary
    FROM items i
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
    WHERE i.id = ANY(:ids)
""")


def load_details(conn: Connection, pairs: Sequence[Pair]) -> dict[int, ItemDetail]:
    ids = sorted({i for p in pairs for i in (p.item_a, p.item_b)})
    rows = conn.execute(_DETAILS, {"ids": ids}).mappings()
    return {
        r["id"]: ItemDetail(r["outlet"], r["seen_at"].date(), r["headline"], r["summary"] or "")
        for r in rows
    }


def render_worksheet(pairs: Sequence[Pair], details: Mapping[int, ItemDetail], seed: int) -> str:
    """One section per pair in a seeded shuffled order, with nothing that reveals the score.

    No similarity, no bin: labelling is blind to them (decision 0023). The order is shuffled so
    position does not reveal them either.
    """
    order = list(pairs)
    random.Random(seed).shuffle(order)
    out = [
        "# Labelling worksheet",
        "",
        "Label each pair `same` or `different` in your own `pair_id,label` file. `same`: both",
        "items report the same specific real-world event, so one outlet corroborates the other.",
        "`different`: anything else, including a follow-up with a new development.",
        "",
    ]
    for p in order:
        out.append(f"## {p.pair_id}")
        out.append("")
        for tag, item_id in (("A", p.item_a), ("B", p.item_b)):
            d = details[item_id]
            out.append(f"**{tag}** {d.outlet}, {d.seen_on.isoformat()}")
            out.append(f"Headline: {d.headline}")
            out.append(f"Summary: {d.summary}")
            out.append("")
    return "\n".join(out)


def population_doc(
    start: dt.date, end: dt.date, seed: int, per_bin: int, alembic: str, counts: Mapping[str, int]
) -> dict[str, object]:
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "seed": seed,
        "per_bin": per_bin,
        "alembic_version": alembic,
        "population": dict(counts),
    }


# ── Metrics ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class BinStats:
    bin: str
    population: int
    sampled: int
    same: int
    different: int


@dataclass(frozen=True)
class ThresholdRow:
    t: float
    n: int
    false_merges: int
    precision: float | None  # weighted by each bin's population
    precision_unweighted: float | None
    recall: float | None  # weighted
    bin_n: int  # labelled pairs in the bin whose lower edge is t


@dataclass(frozen=True)
class Choice:
    lowest: float | None
    close: bool
    recommended: float
    reasons: tuple[str, ...]


def check_labels(pairs: Sequence[Pair]) -> None:
    bad = [p.pair_id for p in pairs if p.label not in LABELS]
    if bad:
        shown = ", ".join(bad[:5]) + (" ..." if len(bad) > 5 else "")
        raise UsageError(
            f"{len(bad)} pairs have no label or one that is not same/different: {shown}"
        )


def bin_stats(pairs: Sequence[Pair], counts: Mapping[str, int]) -> list[BinStats]:
    return [
        BinStats(
            b,
            counts.get(b, 0),
            sum(1 for p in pairs if p.bin == b),
            sum(1 for p in pairs if p.bin == b and p.label == "same"),
            sum(1 for p in pairs if p.bin == b and p.label == "different"),
        )
        for b in BINS
    ]


def _weighted_same(stats: Sequence[BinStats], at_or_above: float) -> tuple[float, float]:
    """(population-weighted same pairs, population) over sampled bins at or above ``t``."""
    same = total = 0.0
    for s in stats:
        if float(s.bin) >= at_or_above - _EPS and s.sampled:
            same += s.population * s.same / s.sampled
            total += s.population
    return same, total


def threshold_rows(pairs: Sequence[Pair], counts: Mapping[str, int]) -> list[ThresholdRow]:
    """Precision (weighted and not) and weighted recall at each candidate threshold.

    A pair is above ``t`` when its bin's lower edge is, which is the same as its similarity
    being (bins are 0.02 wide and ``t`` is an edge). Pairs above 0.92 are not sampled and assumed
    to merge under every candidate, so P(t) is a lower bound on precision over all pairs.
    """
    stats = bin_stats(pairs, counts)
    all_same, _ = _weighted_same(stats, BIN_LOW)
    rows = []
    for t in THRESHOLDS:
        above = [p for p in pairs if float(p.bin) >= t - _EPS]
        same, total = _weighted_same(stats, t)
        n_same = sum(1 for p in above if p.label == "same")
        rows.append(
            ThresholdRow(
                t=t,
                n=len(above),
                false_merges=len(above) - n_same,
                precision=same / total if total else None,
                precision_unweighted=n_same / len(above) if above else None,
                recall=same / all_same if all_same else None,
                bin_n=next(s.sampled for s in stats if abs(float(s.bin) - t) < _EPS),
            )
        )
    return rows


def choose_threshold(rows: Sequence[ThresholdRow]) -> Choice:
    """The lowest threshold with precision >= 0.95, moved up one step when the choice is close.

    Close: precision there under 0.97, or the next lower threshold already at 0.93 or more, or
    fewer than 15 labelled pairs in the bin at the threshold. A false merge counts an outlet as
    corroborating an event it did not report, which is worse than a missed merge, so a close
    call goes to the higher threshold (PLAN.md, "Ninth run").
    """
    by_t = {round(r.t, 2): r for r in rows}
    reaching = [
        r for r in sorted(rows, key=lambda r: r.t)
        if r.precision is not None and r.precision >= PRECISION_TARGET - _EPS
    ]  # fmt: skip
    ceiling = round(BIN_LOW + BIN_WIDTH * BIN_COUNT, 2)
    if not reaching:
        return Choice(
            None, True, ceiling,
            (f"no threshold reaches precision {PRECISION_TARGET}; recommending {ceiling:.2f}",),
        )  # fmt: skip
    best = reaching[0]
    assert best.precision is not None
    reasons: list[str] = []
    if best.precision < CLEAR_PRECISION:
        reasons.append(
            f"precision at {best.t:.2f} is {best.precision:.3f}, under {CLEAR_PRECISION}"
        )
    lower = by_t.get(round(best.t - BIN_WIDTH, 2))
    if (
        lower is not None
        and lower.precision is not None
        and (lower.precision >= LOWER_PRECISION_WARNING - _EPS)
    ):
        reasons.append(
            f"precision at {lower.t:.2f} is {lower.precision:.3f}, "
            f"{LOWER_PRECISION_WARNING} or more"
        )
    if best.bin_n < MIN_BIN_PAIRS:
        reasons.append(
            f"only {best.bin_n} labelled pairs in the {best.t:.2f} bin, under {MIN_BIN_PAIRS}"
        )
    close = bool(reasons)
    recommended = round(best.t + BIN_WIDTH, 2) if close else best.t
    if not close:
        reasons.append(f"precision at {best.t:.2f} is {best.precision:.3f}; the choice is clear")
    return Choice(best.t, close, recommended, tuple(reasons))


def _fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def render_metrics(rows: Sequence[ThresholdRow], stats: Sequence[BinStats], choice: Choice) -> str:
    out = [
        "# Clustering threshold metrics",
        "",
        "Pairs above 0.92 are not sampled and are assumed to merge under every candidate, so",
        "weighted precision is a lower bound on precision over all pairs at or above t.",
        "",
        "| t | n | false merges | P weighted | P unweighted | R weighted |",
        "|---|---|---|---|---|---|",
    ]
    out += [
        f"| {r.t:.2f} | {r.n} | {r.false_merges} | {_fmt(r.precision)} | "
        f"{_fmt(r.precision_unweighted)} | {_fmt(r.recall)} |"
        for r in rows
    ]
    out += ["", "| bin | population | sampled | same | different |", "|---|---|---|---|---|"]
    out += [f"| {s.bin} | {s.population} | {s.sampled} | {s.same} | {s.different} |" for s in stats]
    out += ["", "## Choice", ""]
    if choice.lowest is None:
        out.append("No threshold reaches the precision target.")
    else:
        out.append(
            f"Lowest threshold with weighted precision >= {PRECISION_TARGET}: {choice.lowest:.2f}."
        )
    out.append(f"Close: {'yes' if choice.close else 'no'}.")
    out += [f"- {reason}" for reason in choice.reasons]
    out += ["", f"Recommended threshold: {choice.recommended:.2f}", ""]
    return "\n".join(out)


# ── Re-clustering in memory ────────────────────────────────────────────────


@dataclass(frozen=True)
class SimItem:
    item_id: int
    seen_at: dt.datetime
    member: Member


@dataclass
class Simulation:
    #: story id -> its members, in the order they joined.
    stories: dict[int, list[Member]] = field(default_factory=dict)
    story_of: dict[int, int] = field(default_factory=dict)

    def partition(self) -> set[frozenset[int]]:
        return {frozenset(m.item_id for m in members) for members in self.stories.values()}

    def counts(self, aliases: Mapping[str, str] | None = None) -> list[int]:
        return sorted(independent_source_count(m, aliases) for m in self.stories.values())


def cluster_in_memory(
    days: Sequence[dt.date],
    items: Sequence[SimItem],
    similarity: Callable[[int, int], float],
    threshold: float,
) -> Simulation:
    """:func:`earbrief.cluster.cluster` run once per day in order, without a database.

    Each day's window is :func:`earbrief.script.window`. That day's unclustered items, oldest
    first by ``(seen_at, id)``, join the most similar story whose ``last_seen_at`` is in the window
    (lowest story id breaks a tie) if the similarity to the story's canonical item is at or above
    ``threshold``, else start a story. Items clustered on an earlier day stay put. Parent linking is
    not simulated.
    """
    sim = Simulation()
    seen_at = {i.item_id: i.seen_at for i in items}
    last_seen: dict[int, dt.datetime] = {}
    canon: dict[int, int] = {}
    ordered = sorted(items, key=lambda i: (i.seen_at, i.item_id))
    next_story = 1
    for day in days:
        start, end = window(day)
        todo = [i for i in ordered if start <= i.seen_at < end and i.item_id not in sim.story_of]
        for item in todo:
            best_id, best_sim = None, 0.0
            for story_id in sim.stories:  # ascending ids: the first of a tie stays
                if not start <= last_seen[story_id] < end:
                    continue
                s = similarity(canon[story_id], item.item_id)
                if best_id is None or s > best_sim:
                    best_id, best_sim = story_id, s
            if best_id is not None and best_sim >= threshold:
                story_id = best_id
            else:
                story_id = next_story
                next_story += 1
                sim.stories[story_id] = []
            sim.stories[story_id].append(item.member)
            sim.story_of[item.item_id] = story_id
            members = sim.stories[story_id]
            canon[story_id] = canonical(members).item_id
            last_seen[story_id] = max(seen_at[m.item_id] for m in members)
    return sim


_SIM_ITEMS = text(f"""
    SELECT i.id AS item_id, s.name AS source, s.trust_score AS trust,
           length(i.summary) AS summary_length, i.cites_source,
           {_SEEN_AT.format(n="")} AS seen_at
    FROM items i
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
    WHERE {_SEEN_AT.format(n="")} >= :start AND {_SEEN_AT.format(n="")} < :end
""")

_WINDOW_SIMILARITIES = text(f"""
    SELECT a.id AS a, b.id AS b, 1 - (a.embedding <=> b.embedding) AS similarity
    FROM items a
    JOIN raw_items r1 ON r1.id = a.raw_item_id
    JOIN items b ON b.id > a.id
    JOIN raw_items r2 ON r2.id = b.raw_item_id
    WHERE {_SEEN_AT.format(n=1)} >= :start AND {_SEEN_AT.format(n=1)} < :end
      AND {_SEEN_AT.format(n=2)} >= :start AND {_SEEN_AT.format(n=2)} < :end
      AND 1 - (a.embedding <=> b.embedding) >= :floor
""")

_PAIR_SIMILARITY = text("""
    SELECT 1 - (a.embedding <=> b.embedding) FROM items a, items b WHERE a.id = :a AND b.id = :b
""")


def load_sim_items(conn: Connection, start: dt.datetime, end: dt.datetime) -> list[SimItem]:
    rows = conn.execute(_SIM_ITEMS, {"start": start, "end": end}).mappings()
    return [SimItem(r["item_id"], r["seen_at"], Member(**r)) for r in rows]


class Similarities:
    """Item-to-item similarities from pgvector SELECTs, keyed by ``(min_id, max_id)``.

    A window is prefetched for pairs at or above ``floor`` (the lower threshold being compared):
    a pair of that window's items that is absent is below it, so it cannot join under either
    threshold. A story's canonical item can be older than the window, so a pair outside every
    prefetched window is fetched on demand.
    """

    def __init__(self, conn: Connection, floor: float) -> None:
        self._conn = conn
        self._floor = floor
        self._values: dict[tuple[int, int], float] = {}
        self._windows: list[set[int]] = []

    def prefetch(self, start: dt.datetime, end: dt.datetime, ids: Collection[int]) -> None:
        rows = self._conn.execute(
            _WINDOW_SIMILARITIES, {"start": start, "end": end, "floor": self._floor}
        )
        for a, b, s in rows:
            self._values[(a, b)] = float(s)
        self._windows.append(set(ids))

    def __call__(self, a: int, b: int) -> float:
        key = (min(a, b), max(a, b))
        if key in self._values:
            return self._values[key]
        if any(a in w and b in w for w in self._windows):
            return 0.0
        value = self._conn.execute(_PAIR_SIMILARITY, {"a": key[0], "b": key[1]}).scalar()
        self._values[key] = 0.0 if value is None else float(value)
        return self._values[key]


def simulate_range(
    conn: Connection, days: Sequence[dt.date], thresholds: Sequence[float]
) -> tuple[dict[float, Simulation], dict[str, str]]:
    """Run :func:`cluster_in_memory` at each threshold over ``days``; read-only SELECTs only."""
    first, last = window(days[0])[0], window(days[-1])[1]
    items = load_sim_items(conn, first, last)
    sims = Similarities(conn, min(thresholds))
    for day in days:
        start, end = window(day)
        sims.prefetch(start, end, [i.item_id for i in items if start <= i.seen_at < end])
    results = {t: cluster_in_memory(days, items, sims, t) for t in thresholds}
    return results, publisher_aliases(conn)


@dataclass(frozen=True)
class Aggregates:
    stories: int
    multi_source: int
    mean_sources: float
    same_together: int | None
    different_together: int | None


def aggregates(
    sim: Simulation, aliases: Mapping[str, str], labelled: Sequence[Pair] | None
) -> Aggregates:
    counts = sim.counts(aliases)
    in_range = [p for p in labelled or () if p.item_a in sim.story_of and p.item_b in sim.story_of]

    def together(label: str) -> int:
        return sum(
            1
            for p in in_range
            if p.label == label and sim.story_of[p.item_a] == sim.story_of[p.item_b]
        )

    return Aggregates(
        len(counts),
        sum(1 for c in counts if c >= 2),
        sum(counts) / len(counts) if counts else 0.0,
        together("same") if labelled else None,
        together("different") if labelled else None,
    )


def render_recluster(
    start: dt.date, end: dt.date, old: float, new: float, a_old: Aggregates, a_new: Aggregates
) -> str:
    def cell(v: int | float | None) -> str:
        return "n/a" if v is None else (f"{v:.2f}" if isinstance(v, float) else str(v))

    out = [
        "# Re-clustering in memory",
        "",
        f"Episode dates {start} to {end} (exclusive), greedy stage only, "
        "parent links not simulated.",
        "",
        f"| | old ({old:.2f}) | new ({new:.2f}) |",
        "|---|---|---|",
        f"| stories | {a_old.stories} | {a_new.stories} |",
        f"| multi-source stories (count >= 2) | {a_old.multi_source} | {a_new.multi_source} |",
        f"| mean source count | {a_old.mean_sources:.2f} | {a_new.mean_sources:.2f} |",
        "| `same` pairs in one story | "
        f"{cell(a_old.same_together)} | {cell(a_new.same_together)} |",
        "| `different` pairs in one story | "
        f"{cell(a_old.different_together)} | {cell(a_new.different_together)} |",
        "",
    ]
    if a_old.same_together is not None and a_new.same_together is not None:
        assert a_old.different_together is not None and a_new.different_together is not None
        d_same = a_new.same_together - a_old.same_together
        d_diff = a_new.different_together - a_old.different_together
        verb = "lowering" if new < old else "raising"
        out.append(
            f"Moving {old:.2f} to {new:.2f} ({verb} the threshold) changes co-clustered `same` "
            f"pairs by {d_same:+d} and co-clustered `different` pairs by {d_diff:+d}; "
            f"multi-source stories by {a_new.multi_source - a_old.multi_source:+d}."
        )
        out.append("")
    return "\n".join(out)


# ── Commands ───────────────────────────────────────────────────────────────


def cmd_sample(args: argparse.Namespace) -> int:
    with snapshot_connection(args.snapshot_url) as conn:
        alembic = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        candidates = candidate_pairs(conn, args.start, args.end)
        pairs, notes = draw_sample(candidates, args.per_bin, args.seed)
        details = load_details(conn, pairs)
    counts = population(candidates)
    write_pairs(args.dir / "pairs.csv", pairs)
    (args.dir / "population.json").write_text(
        json.dumps(
            population_doc(args.start, args.end, args.seed, args.per_bin, alembic, counts),
            indent=2,
        )
        + "\n"
    )
    args.worksheet.parent.mkdir(parents=True, exist_ok=True)
    args.worksheet.write_text(render_worksheet(pairs, details, args.seed), encoding="utf-8")
    for note in notes:
        print(note)
    print(f"{len(candidates)} candidate pairs, {len(pairs)} sampled")
    print("population per bin: " + " ".join(f"{b}:{n}" for b, n in counts.items()))
    return 0


def cmd_metrics(args: argparse.Namespace) -> int:
    pairs = read_pairs(args.dir / "pairs.csv")
    check_labels(pairs)
    counts = json.loads((args.dir / "population.json").read_text())["population"]
    rows = threshold_rows(pairs, counts)
    report = render_metrics(rows, bin_stats(pairs, counts), choose_threshold(rows))
    (args.dir / "metrics.md").write_text(report, encoding="utf-8")
    print(report)
    return 0


def cmd_recluster(args: argparse.Namespace) -> int:
    if args.end <= args.start:
        raise UsageError("--to must be after --from")
    days = [args.start + dt.timedelta(days=n) for n in range((args.end - args.start).days)]
    path = args.dir / "pairs.csv"
    pairs = read_pairs(path) if path.exists() else []
    labelled = [p for p in pairs if p.label in LABELS] or None
    with snapshot_connection(args.snapshot_url) as conn:
        sims, aliases = simulate_range(conn, days, [args.old, args.new])
    report = render_recluster(
        args.start, args.end, args.old, args.new,
        aggregates(sims[args.old], aliases, labelled),
        aggregates(sims[args.new], aliases, labelled),
    )  # fmt: skip
    (args.dir / "recluster.md").write_text(report, encoding="utf-8")
    print(report)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m eval.cluster_threshold",
        description="Tune the clustering threshold from a labelled sample (EAR-44).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser, *, snapshot: bool) -> None:
        if snapshot:
            p.add_argument("--snapshot-url", required=True, help="database name ends _snapshot")
        p.add_argument("--dir", type=Path, default=DEFAULT_DIR, help=argparse.SUPPRESS)

    def day(p: argparse.ArgumentParser, name: str, dest: str) -> None:
        p.add_argument(name, dest=dest, type=dt.date.fromisoformat, required=True)

    sample = sub.add_parser("sample", help="draw the sample and write the worksheet")
    common(sample, snapshot=True)
    day(sample, "--from", "start")
    day(sample, "--to", "end")
    sample.add_argument("--per-bin", type=int, required=True)
    sample.add_argument("--seed", type=int, required=True)
    sample.add_argument("--worksheet", type=Path, default=DEFAULT_WORKSHEET, help=argparse.SUPPRESS)
    sample.set_defaults(run=cmd_sample)

    metrics = sub.add_parser("metrics", help="precision, recall and the recommended threshold")
    common(metrics, snapshot=False)
    metrics.set_defaults(run=cmd_metrics)

    recluster = sub.add_parser("recluster", help="re-cluster in memory at two thresholds")
    common(recluster, snapshot=True)
    day(recluster, "--from", "start")
    day(recluster, "--to", "end")
    recluster.add_argument("--old", type=float, required=True)
    recluster.add_argument("--new", type=float, required=True)
    recluster.set_defaults(run=cmd_recluster)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return int(args.run(args))
    except UsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OperationalError as exc:
        print(f"cannot reach the snapshot: {type(exc.orig).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
