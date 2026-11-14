"""The listener profile, and seeding it from the setup conversation (design section 9.0).

On day one there is no listening data, so the profile is seeded from what the
listener said they want:

- **The seed vector** is ``normalize(mean(embed(s) for s in interest_statements))``.
  The statements are phrases from the setup answer, which goes through the same
  parser as typed feedback (:mod:`earbrief.preferences`, ``setup=True``).
- **The blend.** Once listening data arrives, ranking uses
  ``normalize(seed_weight · seed + (1 - seed_weight) · learned)`` with
  ``seed_weight = max(0, 1 - completed / 60)``: the seed fades out over about
  sixty completed segments. :func:`blend` is that formula, for setup now and the
  nightly update later.
- **Informed bandit priors** instead of a flat ``Beta(1, 1)``: a stated interest
  starts at ``Beta(3, 1)``, a topic adjacent to one at ``Beta(1, 1)``, everything
  else at ``Beta(1, 3)``, and an excluded topic is disabled.

Typed rules are never touched here. The profile shapes the similarity term;
rules apply on top of the score, and a later setup only switches the earlier
setup's rules off (:func:`earbrief.preferences.retire_setup_rules`).
"""

from __future__ import annotations

import logging
import math
import os
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Connection, text

from earbrief import preferences
from earbrief.llm import EMBEDDING_DIMS, LLMClient, TokenBudget
from earbrief.preferences import Parsed, Rule, snake
from earbrief.rank import cosine

log = logging.getLogger(__name__)

#: The listener's written interests (EAR-06), which pre-fill the setup form.
DEFAULT_INTERESTS_PATH = Path(__file__).resolve().parents[2] / "config" / "interests.md"
#: The headings in that file whose lists answer the two setup questions.
WANT_HEADING = "what i want to hear most mornings"
DONT_WANT_HEADING = "what i don't want"

#: Completed segments at which the seed has faded out entirely (section 9.0).
SEED_FADE_SEGMENTS = 60
#: A topic whose label is at least this similar to some interest statement is
#: "adjacent to a stated interest". A starting point: calibrate it against the
#: live embedding model (EAR-34) by checking which arms land where.
ADJACENT_COSINE = 0.5


def seed_weight(completed: int) -> float:
    """How much of the profile is still the seed: ``max(0, 1 - completed / 60)``."""
    return max(0.0, 1.0 - completed / SEED_FADE_SEGMENTS)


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
    seed: Sequence[float] | None, learned: Sequence[float] | None, completed: int
) -> list[float] | None:
    """The profile ranking uses: the seed faded into the learned vector.

    Either vector alone is the profile. Neither is no profile, and ranking then
    spreads the similarity weight over the other terms (section 9.0, point 7).
    """
    if seed is None:
        return None if learned is None else normalize(learned)
    if learned is None:
        return normalize(seed)
    w = seed_weight(completed)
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
    return Seed(list(interests), seed_vector(statement_vectors), similarity)


# ── Database ───────────────────────────────────────────────────────────────


def _vector_literal(vector: Sequence[float] | None) -> str | None:
    return None if vector is None else "[" + ",".join(repr(float(x)) for x in vector) + "]"


@dataclass(frozen=True)
class Profile:
    embedding: list[float] | None
    seed_embedding: list[float] | None
    learned_embedding: list[float] | None
    interests: list[str]
    seeded_at: object


_LOAD = text("""
    SELECT embedding::real[] AS embedding, seed_embedding::real[] AS seed_embedding,
           learned_embedding::real[] AS learned_embedding, interests, seeded_at
    FROM profile WHERE listener_id = 1
""")


def load(conn: Connection) -> Profile | None:
    row = conn.execute(_LOAD).mappings().first()
    if row is None:
        return None
    return Profile(
        embedding=row["embedding"],
        seed_embedding=row["seed_embedding"],
        learned_embedding=row["learned_embedding"],
        interests=list(row["interests"]),
        seeded_at=row["seeded_at"],
    )


def embedding(conn: Connection) -> list[float] | None:
    """The vector ranking compares stories to, or None when there is no profile."""
    profile = load(conn)
    return None if profile is None else profile.embedding


def completed_segments(conn: Connection) -> int:
    """Story segments the listener has completed: what the seed fades against.

    Only stories count: finishing the open or the traffic and weather says
    nothing about which topics the listener wants.
    """
    return conn.execute(
        text("""
            SELECT count(DISTINCT e.segment_id) FROM listen_events e
            JOIN segments s ON s.id = e.segment_id
            WHERE e.event = 'complete' AND s.kind = 'story'
        """)
    ).scalar_one()


_SAVE_SEED = text("""
    INSERT INTO profile (listener_id, embedding, seed_embedding, interests, seeded_at, updated_at)
    VALUES (1, CAST(:embedding AS vector), CAST(:seed AS vector), :interests, now(), now())
    ON CONFLICT (listener_id) DO UPDATE SET
      embedding = EXCLUDED.embedding,
      seed_embedding = EXCLUDED.seed_embedding,
      interests = EXCLUDED.interests,
      seeded_at = EXCLUDED.seeded_at,
      updated_at = EXCLUDED.updated_at
""")

# An arm that has been tried keeps its posterior: setup restates the listener's
# interests, it does not erase what listening taught. Its label and its
# disabled flag still follow the new answer.
_SEED_ARM = text("""
    INSERT INTO bandit_arms (topic, alpha, beta, prior, disabled)
    VALUES (:topic, :alpha, :beta, :prior, :disabled)
    ON CONFLICT (topic) DO UPDATE SET
      alpha = CASE WHEN bandit_arms.trials = 0 THEN EXCLUDED.alpha ELSE bandit_arms.alpha END,
      beta = CASE WHEN bandit_arms.trials = 0 THEN EXCLUDED.beta ELSE bandit_arms.beta END,
      prior = EXCLUDED.prior,
      disabled = EXCLUDED.disabled,
      updated_at = now()
""")


def arm_topics(conn: Connection) -> list[str]:
    return list(conn.execute(text("SELECT topic FROM bandit_arms ORDER BY topic")).scalars())


def save_seed(conn: Connection, seed: Seed) -> list[float] | None:
    """Store the seed and the blended profile. Returns the blend."""
    current = load(conn)
    learned = current.learned_embedding if current else None
    blended = blend(seed.vector, learned, completed_segments(conn))
    conn.execute(
        _SAVE_SEED,
        {
            "embedding": _vector_literal(blended),
            "seed": _vector_literal(seed.vector),
            "interests": seed.interests,
        },
    )
    return blended


def save_priors(conn: Connection, arm_priors: Mapping[str, Prior]) -> None:
    for topic, prior in sorted(arm_priors.items()):
        conn.execute(
            _SEED_ARM,
            {
                "topic": topic,
                "alpha": prior.alpha,
                "beta": prior.beta,
                "prior": prior.kind,
                "disabled": prior.disabled,
            },
        )


def arms(conn: Connection) -> list[dict]:
    """Every arm, for the setup page: stated first, then by topic."""
    rows = conn.execute(
        text("""
            SELECT topic, alpha::float AS alpha, beta::float AS beta, trials, prior, disabled
            FROM bandit_arms
            ORDER BY array_position(ARRAY['stated','adjacent','other','excluded'], prior), topic
        """)
    ).mappings()
    return [dict(r) for r in rows]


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


def apply_setup(conn: Connection, text_raw: str, parsed: Parsed, seed: Seed | None) -> None:
    """Store the answer and its rules in place of the last setup's, and seed from it."""
    preferences.retire_setup_rules(conn)
    preferences.store(conn, text_raw, parsed.rules, episode_id=None, setup=True)
    if seed is None:
        return
    save_seed(conn, seed)
    # Every active rule, not only this answer's: a topic excluded from the
    # feedback page is as excluded as one excluded at setup.
    excluded = excluded_topics(preferences.active_rules(conn))
    save_priors(
        conn,
        priors(
            {*seed.similarity, *parsed.interest_topics, *excluded},
            stated=parsed.interest_topics,
            excluded=excluded,
            similarity=seed.similarity,
        ),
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
