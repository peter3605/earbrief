"""Offline replay (EAR-B3): metrics, rankers and the report on a synthetic window.

- **The metrics** — nDCG, overlap and topic diversity, no database.
- **The replay** — a synthetic week where the listener's thumbs follow the
  profile: the candidate ranking must beat every baseline, exploration and
  unrated stories must stay out of the scores, and the report must say nDCG
  covers only the shipped slate.
- **Point in time** — the profile and the rules a day is replayed with are
  those from before its run.
- **Loading and the command** — ``python -m eval.replay`` against the
  rolled-back database.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Sequence
from contextlib import nullcontext
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

import eval.replay as replay_mod
from conftest import NewSource
from earbrief import profile as profiles
from earbrief.llm import EMBEDDING_DIMS
from earbrief.preferences import Rule, Submission
from earbrief.rank import Candidate, load_config
from eval.replay import (
    SHIPPED_SLATE_NOTE,
    Aired,
    Day,
    importance_ranker,
    ndcg,
    overlap,
    profile_as_of,
    random_ranker,
    rankers,
    recency_ranker,
    render,
    replay,
    rules_as_of,
    run_started,
    topics,
)

REPO = Path(__file__).resolve().parents[1]
CANDIDATE_WEIGHTS = REPO / "configs" / "candidate.yaml"
CONFIG = load_config(CANDIDATE_WEIGHTS)
START = dt.date(2026, 12, 1)
DIMS = 64


def normalize(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    return [x / norm for x in vector]


def axis(i: int, dims: int = DIMS) -> list[float]:
    return [1.0 if j == i else 0.0 for j in range(dims)]


#: What the listener likes: stories near axis 0.
PROFILE = axis(0)


def story(
    story_id: int,
    day: dt.date,
    *,
    liked: bool = False,
    importance: int = 3,
    hours_old: float = 0,
    claim_type: str = "reported_fact",
    topic: str | None = None,
) -> Candidate:
    """A story on its own topic and source. A liked one leans toward the profile."""
    own = axis(1 + story_id % (DIMS - 1))
    embedding = (
        normalize([p + 0.3 * o for p, o in zip(PROFILE, own, strict=True)]) if liked else own
    )
    noon = dt.datetime.combine(day, dt.time(12), dt.UTC)
    return Candidate(
        story_id=story_id,
        claim_type=claim_type,
        independent_source_count=2,
        max_trust=Decimal("0.90"),
        parent_story_id=None,
        last_seen_at=noon - dt.timedelta(hours=hours_old),
        last_aired_on=None,
        importance=importance,
        embedding=embedding,
        topics=[topic or f"topic_{story_id}"],
        entities=[],
        source=f"source_{story_id}",
    )


def synthetic_day(n: int) -> Day:
    """Ten stories: five the listener likes, older and rated less important; five
    newer and more important that they do not. Six aired, all thumbed."""
    date = START + dt.timedelta(days=n)
    base = 100 * (n + 1)
    liked = [story(base + j, date, liked=True, importance=2, hours_old=20) for j in range(5)]
    other = [story(base + 5 + j, date, importance=4) for j in range(5)]
    aired = [
        *(Aired(s.story_id, 1) for s in liked[:3]),
        *(Aired(s.story_id, -1) for s in other[:3]),
    ]
    return Day(date, [*other, *liked], aired, profile=PROFILE)


WEEK = [synthetic_day(n) for n in range(7)]
RANKERS = rankers(CONFIG, seed=0)


# ── The metrics ────────────────────────────────────────────────────────────


def test_ndcg_is_one_for_the_ideal_order_and_less_for_any_other() -> None:
    relevance = {1: 1, 2: 0, 3: 1}
    assert ndcg([1, 3, 2], relevance) == pytest.approx(1.0)
    assert ndcg([2, 1, 3], relevance) < ndcg([1, 2, 3], relevance) < 1.0


def test_ndcg_leaves_unrated_stories_out() -> None:
    # 9 and 8 are unrated: ranking them first costs nothing.
    assert ndcg([9, 8, 1, 2], {1: 1, 2: 0}) == pytest.approx(1.0)


def test_ndcg_is_undefined_without_a_thumbs_up() -> None:
    assert ndcg([1, 2], {1: 0, 2: 0}) is None
    assert ndcg([1, 2], {}) is None


def test_overlap_is_the_share_of_what_shipped() -> None:
    slate = [story(1, START), story(2, START), story(5, START)]
    assert overlap(slate, [1, 2, 3, 4]) == 0.5
    assert overlap(slate, []) is None


def test_topics_counts_distinct_main_topics() -> None:
    slate = [story(1, START, topic="ai"), story(2, START, topic="ai"), story(3, START)]
    assert topics(slate) == 2


# ── The replay ─────────────────────────────────────────────────────────────


def test_the_candidate_beats_every_baseline_when_thumbs_follow_the_profile() -> None:
    report = replay(WEEK, RANKERS)
    mean = {name: sum(s.ndcg) / len(s.ndcg) for name, s in report.rankers.items()}
    assert mean["candidate"] == pytest.approx(1.0)
    for baseline in ("recency", "importance", "random"):
        assert mean["candidate"] > mean[baseline], baseline
    assert report.days == 7
    assert report.rated == 7 * 6
    assert all(len(s.ndcg) == 7 for s in report.rankers.values())


def test_every_ranker_picks_as_many_stories_as_aired_on_score() -> None:
    day = WEEK[0]
    pool = day.pool()
    for name, rank in RANKERS.items():
        assert len(rank(day, pool, 6).slate) == 6, name


def test_the_baselines_order_by_recency_importance_and_chance() -> None:
    day = WEEK[0]
    pool = day.pool()
    newest = recency_ranker(day, pool, 3).order[0]
    assert newest.last_seen_at == max(s.last_seen_at for s in pool)
    assert importance_ranker(day, pool, 3).order[0].importance == 4
    shuffled = [s.story_id for s in random_ranker(7)(day, pool, 3).order]
    assert shuffled == [s.story_id for s in random_ranker(7)(day, pool, 3).order]
    assert sorted(shuffled) == sorted(s.story_id for s in pool)


def test_exploration_segments_are_left_out_and_counted() -> None:
    base = WEEK[0]
    # An exploration pick, thumbed up, that the candidate ranks last: were it
    # scored, it would pull the candidate's nDCG below 1.
    explored = story(999, base.episode_date, importance=1, hours_old=40)
    day = Day(
        base.episode_date,
        [*base.candidates, explored],
        [*base.aired, Aired(999, 1, exploration=True)],
        profile=PROFILE,
    )
    report = replay([day], RANKERS)
    assert report.exploration_rated == 1
    assert report.rated == 6
    assert report.rankers["candidate"].ndcg == [pytest.approx(1.0)]
    # Overlap is over the six that aired on score, not seven.
    assert all(o * 6 == round(o * 6) for o in report.rankers["importance"].overlap)


def test_a_rated_story_the_rebuilt_pool_no_longer_allows_is_counted_not_scored() -> None:
    base = WEEK[0]
    gone = story(998, base.episode_date, liked=True, claim_type="speculation")
    day = Day(
        base.episode_date,
        [*base.candidates, gone],
        [*base.aired, Aired(998, 1)],
        profile=PROFILE,
    )
    report = replay([day], RANKERS)
    assert report.rated_missing == 1
    assert report.rated == 6


def test_a_typed_exclude_rule_takes_a_story_out_of_every_rankers_pool() -> None:
    base = WEEK[0]
    banned = base.candidates[0]
    rule = Rule(scope=("topic", banned.topics[0]), action="exclude")
    day = Day(base.episode_date, base.candidates, base.aired, PROFILE, rules=[rule])
    for name, rank in RANKERS.items():
        ranked = rank(day, day.pool(), 6)
        assert banned not in ranked.order and banned not in ranked.slate, name


def test_a_day_with_an_empty_pool_is_counted_and_skipped() -> None:
    date = START
    day = Day(date, [story(1, date, claim_type="speculation")], [Aired(1, 1)])
    report = replay([day], RANKERS)
    assert report.empty_days == 1
    assert all(not s.ndcg and not s.overlap for s in report.rankers.values())


def test_the_report_names_every_ranker_and_says_ndcg_is_the_shipped_slate() -> None:
    out = render(replay(WEEK, RANKERS), START, START + dt.timedelta(days=6), CANDIDATE_WEIGHTS)
    assert SHIPPED_SLATE_NOTE in out
    for column in ("nDCG", "overlap", "topics"):
        assert column in out
    lines = {line.split()[0]: line.split() for line in out.splitlines() if line}
    for name in ("candidate", "recency", "importance", "random"):
        assert name in lines
    assert lines["candidate"][1] == "1.000"


# ── Point in time ──────────────────────────────────────────────────────────


def rating(vector: Sequence[float], at: dt.datetime, value: int = 1) -> profiles.Rating:
    return profiles.Rating(rating=value, rated_at=at, embedding=vector, topic=None)


def seed_profile(seeded_at: dt.datetime) -> profiles.Profile:
    return profiles.Profile(
        embedding=None,
        seed_embedding=axis(5),
        learned_embedding=None,
        interests=[],
        seeded_at=seeded_at,
    )


def test_the_run_starts_at_five_in_new_york() -> None:
    assert run_started(dt.date(2026, 12, 1)) == dt.datetime(2026, 12, 1, 10, tzinfo=dt.UTC)


def test_a_thumb_given_after_the_run_does_not_shape_that_days_profile() -> None:
    cutoff = run_started(START)
    before = rating(axis(1), cutoff - dt.timedelta(days=1))
    after = rating(axis(2), cutoff + dt.timedelta(hours=1))
    assert profile_as_of(None, [before, after], cutoff) == pytest.approx(axis(1))
    assert profile_as_of(None, [after], cutoff) is None


def test_a_seed_from_after_the_run_is_not_used() -> None:
    cutoff = run_started(START)
    assert profile_as_of(seed_profile(cutoff + dt.timedelta(days=1)), [], cutoff) is None
    early = seed_profile(cutoff - dt.timedelta(days=1))
    assert profile_as_of(early, [], cutoff) == pytest.approx(axis(5))


def test_the_seed_fades_against_the_thumbs_given_by_then() -> None:
    cutoff = run_started(START)
    early = seed_profile(cutoff - dt.timedelta(days=30))
    thumbs = [rating(axis(1), cutoff - dt.timedelta(hours=1)) for _ in range(30)]
    expected = profiles.blend(axis(5), axis(1), 30)
    assert profile_as_of(early, thumbs, cutoff) == pytest.approx(expected)


def test_rules_typed_after_the_run_or_switched_off_are_left_out() -> None:
    cutoff = run_started(START)
    on = Rule(scope=("topic", "ai"), action="exclude")
    off = Rule(scope=("topic", "golf"), action="exclude", active=False)
    late = Rule(scope=("topic", "crypto"), action="exclude")
    subs = [
        Submission(3, None, "no crypto", [(0, late)], cutoff + dt.timedelta(minutes=1)),
        Submission(1, None, "no ai", [(0, on), (1, off)], cutoff - dt.timedelta(days=1)),
    ]
    assert rules_as_of(subs, cutoff) == [on]


# ── Loading and the command ────────────────────────────────────────────────


class Episodes:
    """Stories, episodes and thumbs in the rolled-back database."""

    def __init__(self, conn: Connection, new_source: NewSource) -> None:
        self.conn = conn
        self.source = new_source()
        self.n = 0

    def story(self, seen: dt.datetime, *, topic: str, importance: int = 3) -> int:
        self.n += 1
        vec = "[" + ",".join("1" if i == self.n else "0" for i in range(EMBEDDING_DIMS)) + "]"
        raw = self.conn.execute(
            text("""
                INSERT INTO raw_items (source_id, external_id, url, raw_title, content_hash)
                VALUES (:source, :ext, 'https://example.invalid/', 't', :ext) RETURNING id
            """),
            {"source": self.source, "ext": f"x{self.n}"},
        ).scalar_one()
        item = self.conn.execute(
            text("""
                INSERT INTO items (raw_item_id, title, summary, topics, entities, event_type,
                                   claim_type, importance, embedding, model_version)
                VALUES (:raw, 't', 's', :topics, '[]', 'other', 'reported_fact', :importance,
                        CAST(:vec AS vector), 'test') RETURNING id
            """),
            {"raw": raw, "topics": [topic], "importance": importance, "vec": vec},
        ).scalar_one()
        return self.conn.execute(
            text("""
                INSERT INTO stories (canonical_item_id, first_seen_at, last_seen_at,
                                     independent_source_count, max_trust, embedding)
                VALUES (:item, :seen, :seen, 2, 0.90, CAST(:vec AS vector)) RETURNING id
            """),
            {"item": item, "seen": seen, "vec": vec},
        ).scalar_one()

    def episode(
        self, date: dt.date, stories: Sequence[tuple[int, int | None, bool]], status: str
    ) -> int:
        episode = self.conn.execute(
            text("INSERT INTO episodes (episode_date, status) VALUES (:d, :s) RETURNING id"),
            {"d": date, "s": status},
        ).scalar_one()
        for position, (story_id, thumb, exploration) in enumerate(stories, start=1):
            segment = self.conn.execute(
                text("""
                    INSERT INTO segments (episode_id, story_id, position, script_text, kind,
                                          was_exploration)
                    VALUES (:e, :s, :p, 'text', 'story', :x) RETURNING id
                """),
                {"e": episode, "s": story_id, "p": position, "x": exploration},
            ).scalar_one()
            if thumb is not None:
                self.conn.execute(
                    text("""
                        INSERT INTO segment_ratings (segment_id, rating, updated_at)
                        VALUES (:id, :r, :at)
                    """),
                    {"id": segment, "r": thumb, "at": run_started(date) + dt.timedelta(hours=3)},
                )
        return episode


@pytest.fixture
def episodes(conn: Connection, new_source: NewSource) -> Episodes:
    return Episodes(conn, new_source)


def test_load_days_rebuilds_each_aired_day(conn: Connection, episodes: Episodes) -> None:
    date = START
    noon = dt.datetime.combine(date, dt.time(12), dt.UTC)
    a = episodes.story(noon, topic="ai")
    b = episodes.story(noon, topic="sport")
    c = episodes.story(noon, topic="local")
    # Clustered after the day: its last_seen_at left the window, but it aired.
    moved = episodes.story(noon + dt.timedelta(days=3), topic="science")
    episodes.episode(date, [(a, 1, False), (moved, -1, False), (b, None, True)], "published")
    # Scripted but never rendered: nothing could be heard or thumbed.
    episodes.episode(date + dt.timedelta(days=1), [(c, None, False)], "scripted")

    days = replay_mod.load_days(conn, date, date + dt.timedelta(days=1))

    assert [d.episode_date for d in days] == [date]
    day = days[0]
    assert {s.story_id for s in day.candidates} >= {a, b, c, moved}
    assert day.aired == [Aired(a, 1), Aired(moved, -1), Aired(b, None, exploration=True)]
    # The thumbs came after this day's run, so its profile has none of them.
    assert day.profile is None


def test_a_days_thumbs_shape_the_next_days_profile(conn: Connection, episodes: Episodes) -> None:
    noon = dt.datetime.combine(START, dt.time(12), dt.UTC)
    first = episodes.story(noon, topic="ai")
    second = episodes.story(noon + dt.timedelta(days=1), topic="sport")
    episodes.episode(START, [(first, 1, False)], "published")
    episodes.episode(START + dt.timedelta(days=1), [(second, None, False)], "published")

    days = replay_mod.load_days(conn, START, START + dt.timedelta(days=1))

    assert days[0].profile is None
    assert days[1].profile is not None
    # The first story made is the one on axis 1 (Episodes.story).
    assert days[1].profile[1] == pytest.approx(1.0)


def test_the_command_prints_every_ranker_and_exits_zero(
    conn: Connection,
    episodes: Episodes,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    noon = dt.datetime.combine(START, dt.time(12), dt.UTC)
    stories = [episodes.story(noon, topic=f"t{i}", importance=1 + i % 5) for i in range(8)]
    episodes.episode(START, [(s, 1 if i % 2 else -1, False) for i, s in enumerate(stories[:6])],
                     "published")  # fmt: skip
    monkeypatch.setattr(replay_mod, "_connect", lambda: nullcontext(conn))

    code = replay_mod.main(
        ["--from", str(START), "--to", str(START), "--weights", str(CANDIDATE_WEIGHTS)]
    )

    out = capsys.readouterr().out
    assert code == 0
    assert SHIPPED_SLATE_NOTE in out
    for name in ("candidate", "recency", "importance", "random"):
        assert f"\n{name} " in out


def test_the_command_fails_on_a_window_with_no_episodes(
    conn: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(replay_mod, "_connect", lambda: nullcontext(conn))
    args = ["--from", str(START), "--to", str(START), "--weights", str(CANDIDATE_WEIGHTS)]
    assert replay_mod.main(args) == 1
