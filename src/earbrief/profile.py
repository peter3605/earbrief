"""The listener profile: seeded by the setup conversation, then learned from thumbs and the
app's listening signals (section 9).

On day one there is no listening data, so the profile is seeded from what the
listener said they want:

- **The seed vector** is ``normalize(mean(embed(s) for s in interest_statements))``.
  The statements are phrases from the setup answer, which goes through the same
  parser as typed feedback (:mod:`earbrief.preferences`, ``setup=True``).
- **The blend.** Once thumbs arrive, ranking uses
  ``normalize(seed_weight · seed + (1 - seed_weight) · learned)`` with
  ``seed_weight = max(0, 1 - rated / 60)``: the seed fades out over about sixty
  rated story segments. :func:`blend` is that formula, for setup and for the
  nightly update.
- **Informed bandit priors** instead of a flat ``Beta(1, 1)``: a stated interest
  starts at ``Beta(3, 1)``, a topic adjacent to one at ``Beta(1, 1)``, everything
  else at ``Beta(1, 3)``, and an excluded topic is disabled.

**The nightly update** (:func:`update`) learns from one signal per story segment
(:mod:`earbrief.signals`): a thumb on the feedback page (``segment_ratings``), else
the app player's latest ``complete`` (up) or ``skip`` (down) (EAR-B29, decision
0019). Podcast-app listening ranges are still not used, because those apps
download the whole episode up front (EAR-25). Section 9's update with signals in
place of completes and skips:

- ``learned = normalize(mean(up) - 0.5 · mean(down))`` over the story vectors of
  segments rated in the last 60 days, each weighted by a 21-day half-life on
  when it was rated. Unrated is neutral, not negative: most segments are never
  rated, and they count for nothing.
- ``topic_weights[t]`` is the decayed thumbs-up rate for topic ``t`` under a
  ``Beta(1, 1)`` prior, as plain JSON so it can be read and corrected by hand.
  Only topics rated in the window are rewritten; any other key, hand-set or
  older, is left as it is.
- Each bandit arm is its section 9.0 prior plus every signal on an
  *exploration* segment of its topic (alpha up, beta down), recomputed whole
  each night so a re-run counts nothing twice. A trial is a rated exploration
  segment (EAR-B1): a signal on a topic's normal slot says how the ranking did,
  not how the arm did, and it already reaches the profile through the learned
  vector and the topic weights.
- **Graduation** (:func:`earbrief.bandit.graduates`): an arm with 8 or more
  trials whose posterior mean beats the median topic weight is stamped
  ``graduated_at``, joins ``topic_weights`` (at its posterior mean, unless the
  thumbs already gave it a weight) and is never explored again.

Typed rules are never touched here. The profile shapes the similarity term;
rules apply on top of the score, and a later setup only switches the earlier
setup's rules off (:func:`earbrief.preferences.retire_setup_rules`).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import math
import os
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import Connection, TextClause, text

from earbrief import preferences
from earbrief.bandit import Arm, graduates
from earbrief.listeners import PRIMARY
from earbrief.llm import EMBEDDING_DIMS, LLMClient, TokenBudget
from earbrief.preferences import Parsed, Rule, snake
from earbrief.rank import cosine
from earbrief.signals import SIGNALS_CTE

log = logging.getLogger(__name__)

#: The listener's written interests (EAR-06), which pre-fill the setup form.
DEFAULT_INTERESTS_PATH = Path(__file__).resolve().parents[2] / "config" / "interests.md"
#: The headings in that file whose lists answer the two setup questions.
WANT_HEADING = "what i want to hear most mornings"
DONT_WANT_HEADING = "what i don't want"

#: Rated story segments at which the seed has faded out entirely (section 9.0).
#: Sixty ratings take longer to reach than sixty completes would have; leave it
#: until there is real data to tune it against.
SEED_FADE_SEGMENTS = 60
#: The nightly update reads ratings this recent (section 9).
LEARN_WINDOW_DAYS = 60
#: A rating counts half as much this many days after it was made.
LEARN_HALF_LIFE_DAYS = 21
#: How much a thumbs-down pushes away, against a thumbs-up's pull.
DOWN_WEIGHT = 0.5
#: A topic whose label is at least this similar to some interest statement is
#: "adjacent to a stated interest". A starting point: calibrate it against the
#: live embedding model (EAR-34) by checking which arms land where.
ADJACENT_COSINE = 0.5


def seed_weight(rated: int) -> float:
    """How much of the profile is still the seed: ``max(0, 1 - rated / 60)``."""
    return max(0.0, 1.0 - rated / SEED_FADE_SEGMENTS)


def normalize(vector: Sequence[float]) -> list[float]:
    """``vector`` at unit length. The zero vector has no direction and raises."""
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0:
        raise ValueError("cannot normalize the zero vector")
    return [x / norm for x in vector]


def seed_vector(embeddings: Sequence[Sequence[float]]) -> list[float]:
    """The normalized mean of the interest statements' embeddings."""
    if not embeddings:
        raise ValueError("no interest statements to seed from")
    dims = len(embeddings[0])
    if any(len(e) != dims for e in embeddings):
        raise ValueError("embeddings of different widths")
    return normalize([sum(e[i] for e in embeddings) / len(embeddings) for i in range(dims)])


def blend(
    seed: Sequence[float] | None, learned: Sequence[float] | None, rated: int
) -> list[float] | None:
    """The profile ranking uses: the seed faded into the learned vector.

    Either vector alone is the profile. Neither is no profile, and ranking then
    spreads the similarity weight over the other terms (section 9.0, point 7).
    """
    if seed is None:
        return None if learned is None else normalize(learned)
    if learned is None:
        return normalize(seed)
    w = seed_weight(rated)
    return normalize([w * s + (1 - w) * lv for s, lv in zip(seed, learned, strict=True)])


# ── Bandit priors ──────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Prior:
    kind: str
    alpha: float
    beta: float
    disabled: bool = False


#: Section 9.0, point 5. An excluded arm keeps a neutral posterior; it is never
#: sampled, and re-enabled it starts from no opinion.
PRIORS = {
    "stated": Prior("stated", 3, 1),
    "adjacent": Prior("adjacent", 1, 1),
    "other": Prior("other", 1, 3),
    "excluded": Prior("excluded", 1, 1, disabled=True),
}


def excluded_topics(rules: Iterable[Rule]) -> set[str]:
    """Topics an active ``exclude`` rule takes out of every episode."""
    return {
        r.scope[1]
        for r in rules
        if r.active and r.action == "exclude" and r.scope[0] == "topic" and r.scope[1]
    }


def priors(
    topics: Iterable[str],
    *,
    stated: Iterable[str],
    excluded: Iterable[str],
    similarity: Mapping[str, float],
) -> dict[str, Prior]:
    """The section 9.0 prior for each topic.

    ``similarity`` is each topic's best cosine to an interest statement; a topic
    missing from it is not adjacent. Exclusion wins over a stated interest: the
    listener asked for the topic never to appear, and an arm is how it would.
    """
    stated_set = {snake(t) for t in stated}
    excluded_set = {snake(t) for t in excluded}
    out: dict[str, Prior] = {}
    for topic in {snake(t) for t in topics} - {""}:
        if topic in excluded_set:
            kind = "excluded"
        elif topic in stated_set:
            kind = "stated"
        elif similarity.get(topic, -1.0) >= ADJACENT_COSINE:
            kind = "adjacent"
        else:
            kind = "other"
        out[topic] = PRIORS[kind]
    return out


# ── Seeding ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Seed:
    interests: list[str]
    #: The normalized mean of the interests' embeddings.
    vector: list[float]
    #: Each candidate topic's best cosine to an interest statement.
    similarity: dict[str, float]
    #: Each interest's own embedding, in ``interests`` order. Not stored: an import that finds
    #: another one got in first estimates its vector from these (EAR-B57).
    statement_vectors: list[list[float]] = field(default_factory=list)


def _label(topic: str) -> str:
    """A topic label as words, which is what an embedding model reads well."""
    return topic.replace("_", " ")


async def build_seed(
    client: LLMClient,
    interests: Sequence[str],
    topics: Iterable[str],
    *,
    model: str,
    budget: TokenBudget,
) -> Seed:
    """Embed the interests and the topic labels, in one call.

    The topic labels are embedded only to tell adjacent arms from the rest.
    """
    if not interests:
        raise ValueError("no interest statements to seed from")
    labels = sorted({snake(t) for t in topics} - {""})
    budget.check()
    result = await client.embed([*interests, *map(_label, labels)], model=model)
    budget.charge(result.input_tokens)
    if len(result.vectors) != len(interests) + len(labels):
        raise ValueError("the embedding reply does not have one vector per text")
    if any(len(v) != EMBEDDING_DIMS for v in result.vectors):
        raise ValueError(f"embeddings must be {EMBEDDING_DIMS}-dimensional")
    statement_vectors = result.vectors[: len(interests)]
    similarity = {
        topic: max(cosine(vector, s) for s in statement_vectors)
        for topic, vector in zip(labels, result.vectors[len(interests) :], strict=True)
    }
    return Seed(list(interests), seed_vector(statement_vectors), similarity, statement_vectors)


# ── Database ───────────────────────────────────────────────────────────────


def _vector_literal(vector: Sequence[float] | None) -> str | None:
    return None if vector is None else "[" + ",".join(repr(float(x)) for x in vector) + "]"


@dataclass(frozen=True)
class Profile:
    embedding: list[float] | None
    seed_embedding: list[float] | None
    learned_embedding: list[float] | None
    interests: list[str]
    seeded_at: dt.datetime | None
    topic_weights: dict[str, float] = field(default_factory=dict)


_LOAD = text("""
    SELECT embedding::real[] AS embedding, seed_embedding::real[] AS seed_embedding,
           learned_embedding::real[] AS learned_embedding, interests, seeded_at,
           topic_weights
    FROM profile WHERE listener_id = :listener
""")


def load(conn: Connection, *, listener_id: int = PRIMARY) -> Profile | None:
    row = conn.execute(_LOAD, {"listener": listener_id}).mappings().first()
    if row is None:
        return None
    return Profile(
        embedding=row["embedding"],
        seed_embedding=row["seed_embedding"],
        learned_embedding=row["learned_embedding"],
        interests=list(row["interests"]),
        seeded_at=row["seeded_at"],
        topic_weights=dict(row["topic_weights"]),
    )


def embedding(conn: Connection, *, listener_id: int = PRIMARY) -> list[float] | None:
    """The vector ranking compares stories to, or None when there is no profile."""
    profile = load(conn, listener_id=listener_id)
    return None if profile is None else profile.embedding


def rated_segments(conn: Connection, *, listener_id: int = PRIMARY) -> int:
    """Story segments with a signal (a thumb, else an app complete or skip), ever.

    What the seed fades against. Every signal counts, not only the last 60 days', so the seed
    only ever fades. Only story segments carry signals (EAR-B29, decision 0019).
    """
    return conn.execute(
        text(SIGNALS_CTE + "SELECT count(*) FROM signals"),
        {"listener": listener_id, "rated_before": None},
    ).scalar_one()


_SAVE_SEED = text("""
    INSERT INTO profile (listener_id, embedding, seed_embedding, interests, seeded_at, updated_at)
    VALUES (:listener, CAST(:embedding AS vector), CAST(:seed AS vector), :interests,
            now(), now())
    ON CONFLICT (listener_id) DO UPDATE SET
      embedding = EXCLUDED.embedding,
      seed_embedding = EXCLUDED.seed_embedding,
      interests = EXCLUDED.interests,
      seeded_at = CASE WHEN CAST(:keep_seeded_at AS boolean)
                       THEN COALESCE(profile.seeded_at, EXCLUDED.seeded_at)
                       ELSE EXCLUDED.seeded_at END,
      updated_at = EXCLUDED.updated_at
""")

# An arm that has been tried keeps its posterior: setup restates the listener's
# interests, it does not erase what listening taught. Its label and its
# disabled flag still follow the new answer.
_SEED_ARM = text("""
    INSERT INTO bandit_arms (listener_id, topic, alpha, beta, prior, disabled)
    VALUES (:listener, :topic, :alpha, :beta, :prior, :disabled)
    ON CONFLICT (listener_id, topic) DO UPDATE SET
      alpha = CASE WHEN bandit_arms.trials = 0 THEN EXCLUDED.alpha ELSE bandit_arms.alpha END,
      beta = CASE WHEN bandit_arms.trials = 0 THEN EXCLUDED.beta ELSE bandit_arms.beta END,
      prior = EXCLUDED.prior,
      disabled = EXCLUDED.disabled,
      updated_at = now()
""")


def arm_topics(conn: Connection, *, listener_id: int = PRIMARY) -> list[str]:
    return list(
        conn.execute(
            text("SELECT topic FROM bandit_arms WHERE listener_id = :listener ORDER BY topic"),
            {"listener": listener_id},
        ).scalars()
    )


def save_seed(
    conn: Connection,
    seed: Seed,
    *,
    listener_id: int = PRIMARY,
    keep_seeded_at: bool = False,
) -> list[float] | None:
    """Store the seed and the blended profile. Returns the blend.

    `seeded_at` is when the listener set up: exploration counts its days from it.
    Adding to the interests is not setting up again, so with `keep_seeded_at`
    an existing date stays and only a missing one is set.
    """
    current = load(conn, listener_id=listener_id)
    learned = current.learned_embedding if current else None
    blended = blend(seed.vector, learned, rated_segments(conn, listener_id=listener_id))
    conn.execute(
        _SAVE_SEED,
        {
            "listener": listener_id,
            "embedding": _vector_literal(blended),
            "seed": _vector_literal(seed.vector),
            "interests": seed.interests,
            "keep_seeded_at": keep_seeded_at,
        },
    )
    return blended


def save_priors(
    conn: Connection, arm_priors: Mapping[str, Prior], *, listener_id: int = PRIMARY
) -> None:
    for topic, prior in sorted(arm_priors.items()):
        conn.execute(
            _SEED_ARM,
            {
                "listener": listener_id,
                "topic": topic,
                "alpha": prior.alpha,
                "beta": prior.beta,
                "prior": prior.kind,
                "disabled": prior.disabled,
            },
        )


def arms(conn: Connection, *, listener_id: int = PRIMARY) -> list[dict]:
    """Every arm, for the setup page: stated first, then by topic."""
    rows = conn.execute(
        text("""
            SELECT topic, alpha::float AS alpha, beta::float AS beta, trials, prior, disabled,
                   graduated_at
            FROM bandit_arms
            WHERE listener_id = :listener
            ORDER BY array_position(ARRAY['stated','adjacent','other','excluded'], prior), topic
        """),
        {"listener": listener_id},
    ).mappings()
    return [dict(r) for r in rows]


def load_arms(conn: Connection, *, listener_id: int = PRIMARY) -> list[Arm]:
    """Every arm's posterior, for exploration."""
    rows = conn.execute(
        text("""
            SELECT topic, alpha::float AS alpha, beta::float AS beta, trials, disabled,
                   graduated_at IS NOT NULL AS graduated
            FROM bandit_arms WHERE listener_id = :listener ORDER BY topic
        """),
        {"listener": listener_id},
    ).mappings()
    return [Arm(**row) for row in rows]


_NEW_ARM = text("""
    INSERT INTO bandit_arms (listener_id, topic, alpha, beta, prior, disabled)
    VALUES (:listener, :topic, :alpha, :beta, 'other', false)
    ON CONFLICT (listener_id, topic) DO NOTHING
""")


def add_arms(conn: Connection, topics: Iterable[str], *, listener_id: int = PRIMARY) -> list[str]:
    """Give every topic without an arm one at the "everything else" prior.

    A topic first seen after setup was in no setup answer, so it starts at
    ``Beta(1, 3)``, not the column's flat default. Returns the topics added.
    """
    prior = PRIORS["other"]
    added = []
    for topic in sorted({snake(t) for t in topics} - {""}):
        inserted = conn.execute(
            _NEW_ARM,
            {"listener": listener_id, "topic": topic, "alpha": prior.alpha, "beta": prior.beta},
        ).rowcount
        if inserted:
            added.append(topic)
    return added


# ── The nightly update ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class Rating:
    """One thumbed story segment: what the nightly update learns from."""

    rating: int
    rated_at: dt.datetime
    #: The segment's story vector.
    embedding: Sequence[float]
    #: The story's main topic (its canonical item's first), or None.
    topic: str | None
    #: Whether the segment was an exploration pick, which makes it an arm's trial.
    exploration: bool = False
    #: True when the signal is an app completion or skip, not a thumb (EAR-B29).
    from_app: bool = False


def decay(rated_at: dt.datetime, now: dt.datetime) -> float:
    """A rating's weight: halved every 21 days since it was made."""
    age_days = max(0.0, (now - rated_at).total_seconds() / 86400)
    return 0.5 ** (age_days / LEARN_HALF_LIFE_DAYS)


def recent(ratings: Iterable[Rating], now: dt.datetime) -> list[Rating]:
    """The ratings inside the 60-day window."""
    cutoff = now - dt.timedelta(days=LEARN_WINDOW_DAYS)
    return [r for r in ratings if r.rated_at >= cutoff]


def _weighted_mean(pairs: Sequence[tuple[float, Sequence[float]]]) -> list[float] | None:
    total = sum(w for w, _ in pairs)
    if not pairs or total == 0:
        return None
    dims = len(pairs[0][1])
    return [sum(w * v[i] for w, v in pairs) / total for i in range(dims)]


def learned_vector(ratings: Iterable[Rating], now: dt.datetime) -> list[float] | None:
    """``normalize(mean(up) - 0.5 · mean(down))``, both decayed, over the window.

    None with nothing rated in the window, or when the pulls cancel exactly:
    there is then nothing learned, and the blend falls back to the seed.
    """
    window = recent(ratings, now)
    up = _weighted_mean([(decay(r.rated_at, now), r.embedding) for r in window if r.rating > 0])
    down = _weighted_mean([(decay(r.rated_at, now), r.embedding) for r in window if r.rating < 0])
    if up is None and down is None:
        return None
    dims = len(up if up is not None else down)  # type: ignore[arg-type]
    up = up if up is not None else [0.0] * dims
    down = down if down is not None else [0.0] * dims
    try:
        return normalize([u - DOWN_WEIGHT * d for u, d in zip(up, down, strict=True)])
    except ValueError:
        return None


def learned_topic_weights(ratings: Iterable[Rating], now: dt.datetime) -> dict[str, float]:
    """Each rated topic's decayed thumbs-up rate under a ``Beta(1, 1)`` prior.

    ``(1 + up) / (2 + up + down)`` with every rating weighted by its decay,
    rounded to two places so the JSON reads like the design's example.
    """
    up: dict[str, float] = {}
    seen: dict[str, float] = {}
    for r in recent(ratings, now):
        if not r.topic:
            continue
        w = decay(r.rated_at, now)
        seen[r.topic] = seen.get(r.topic, 0.0) + w
        if r.rating > 0:
            up[r.topic] = up.get(r.topic, 0.0) + w
    return {t: round((1 + up.get(t, 0.0)) / (2 + n), 2) for t, n in sorted(seen.items())}


def arm_counts(ratings: Iterable[Rating]) -> dict[str, tuple[int, int]]:
    """Thumbs up and down per topic on exploration segments, ever: an arm's evidence.

    Only exploration segments are trials. Undecayed and unwindowed: a posterior
    is a count, and an arm whose trials went down as ratings aged out would look
    less tried than it was.
    """
    counts: dict[str, tuple[int, int]] = {}
    for r in ratings:
        if not r.topic or not r.exploration:
            continue
        ups, downs = counts.get(r.topic, (0, 0))
        counts[r.topic] = (ups + (r.rating > 0), downs + (r.rating < 0))
    return counts


def _ratings_query() -> TextClause:
    """Every signalled story segment of ``:listener``, with its item's topics if they may see it.

    A hidden item (EI-4, EAR-B54) keeps the signal and the story's vector and gives no topic.
    """
    from earbrief.script import VISIBLE_RAW_ITEM  # script imports this module

    return text(
        SIGNALS_CTE
        + f"""
    SELECT sg.value AS rating, sg.at AS updated_at, sg.source, st.embedding::real[] AS embedding,
           CASE WHEN {VISIBLE_RAW_ITEM} THEN i.topics END AS topics, g.was_exploration
    FROM signals sg
    JOIN segments g ON g.id = sg.segment_id AND g.kind = 'story'
    JOIN episodes e ON e.id = g.episode_id AND e.listener_id = :listener
    JOIN stories st ON st.id = g.story_id
    JOIN items i ON i.id = COALESCE(g.item_id, st.canonical_item_id)
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
    ORDER BY sg.segment_id
"""
    )


def ratings(conn: Connection, *, listener_id: int = PRIMARY) -> list[Rating]:
    """Every story segment ``listener_id`` has a signal on, with its story's vector and topic."""
    return [
        Rating(
            rating=row["rating"],
            rated_at=row["updated_at"],
            embedding=row["embedding"],
            topic=(snake(row["topics"][0]) or None) if row["topics"] else None,
            exploration=row["was_exploration"],
            from_app=row["source"] == "app",
        )
        for row in conn.execute(
            _ratings_query(), {"listener": listener_id, "rated_before": None}
        ).mappings()
    ]


_SAVE_LEARNED = text("""
    INSERT INTO profile (listener_id, embedding, learned_embedding, topic_weights, updated_at)
    VALUES (:listener, CAST(:embedding AS vector), CAST(:learned AS vector),
            CAST(:topic_weights AS jsonb), now())
    ON CONFLICT (listener_id) DO UPDATE SET
      embedding = EXCLUDED.embedding,
      learned_embedding = EXCLUDED.learned_embedding,
      topic_weights = EXCLUDED.topic_weights,
      updated_at = EXCLUDED.updated_at
""")

_UPDATE_ARM = text("""
    UPDATE bandit_arms SET alpha = :alpha, beta = :beta, trials = :trials, updated_at = now()
    WHERE listener_id = :listener AND topic = :topic
      AND (alpha, beta, trials) IS DISTINCT FROM (:alpha, :beta, :trials)
""")


_GRADUATE = text("""
    UPDATE bandit_arms SET graduated_at = :now, updated_at = now()
    WHERE listener_id = :listener AND topic = :topic AND graduated_at IS NULL
""")


@dataclass(frozen=True)
class UpdateResult:
    rated: int
    in_window: int
    learned: bool
    topics: int
    arms_updated: int
    graduated: tuple[str, ...] = ()
    #: Of ``rated``, the segments whose signal is an app complete or skip, not a thumb.
    from_app: int = 0


def update(
    conn: Connection, now: dt.datetime | None = None, *, listener_id: int = PRIMARY
) -> UpdateResult:
    """Recompute ``listener_id``'s learned vector, topic weights and arms from their signals.

    A signal is a thumb, else an app complete or skip (:mod:`earbrief.signals`).

    The seed vector and the typed rules are never touched. Re-running it on the
    same ratings writes the same profile and the same arms.
    """
    now = now or dt.datetime.now(dt.UTC)
    rated = ratings(conn, listener_id=listener_id)
    learned = learned_vector(rated, now)
    weights = learned_topic_weights(rated, now)
    current = load(conn, listener_id=listener_id)
    merged = {**(current.topic_weights if current else {}), **weights}

    counts = arm_counts(rated)
    posteriors: list[Arm] = []
    arm_rows = conn.execute(
        text("""
            SELECT topic, prior, disabled, graduated_at IS NOT NULL AS graduated
            FROM bandit_arms WHERE listener_id = :listener ORDER BY topic
        """),
        {"listener": listener_id},
    ).mappings()
    for row in arm_rows.all():
        ups, downs = counts.get(row["topic"], (0, 0))
        prior = PRIORS[row["prior"]]
        posteriors.append(
            Arm(
                row["topic"],
                prior.alpha + ups,
                prior.beta + downs,
                ups + downs,
                disabled=row["disabled"],
                graduated=row["graduated"],
            )
        )
    graduated = graduates(posteriors, merged)
    for arm in graduated:
        merged.setdefault(arm.topic, round(arm.mean, 2))

    if current is not None or learned is not None or merged:
        seed = current.seed_embedding if current else None
        conn.execute(
            _SAVE_LEARNED,
            {
                "listener": listener_id,
                "embedding": _vector_literal(
                    blend(seed, learned, rated_segments(conn, listener_id=listener_id))
                ),
                "learned": _vector_literal(learned),
                "topic_weights": json.dumps(merged, sort_keys=True),
            },
        )
    arms_updated = 0
    for arm in posteriors:
        arms_updated += conn.execute(
            _UPDATE_ARM,
            {
                "listener": listener_id,
                "topic": arm.topic,
                "alpha": arm.alpha,
                "beta": arm.beta,
                "trials": arm.trials,
            },
        ).rowcount
    for arm in graduated:
        conn.execute(_GRADUATE, {"listener": listener_id, "topic": arm.topic, "now": now})
    result = UpdateResult(
        rated=len(rated),
        in_window=len(recent(rated, now)),
        learned=learned is not None,
        topics=len(weights),
        arms_updated=arms_updated,
        graduated=tuple(a.topic for a in graduated),
        from_app=sum(r.from_app for r in rated),
    )
    log.info(
        "profile update (listener %d): %d rated (%d from app), %d in window, learned=%s, "
        "%d topics, %d arms changed, graduated: %s",
        listener_id,
        result.rated,
        result.from_app,
        result.in_window,
        result.learned,
        result.topics,
        result.arms_updated,
        ", ".join(result.graduated) or "none",
    )
    return result


# ── The setup conversation ─────────────────────────────────────────────────


async def interpret_setup(
    client: LLMClient,
    text_raw: str,
    *,
    known_topics: Sequence[str],
    arm_topics: Sequence[str],
    parse_model: str,
    embed_model: str,
    budget: TokenBudget,
    shows: Sequence[str] = (),
) -> tuple[Parsed, Seed | None]:
    """Parse the setup answer and embed its interests: every model call setup makes.

    ``shows`` are podcast subscriptions imported from OPML (:mod:`earbrief.opml`),
    one statement per show. They are embedded with the interest statements and
    folded into the same seed, not a second vector; they say nothing about
    which arms were asked for, so they never make an arm "stated".

    A failed parse raises; the caller keeps the text and says so. A failed or
    impossible seed (no interests and no shows) is None with the rules kept,
    because an exclusion the listener typed is worth applying either way.
    """
    parsed = await preferences.parse(
        client, text_raw, known_topics=known_topics, model=parse_model, budget=budget, setup=True
    )
    statements = list(dict.fromkeys([*parsed.interests, *shows]))
    if not statements:
        return parsed, None
    topics = {*known_topics, *arm_topics, *parsed.interest_topics}
    try:
        seed = await build_seed(client, statements, topics, model=embed_model, budget=budget)
    except Exception:
        log.exception("setup: embedding the interests failed; rules kept, profile not seeded")
        return parsed, None
    return parsed, seed


def apply_setup(
    conn: Connection,
    text_raw: str,
    parsed: Parsed,
    seed: Seed | None,
    *,
    listener_id: int = PRIMARY,
) -> None:
    """Store the answer and its rules in place of the last setup's, and seed from it."""
    preferences.retire_setup_rules(conn, listener_id=listener_id)
    preferences.store(
        conn, text_raw, parsed.rules, episode_id=None, setup=True, listener_id=listener_id
    )
    if seed is None:
        return
    save_seed(conn, seed, listener_id=listener_id)
    # Every active rule, not only this answer's: a topic excluded from the
    # feedback page is as excluded as one excluded at setup.
    excluded = excluded_topics(preferences.active_rules(conn, listener_id=listener_id))
    save_priors(
        conn,
        priors(
            {*seed.similarity, *parsed.interest_topics, *excluded},
            stated=parsed.interest_topics,
            excluded=excluded,
            similarity=seed.similarity,
        ),
        listener_id=listener_id,
    )


def interests_path() -> Path:
    return Path(os.environ.get("INTERESTS_PATH") or DEFAULT_INTERESTS_PATH)


def answers_from_markdown(markdown: str) -> tuple[str, str]:
    """The two setup answers in an interests file: the list under each question's heading.

    Only list items count, one per line; prose under a heading is commentary.
    """
    answers: dict[str, list[str]] = {WANT_HEADING: [], DONT_WANT_HEADING: []}
    current: list[str] | None = None
    for line in markdown.splitlines():
        if heading := re.match(r"^#{1,6}\s+(.*?)\s*$", line):
            current = answers.get(heading[1].casefold().replace("\u2019", "'"))
        elif current is not None and (item := re.match(r"^\s*[-*]\s+(.+?)\s*$", line)):
            current.append(f"- {item[1]}")
    return "\n".join(answers[WANT_HEADING]), "\n".join(answers[DONT_WANT_HEADING])


def default_answers(path: Path | None = None) -> tuple[str, str]:
    """The setup form's starting answers: the interests file, or blank without one."""
    try:
        return answers_from_markdown((path or interests_path()).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return "", ""


def main(argv: Sequence[str] | None = None) -> int:
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    from earbrief.db import database_url

    parser = argparse.ArgumentParser(
        prog="python -m earbrief.profile",
        description="Maintain the listener profile.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "update",
        help="recompute every listener's learned vector, topic weights and arms from thumbs",
    )
    parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    from earbrief.listeners import all_listeners

    engine = create_engine(database_url(), poolclass=NullPool)
    results: list[tuple[str, UpdateResult]] = []
    try:
        with engine.begin() as conn:
            for listener in all_listeners(conn):
                results.append((listener.name, update(conn, listener_id=listener.id)))
    finally:
        engine.dispose()
    for name, result in results:
        print(
            f"profile update ({name}): {result.rated} rated segments ({result.in_window} in "
            f"the last {LEARN_WINDOW_DAYS} days), learned vector "
            f"{'set' if result.learned else 'empty'}, {result.topics} topic weights, "
            f"{result.arms_updated} arms changed, "
            f"graduated: {', '.join(result.graduated) or 'none'}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
