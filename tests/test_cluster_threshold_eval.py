"""The clustering-threshold eval (EAR-44a, docs/specs/cluster-threshold-eval.md).

Nothing here touches the production snapshot: the commands run against the rolled-back test
database through a stand-in for ``snapshot_connection``.

- **The guard** — a database name not ending ``_snapshot`` exits 2 before any engine exists; the
  engine is read-only and hides parameters.
- **Candidate pairs** — different origins only (a credit and a feed of one publisher count once),
  the 48 hour limit, private items out, bin edges.
- **Sampling and files** — deterministic for a seed, a short bin gives all it has, the worksheet is
  blind to similarity and bin, ``pairs.csv`` has no summary, labels start empty.
- **Metrics** — weighted against unweighted precision, recall, and every branch of
  ``choose_threshold``.
- **In-memory clustering** — the same partition and counts as ``earbrief.cluster.cluster``.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import math
import random
import re
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Connection, text

import eval.cluster_threshold as ct
from conftest import NewSource
from earbrief.cluster import DEFAULT_THRESHOLD, ClusterConfig, Member, cluster, publisher_aliases
from earbrief.llm import EMBEDDING_DIMS
from test_cluster import DAY, NOON, add_item, stories, vector

SNAPSHOT = "postgresql+psycopg://u:p@localhost:5433/earbrief_snapshot"
START, END = dt.date(2026, 11, 7), dt.date(2026, 11, 12)


def pair_vectors(axis: int, similarity: float) -> tuple[str, str]:
    return vector(axis, 0.0), vector(axis, math.acos(similarity))


@pytest.fixture
def use_conn(conn: Connection, monkeypatch: pytest.MonkeyPatch) -> Connection:
    """Make the commands read the rolled-back test database instead of a snapshot."""

    @contextmanager
    def fake(url: str) -> Iterator[Connection]:
        ct.require_snapshot_url(url)
        yield conn

    monkeypatch.setattr(ct, "snapshot_connection", fake)
    return conn


def pair_ids(found: list[ct.Candidate]) -> set[tuple[int, int]]:
    return {(c.item_a, c.item_b) for c in found}


# ── The guard ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", ["earbrief_loop", "earbrief", "earbrief_snapshot_old", ""])
def test_a_url_not_ending_snapshot_exits_2_without_an_engine(
    name: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_engine(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("an engine was created")

    monkeypatch.setattr(ct, "create_engine", no_engine)
    url = f"postgresql+psycopg://u:secret@localhost:5433/{name}"
    for command in (
        ["sample", "--from", "2026-11-22", "--to", "2026-12-10", "--per-bin", "1", "--seed", "1"],
        ["recluster", "--from", "2026-11-24", "--to", "2026-12-10", "--old", ".8", "--new", ".9"],
    ):
        assert ct.main([command[0], "--snapshot-url", url, *command[1:]]) == 2
    assert "secret" not in capsys.readouterr().err


def test_a_snapshot_url_is_required_with_no_environment_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", SNAPSHOT)
    with pytest.raises(SystemExit) as exc:
        ct.main(["sample", "--from", "2026-11-22", "--to", "2026-12-10"])
    assert exc.value.code == 2


def test_the_snapshot_engine_is_read_only_and_hides_parameters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def capture(url: str, **kwargs: Any) -> None:
        seen.update(kwargs)
        raise RuntimeError("stop")

    monkeypatch.setattr(ct, "create_engine", capture)
    with pytest.raises(RuntimeError), ct.snapshot_connection(SNAPSHOT):
        pass
    assert seen["hide_parameters"] is True
    assert seen["connect_args"] == {"options": "-c default_transaction_read_only=on"}


# ── Bins ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("similarity", "expected"),
    [
        (0.6999, None),
        (0.70, "0.70"),
        (0.7199999999, "0.72"),  # a float's width below an edge is on the edge
        (0.7199, "0.70"),
        (0.72, "0.72"),
        (0.8, "0.80"),
        (0.9199, "0.90"),
        (0.92, None),
        (0.99, None),
    ],
)
def test_bin_edges(similarity: float, expected: str | None) -> None:
    assert ct.bin_of(similarity) == expected


def test_there_are_eleven_bins_and_thresholds() -> None:
    assert ct.BINS[0] == "0.70"
    assert ct.BINS[-1] == "0.90"
    assert len(ct.BINS) == 11
    assert tuple(float(b) for b in ct.BINS) == ct.THRESHOLDS


# ── Candidate pairs on the test database ───────────────────────────────────


def make_publisher(conn: Connection, name: str, publisher: str) -> None:
    conn.execute(
        text("UPDATE sources SET publisher = :p WHERE name = :n"), {"p": publisher, "n": name}
    )


def test_candidate_pairs_are_cross_origin_public_items_within_48_hours(
    conn: Connection, new_source: NewSource
) -> None:
    reuters, bbc = new_source("Reuters"), new_source("BBC")
    nfl, nba, npr = new_source("ESPN NFL"), new_source("ESPN NBA"), new_source("NPR")
    newsletter = new_source("Capital Briefing", kind="email", source_class="newsletter", url=None)
    make_publisher(conn, "ESPN NFL", "ESPN")
    make_publisher(conn, "ESPN NBA", "ESPN")
    hour = dt.timedelta(hours=1)

    # 1. Two outlets, similarity 0.81: a candidate.
    a, b = pair_vectors(0, 0.81)
    ok_a = add_item(conn, reuters, a)
    ok_b = add_item(conn, bbc, b, at=NOON + hour)
    # 2. Two feeds of one publisher: one origin, not a candidate.
    a, b = pair_vectors(1, 0.78)
    add_item(conn, nfl, a)
    add_item(conn, nba, b)
    # 3. A credit naming that publisher against its feed: one origin.
    a, b = pair_vectors(2, 0.78)
    add_item(conn, nfl, a)
    add_item(conn, npr, b, cites_source="ESPN")
    # 4. 47 hours apart is in, 49 is out.
    a, b = pair_vectors(3, 0.86)
    far_a = add_item(conn, reuters, a)
    near_b = add_item(conn, bbc, b, at=NOON + 47 * hour)
    a, b = pair_vectors(4, 0.86)
    add_item(conn, reuters, a)
    add_item(conn, bbc, b, at=NOON + 49 * hour)
    # 5. A private item (a listener's) and an email source never pair.
    a, b = pair_vectors(5, 0.75)
    private = add_item(conn, reuters, a)
    add_item(conn, bbc, b)
    conn.execute(
        text(
            "UPDATE raw_items SET listener_id = 1 "
            "WHERE id = (SELECT raw_item_id FROM items WHERE id = :i)"
        ),
        {"i": private},
    )
    a, b = pair_vectors(6, 0.75)
    add_item(conn, newsletter, a)
    add_item(conn, bbc, b)
    # 6. Outside [0.70, 0.92).
    for axis, s in ((7, 0.65), (8, 0.95)):
        a, b = pair_vectors(axis, s)
        add_item(conn, reuters, a)
        add_item(conn, bbc, b)
    # 7. Seen outside the range.
    a, b = pair_vectors(9, 0.8)
    add_item(conn, reuters, a, at=NOON - dt.timedelta(days=30))
    add_item(conn, bbc, b, at=NOON - dt.timedelta(days=30))

    found = ct.candidate_pairs(conn, START, END)

    assert pair_ids(found) == {(ok_a, ok_b), (far_a, near_b)}
    by_pair = {(c.item_a, c.item_b): c for c in found}
    assert by_pair[(ok_a, ok_b)].bin == "0.80"
    assert by_pair[(far_a, near_b)].bin == "0.86"
    assert by_pair[(ok_a, ok_b)].outlet_a == "Reuters"
    assert by_pair[(ok_a, ok_b)].similarity == pytest.approx(0.81, abs=1e-4)
    assert ct.population(found)["0.80"] == 1
    assert sum(ct.population(found).values()) == 2


# ── Sampling ───────────────────────────────────────────────────────────────


def candidate(item_a: int, bin_: str) -> ct.Candidate:
    return ct.Candidate(
        item_a, item_a + 1000, "A", "B", f"h{item_a}", "h", float(bin_) + 0.005, bin_
    )


def test_sampling_is_deterministic_for_a_seed_and_independent_of_input_order() -> None:
    pool = [candidate(n, "0.70") for n in range(25)] + [
        candidate(n + 100, "0.80") for n in range(25)
    ]
    first, notes = ct.draw_sample(pool, 10, seed=44)
    again, _ = ct.draw_sample(list(reversed(pool)), 10, seed=44)
    other, _ = ct.draw_sample(pool, 10, seed=45)

    assert first == again
    assert first != other
    assert notes == [
        f"bin {b}: 0 candidates, fewer than 10; took all"
        for b in ct.BINS
        if b not in ("0.70", "0.80")
    ]
    assert [p.pair_id for p in first] == [f"p{n:03d}" for n in range(1, 21)]
    assert [p.bin for p in first] == ["0.70"] * 10 + ["0.80"] * 10
    assert [p.item_a for p in first[:10]] == sorted(p.item_a for p in first[:10])
    assert all(p.label == "" for p in first)


def test_a_short_bin_gives_all_its_pairs_and_says_so() -> None:
    pool = [candidate(n, "0.72") for n in range(3)] + [candidate(n + 10, "0.74") for n in range(9)]
    pairs, notes = ct.draw_sample(pool, 5, seed=1)

    assert [p.bin for p in pairs].count("0.72") == 3
    assert [p.bin for p in pairs].count("0.74") == 5
    assert "bin 0.72: 3 candidates, fewer than 5; took all" in notes


# ── Files ──────────────────────────────────────────────────────────────────


def sample_pairs(n: int = 24) -> list[ct.Pair]:
    pairs, _ = ct.draw_sample([candidate(k, ct.BINS[k % 3]) for k in range(n * 2)], n // 3, seed=7)
    return pairs


def test_pairs_csv_has_no_summary_column_and_empty_labels(tmp_path: Path) -> None:
    pairs = sample_pairs()
    ct.write_pairs(tmp_path / "pairs.csv", pairs)
    with (tmp_path / "pairs.csv").open(newline="") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
    assert reader.fieldnames == [
        "pair_id", "item_a", "item_b", "outlet_a", "outlet_b", "headline_a", "headline_b",
        "similarity", "bin", "label",
    ]  # fmt: skip
    assert not any("summary" in f for f in reader.fieldnames or [])
    assert {r["label"] for r in rows} == {""}
    assert all(re.fullmatch(r"\d\.\d{4}", r["similarity"]) for r in rows)
    assert ct.read_pairs(tmp_path / "pairs.csv") == [
        ct.Pair(**{**p.__dict__, "similarity": round(p.similarity, 4)}) for p in pairs
    ]


def test_the_worksheet_has_every_pair_once_shuffled_and_no_similarity_or_bin() -> None:
    pairs = sample_pairs()
    details = {
        i: ct.ItemDetail(f"Outlet {i}", dt.date(2026, 11, 20), f"Headline {i}", f"Summary {i}.")
        for p in pairs
        for i in (p.item_a, p.item_b)
    }
    sheet = ct.render_worksheet(pairs, details, seed=44)

    headings = re.findall(r"^## (p\d+)$", sheet, re.M)
    assert sorted(headings) == [p.pair_id for p in pairs]
    assert headings != sorted(headings)
    assert headings == re.findall(
        r"^## (p\d+)$", ct.render_worksheet(pairs, details, seed=44), re.M
    )
    lowered = sheet.lower()
    assert "similarity" not in lowered
    assert not re.search(r"\bbin\b", lowered)
    assert not any(f"{p.similarity:.2f}" in sheet for p in pairs)
    assert "Summary" in sheet and "Headline" in sheet and "2026-11-20" in sheet


def test_sample_writes_the_three_files_from_the_database(
    use_conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    reuters, bbc = new_source("Reuters"), new_source("BBC")
    for axis, s in enumerate((0.71, 0.73, 0.81, 0.91), start=10):
        a, b = pair_vectors(axis, s)
        add_item(use_conn, reuters, a, summary=f"Secret summary {axis}.")
        add_item(use_conn, bbc, b)
    out = tmp_path / "pairs"
    sheet = tmp_path / "var" / "worksheet.md"

    code = ct.main([
        "sample", "--snapshot-url", SNAPSHOT, "--from", "2026-11-07", "--to", "2026-11-10",
        "--per-bin", "2", "--seed", "44", "--dir", str(out), "--worksheet", str(sheet),
    ])  # fmt: skip

    assert code == 0
    pairs = ct.read_pairs(out / "pairs.csv")
    assert [p.bin for p in pairs] == ["0.70", "0.72", "0.80", "0.90"]
    assert "Secret summary" not in (out / "pairs.csv").read_text()
    doc = json.loads((out / "population.json").read_text())
    assert doc["from"] == "2026-11-07" and doc["to"] == "2026-11-10"
    assert doc["seed"] == 44 and doc["per_bin"] == 2
    assert doc["alembic_version"]
    assert doc["population"]["0.80"] == 1 and sum(doc["population"].values()) == 4
    text_ = sheet.read_text()
    assert len(re.findall(r"^## p\d+$", text_, re.M)) == 4
    assert "Secret summary 10." in text_
    assert not (out / "metrics.md").exists()


# ── Metrics ────────────────────────────────────────────────────────────────


def labelled(bin_: str, *labels: str) -> list[ct.Pair]:
    return [
        ct.Pair(f"{bin_}-{n}", n, n + 1, "A", "B", "h", "h", float(bin_) + 0.01, bin_, label)
        for n, label in enumerate(labels)
    ]


def test_weighted_precision_uses_each_bins_population_and_recall_follows() -> None:
    pairs = labelled("0.90", "same", "same") + labelled(
        "0.88", "same", "different", "different", "different"
    )
    counts = {b: 0 for b in ct.BINS} | {"0.88": 90, "0.90": 10}
    rows = {r.t: r for r in ct.threshold_rows(pairs, counts)}

    top = rows[0.90]
    assert (top.n, top.false_merges) == (2, 0)
    assert top.precision == pytest.approx(1.0)
    assert top.recall == pytest.approx(10 / 32.5)

    low = rows[0.88]
    assert (low.n, low.false_merges) == (6, 3)
    assert low.precision == pytest.approx((90 * 0.25 + 10) / 100)  # 0.325
    assert low.precision_unweighted == pytest.approx(3 / 6)  # shows the sample overstating
    assert low.recall == pytest.approx(1.0)
    assert low.bin_n == 4
    assert rows[0.70].precision == pytest.approx(low.precision)
    assert rows[0.70].bin_n == 0


def row(t: float, precision: float | None, bin_n: int = 18) -> ct.ThresholdRow:
    return ct.ThresholdRow(t, 10, 0, precision, precision, None, bin_n)


def rows_with(precisions: dict[float, float], bin_n: dict[float, int] | None = None):
    return [row(t, precisions.get(t, 0.5), (bin_n or {}).get(t, 18)) for t in ct.THRESHOLDS]


def test_choose_threshold_is_the_lowest_not_the_best_precision() -> None:
    assert ct.choose_threshold(rows_with({0.82: 0.97, 0.84: 0.99, 0.86: 0.99})) == 0.82


def test_choose_threshold_target_is_inclusive() -> None:
    assert ct.choose_threshold(rows_with({0.84: 0.95})) == 0.84
    assert ct.choose_threshold(rows_with({0.84: 0.949})) is None


def test_choose_threshold_is_none_when_none_reaches_the_target() -> None:
    assert ct.choose_threshold(rows_with({})) is None


def test_choose_threshold_at_the_lowest_edge() -> None:
    assert ct.choose_threshold(rows_with({t: 0.99 for t in ct.THRESHOLDS})) == 0.70


def test_a_threshold_with_no_sample_does_not_qualify() -> None:
    assert ct.choose_threshold([row(t, None) for t in ct.THRESHOLDS]) is None


def test_render_metrics_reports_the_pick_and_the_threshold_in_use() -> None:
    rows = rows_with({0.90: 0.96})
    report = ct.render_metrics(rows, [])
    assert "Lowest threshold with weighted precision >= 0.95: 0.90" in report
    assert f"`DEFAULT_THRESHOLD` = {DEFAULT_THRESHOLD:.2f}" in report
    assert "Recommended" not in report and "recommended" not in report
    assert "Lowest threshold with weighted precision >= 0.95: none" in ct.render_metrics(
        rows_with({}), []
    )


def write_inputs(directory: Path, labels: list[str]) -> None:
    pairs = sample_pairs(9)
    pairs = [
        ct.Pair(**{**p.__dict__, "label": labels[i % len(labels)]}) for i, p in enumerate(pairs)
    ]
    ct.write_pairs(directory / "pairs.csv", pairs)
    counts = ct.population([candidate(k, b) for b in ct.BINS for k in range(5)])
    (directory / "population.json").write_text(json.dumps({"population": counts}))


def test_metrics_command_fails_on_an_empty_or_invalid_label(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_inputs(tmp_path, ["same", ""])
    assert ct.main(["metrics", "--dir", str(tmp_path)]) == 2
    assert "no label" in capsys.readouterr().err
    write_inputs(tmp_path, ["same", "maybe"])
    assert ct.main(["metrics", "--dir", str(tmp_path)]) == 2
    assert not (tmp_path / "metrics.md").exists()


def test_metrics_command_writes_and_prints_the_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_inputs(tmp_path, ["same", "different"])
    assert ct.main(["metrics", "--dir", str(tmp_path)]) == 0
    report = (tmp_path / "metrics.md").read_text()
    assert report in capsys.readouterr().out
    assert "| t | n | false merges | P weighted | P unweighted | R weighted |" in report
    assert "| bin | population | sampled | same | different |" in report
    assert "lower bound" in report and "## The 0.95 rule" in report
    assert len(re.findall(r"^\| 0\.\d\d \|", report, re.M)) == 11 + 11  # thresholds, bins


# ── cluster_in_memory against cluster() ────────────────────────────────────


def two_day_fixture(conn: Connection, new_source: NewSource) -> None:
    ids = {n: new_source(n) for n in ("Reuters", "BBC", "Guardian", "ESPN NFL", "ESPN NBA", "NPR")}
    make_publisher(conn, "ESPN NFL", "ESPN")
    make_publisher(conn, "ESPN NBA", "ESPN")
    day1 = NOON - dt.timedelta(days=1)
    minute = dt.timedelta(minutes=1)
    # Day 1: one story of two outlets; an ESPN item.
    add_item(conn, ids["Reuters"], vector(0), at=day1)
    add_item(conn, ids["BBC"], vector(0, 0.1), at=day1 + minute)
    add_item(conn, ids["ESPN NFL"], vector(1), at=day1 + 2 * minute)
    # Day 2: joins day 1's story (cross-day); an ESPN item that joins the alias; two new stories.
    add_item(conn, ids["Guardian"], vector(0, 0.15), at=NOON)
    add_item(conn, ids["ESPN NBA"], vector(1, 0.1), at=NOON + minute)
    add_item(conn, ids["NPR"], vector(2), at=NOON + 2 * minute)
    add_item(conn, ids["Reuters"], vector(3), at=NOON + 3 * minute)
    add_item(conn, ids["BBC"], vector(3, 0.1), at=NOON + 4 * minute, cites_source="ESPN NFL")


@pytest.mark.parametrize("threshold", [0.82, 0.999])
def test_in_memory_clustering_equals_cluster_on_a_two_day_fixture(
    conn: Connection, new_source: NewSource, threshold: float
) -> None:
    two_day_fixture(conn, new_source)
    days = [DAY - dt.timedelta(days=1), DAY]
    for day in days:
        cluster(conn, episode_date=day, config=ClusterConfig(threshold=threshold))
    real = stories(conn)

    sims, aliases = ct.simulate_range(conn, days, [threshold])
    sim = sims[threshold]

    assert aliases == publisher_aliases(conn) and aliases
    assert sim.partition() == {frozenset(s["item_ids"]) for s in real}
    assert sim.counts(aliases) == sorted(s["independent_source_count"] for s in real)
    if threshold == 0.82:
        assert max(len(s["item_ids"]) for s in real) == 3  # the cross-day join happened
        # Three outlets joined across days; ESPN NFL and NBA count once; a credit adds ESPN.
        assert sim.counts(aliases) == [1, 1, 2, 3]
    else:
        assert len(real) == 8


def test_an_item_clustered_on_an_earlier_day_stays_put() -> None:
    d1, d2 = dt.date(2026, 11, 7), dt.date(2026, 11, 8)
    t1 = dt.datetime(2026, 11, 7, 12, tzinfo=dt.UTC)

    def item(i: int, at: dt.datetime) -> ct.SimItem:
        return ct.SimItem(i, at, Member(i, f"S{i}", Decimal("0.9"), 10, None, at))

    items = [item(1, t1), item(2, t1 + dt.timedelta(days=1))]
    sim = ct.cluster_in_memory([d1, d2], items, lambda a, b: 0.5, 0.82)
    assert sim.partition() == {frozenset({1}), frozenset({2})}
    joined = ct.cluster_in_memory([d1, d2], items, lambda a, b: 0.9, 0.82)
    assert joined.partition() == {frozenset({1, 2})}


def test_similarities_fetch_a_pair_outside_every_window_on_demand(
    conn: Connection, new_source: NewSource
) -> None:
    source = new_source("Reuters")
    old = add_item(conn, source, vector(0), at=NOON - dt.timedelta(days=9))
    new = add_item(conn, source, vector(0, math.acos(0.9)))
    sims = ct.Similarities(conn, floor=0.82)
    assert sims(new, old) == pytest.approx(0.9, abs=1e-6)
    assert sims(old, new) == pytest.approx(0.9, abs=1e-6)


# ── recluster ──────────────────────────────────────────────────────────────


def test_aggregates_count_same_and_different_pairs_that_end_in_one_story() -> None:
    sim = ct.Simulation()
    sim.stories = {
        1: [
            Member(1, "Reuters", Decimal(1), 1, None, NOON),
            Member(2, "BBC", Decimal(1), 1, None, NOON),
        ],
        2: [Member(3, "BBC", Decimal(1), 1, None, NOON)],
    }
    sim.story_of = {1: 1, 2: 1, 3: 2}
    pairs = [
        ct.Pair("p1", 1, 2, "", "", "", "", 0.8, "0.80", "same"),
        ct.Pair("p2", 2, 3, "", "", "", "", 0.8, "0.80", "different"),
        ct.Pair("p3", 1, 99, "", "", "", "", 0.8, "0.80", "same"),  # not in the simulated range
    ]
    agg = ct.aggregates(sim, {}, pairs)
    assert (agg.stories, agg.multi_source, agg.mean_sources) == (2, 1, 1.5)
    assert (agg.same_together, agg.different_together) == (1, 0)
    assert ct.aggregates(sim, {}, None).same_together is None


def test_recluster_command_writes_aggregates_and_the_direction_of_the_change(
    use_conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    two_day_fixture(use_conn, new_source)
    ids = [r[0] for r in use_conn.execute(text("SELECT id FROM items ORDER BY id"))]
    pairs = [
        ct.Pair("p1", ids[0], ids[3], "", "", "", "", 0.8, "0.80", "same"),
        ct.Pair("p2", ids[0], ids[5], "", "", "", "", 0.7, "0.70", "different"),
    ]
    ct.write_pairs(tmp_path / "pairs.csv", pairs)

    code = ct.main([
        "recluster", "--snapshot-url", SNAPSHOT, "--from", "2026-11-07", "--to", "2026-11-09",
        "--old", "0.999", "--new", "0.82", "--dir", str(tmp_path),
    ])  # fmt: skip

    assert code == 0
    report = (tmp_path / "recluster.md").read_text()
    assert "| stories | 8 | 4 |" in report
    assert "| `same` pairs in one story | 0 | 1 |" in report
    assert "| `different` pairs in one story | 0 | 0 |" in report
    assert "lowering" in report and "+1" in report


# ── Added by the tester (EAR-44) ───────────────────────────────────────────


def random_vector(rng: random.Random, axis: int, max_angle: float) -> str:
    """A unit vector at a random angle off ``axis``, toward a random direction in dims 10-29."""
    angle = rng.uniform(0.0, max_angle)
    noise = [rng.gauss(0.0, 1.0) for _ in range(20)]
    norm = math.sqrt(sum(n * n for n in noise))
    values = [0.0] * EMBEDDING_DIMS
    values[axis] = math.cos(angle)
    for k, n in enumerate(noise):
        values[10 + k] = math.sin(angle) * n / norm
    return "[" + ",".join(str(v) for v in values) + "]"


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_in_memory_clustering_equals_cluster_on_a_random_four_day_fixture(
    conn: Connection, new_source: NewSource, seed: int
) -> None:
    """Many items, mixed trust and summary lengths (so the canonical item moves as stories grow),
    a shared publisher and credits, over four overlapping windows, at several thresholds."""
    rng = random.Random(seed)
    names = ["Reuters", "BBC", "Guardian", "ESPN NFL", "ESPN NBA", "NPR", "AP"]
    sources = {n: new_source(n, trust_score=rng.choice([0.5, 0.7, 0.8, 0.95])) for n in names}
    make_publisher(conn, "ESPN NFL", "ESPN")
    make_publisher(conn, "ESPN NBA", "ESPN")
    first = dt.datetime(2026, 11, 5, 1, tzinfo=dt.UTC)
    for _ in range(40):
        add_item(
            conn,
            sources[rng.choice(names)],
            random_vector(rng, rng.randrange(4), 0.75),
            at=first + dt.timedelta(minutes=rng.randrange(4 * 24 * 60)),
            cites_source=rng.choice([None, None, None, "ESPN NFL", "Reuters"]),
            summary="x" * rng.randrange(20, 200),
        )
    days = [dt.date(2026, 11, d) for d in (5, 6, 7, 8)]
    thresholds = [0.78, 0.86, 0.92]

    sims, aliases = ct.simulate_range(conn, days, thresholds)

    for t in thresholds:
        conn.execute(text("SAVEPOINT before_cluster"))
        for day in days:
            cluster(conn, episode_date=day, config=ClusterConfig(threshold=t))
        real = stories(conn)
        conn.execute(text("ROLLBACK TO SAVEPOINT before_cluster"))
        assert sims[t].partition() == {frozenset(s["item_ids"]) for s in real}, t
        assert sims[t].counts(aliases) == sorted(s["independent_source_count"] for s in real), t
    # The fixture is not degenerate: the lowest threshold merges more than the highest.
    assert len(sims[0.78].stories) < len(sims[0.92].stories) < 40


def test_the_snapshot_transaction_is_set_read_only(monkeypatch: pytest.MonkeyPatch) -> None:
    executed: list[str] = []

    class FakeConn:
        def execute(self, statement: Any, *args: Any) -> None:
            executed.append(str(statement))

    class FakeEngine:
        disposed = False

        @contextmanager
        def begin(self) -> Iterator[FakeConn]:
            yield FakeConn()

        def dispose(self) -> None:
            FakeEngine.disposed = True

    monkeypatch.setattr(ct, "create_engine", lambda *a, **k: FakeEngine())
    with ct.snapshot_connection(SNAPSHOT):
        pass
    assert executed[0].strip().upper() == "SET TRANSACTION READ ONLY"
    assert FakeEngine.disposed


COMMITTED = Path(__file__).resolve().parent.parent / "eval" / "cluster_pairs"


def test_the_committed_sample_holds_only_what_the_spec_allows() -> None:
    """pairs.csv: the spec's columns only (no summary, listener or user field), 198 pairs, every
    bin, final labels; population.json: the spec's keys only; no email address anywhere."""
    with (COMMITTED / "pairs.csv").open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
    assert reader.fieldnames == ct.PAIR_FIELDS
    assert len(rows) == 198
    assert {r["bin"] for r in rows} == set(ct.BINS)
    assert {r["label"] for r in rows} == set(ct.LABELS)
    assert all(ct.bin_of(float(r["similarity"])) == r["bin"] for r in rows)
    doc = json.loads((COMMITTED / "population.json").read_text())
    assert set(doc) == {"from", "to", "seed", "per_bin", "alembic_version", "population"}
    assert set(doc["population"]) == set(ct.BINS)
    for path in COMMITTED.iterdir():
        body = path.read_text(encoding="utf-8")
        assert not re.search(r"[\w.+-]+@[\w-]+\.\w", body), path.name
        assert "listener_id" not in body and "summary," not in body.lower(), path.name


# ── EAR-44f: the committed evidence and the CLI say 0.86, nothing recommends ──

SAMPLE_DIR = Path(__file__).resolve().parents[1] / "eval" / "cluster_pairs"


def test_committed_metrics_md_is_what_the_metrics_command_makes_now() -> None:
    pairs = ct.read_pairs(SAMPLE_DIR / "pairs.csv")
    counts = json.loads((SAMPLE_DIR / "population.json").read_text())["population"]
    rows = ct.threshold_rows(pairs, counts)
    fresh = ct.render_metrics(rows, ct.bin_stats(pairs, counts))
    assert (SAMPLE_DIR / "metrics.md").read_text(encoding="utf-8") == fresh
    assert ct.choose_threshold(rows) == 0.90
    assert "Lowest threshold with weighted precision >= 0.95: 0.90" in fresh
    assert "`DEFAULT_THRESHOLD` = 0.86" in fresh
    assert "recommend" not in fresh.lower() and "close" not in fresh.lower()


def test_committed_recluster_md_compares_0_82_with_0_86() -> None:
    report = (SAMPLE_DIR / "recluster.md").read_text(encoding="utf-8")
    assert "| | old (0.82) | new (0.86) |" in report
    assert "| multi-source stories (count >= 2) | 154 | 110 |" in report
    assert "0.92" not in report


def test_metrics_cli_help_does_not_promise_a_recommendation(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        ct.main(["--help"])
    assert "recommend" not in capsys.readouterr().out.lower()
