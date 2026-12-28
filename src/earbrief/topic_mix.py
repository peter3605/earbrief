"""Topic changes after sign-up (EAR-B55, ``docs/specs/topic-changes.md``, decision 0035).

Saving topics records only the difference (:func:`record`). When the listener's script is
built, the worker makes sure the changed topics have vectors (:func:`ensure_vectors`), and the
script stage nudges the similarity input (:func:`apply`) and samples a removed topic's
exploration arm at the "everything else" prior (:func:`demote`). Nothing here writes the
profile, the rules or the arms. A listener with no changes, and always the primary, gets exactly
the selection and scores they got before.

A failure means the old mix, never a failed run: every database step is in a savepoint, and
logs name only the error's type, never a topic, typed text or a provider's message (EI-8).
"""

from __future__ import annotations

import datetime as dt
import logging
import math
import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace

import anyio
from sqlalchemy import Connection, text

from earbrief import preferences
from earbrief import profile as profiles
from earbrief.bandit import Arm
from earbrief.listeners import PRIMARY
from earbrief.llm import EMBEDDING_DIMS, LLMClient, TokenBudget
from earbrief.rank import Candidate, cosine

log = logging.getLogger(__name__)

#: How far one topic moves the similarity vector.
STEP = 0.35
#: The longest the added topics' nudge can be, all of them together.
MAX_ADDED = 1.0
#: What the embeddings call is assumed to cost, checked against the day's cap before it is made.
EMBED_ESTIMATE_TOKENS = 2_000
#: The longest the run waits for that call.
EMBED_TIMEOUT_S = 20.0

_CHANGES = text("""
    SELECT topic_key, change, rated_at_change, prev_rated_at_change FROM topic_changes
    WHERE listener_id = :listener ORDER BY topic_key
""")

_FRESH = text("""
    SELECT v.topic_key, v.embedding::real[] AS embedding
    FROM topic_vectors v JOIN topics t ON t.key = v.topic_key
    WHERE v.embed_model = :model AND v.source_text = t.name || ': ' || t.description
""")

_SOURCE_TEXTS = text("""
    SELECT key, name || ': ' || description FROM topics WHERE key = ANY(:keys) ORDER BY key
""")

_UPSERT_VECTOR = text("""
    INSERT INTO topic_vectors (topic_key, embed_model, source_text, embedding)
    VALUES (:key, :model, :source, CAST(:embedding AS vector))
    ON CONFLICT (topic_key) DO UPDATE SET
      embed_model = EXCLUDED.embed_model,
      source_text = EXCLUDED.source_text,
      embedding = EXCLUDED.embedding,
      created_at = now()
""")


@dataclass(frozen=True)
class Adjustment:
    """One listener's changes, ready to apply: every changed topic has a fresh vector."""

    #: (topic vector, how much of it is left) for each topic turned on.
    added: list[tuple[list[float], float]]
    #: The vector of each topic turned off, in topic key order.
    removed: list[list[float]]
    removed_keys: frozenset[str]
    #: Every catalog topic with a fresh vector.
    vectors: dict[str, list[float]]


def record(
    conn: Connection,
    listener_id: int,
    before: Collection[str],
    after: Collection[str],
    *,
    now: dt.datetime,
) -> None:
    """Record what a save turned on and off; both sets hold offered topics only.

    The caller holds the listener's row lock. A topic flipped back with nothing rated in between
    is undone: its row goes back to the change before it, or goes away if there was none, which
    restores the mix exactly.
    """
    changes = [(k, "added") for k in sorted(set(after) - set(before))]
    changes += [(k, "removed") for k in sorted(set(before) - set(after))]
    if not changes:
        return
    rated = profiles.rated_segments(conn, listener_id=listener_id)
    held = {
        row.topic_key: row for row in conn.execute(_CHANGES, {"listener": listener_id}).fetchall()
    }
    for key, change in changes:
        row = held.get(key)
        params = {"l": listener_id, "k": key, "change": change, "now": now, "rated": rated}
        if row is None:
            conn.execute(
                text("""
                    INSERT INTO topic_changes
                      (listener_id, topic_key, change, changed_at, rated_at_change)
                    VALUES (:l, :k, :change, :now, :rated)
                """),
                params,
            )
        elif row.change == change:
            continue
        elif rated > row.rated_at_change:
            conn.execute(
                text("""
                    UPDATE topic_changes
                    SET change = :change, changed_at = :now, rated_at_change = :rated,
                        prev_changed_at = changed_at, prev_rated_at_change = rated_at_change
                    WHERE listener_id = :l AND topic_key = :k
                """),
                params,
            )
        elif row.prev_rated_at_change is None:
            conn.execute(
                text("DELETE FROM topic_changes WHERE listener_id = :l AND topic_key = :k"), params
            )
        else:
            # The older change was the opposite of the row's, so it is this save's direction.
            conn.execute(
                text("""
                    UPDATE topic_changes
                    SET change = :change, changed_at = prev_changed_at,
                        rated_at_change = prev_rated_at_change,
                        prev_changed_at = NULL, prev_rated_at_change = NULL
                    WHERE listener_id = :l AND topic_key = :k
                """),
                params,
            )


def _fresh(conn: Connection, model: str) -> dict[str, list[float]]:
    return {key: list(vector) for key, vector in conn.execute(_FRESH, {"model": model}).fetchall()}


def _to_embed(conn: Connection, listener_id: int, model: str) -> list[tuple[str, str]]:
    """(key, source text) for each vector to make; empty unless a changed topic lacks one."""
    from earbrief.onboarding import onboarding_topics  # onboarding imports this module

    changed = {r.topic_key for r in conn.execute(_CHANGES, {"listener": listener_id})}
    if not changed:
        return []
    fresh = _fresh(conn, model)
    if changed <= fresh.keys():
        return []
    wanted = (changed | {t.key for t in onboarding_topics(conn)}) - fresh.keys()
    return [(k, source) for k, source in conn.execute(_SOURCE_TEXTS, {"keys": sorted(wanted)})]


def _usable(vector: Sequence[float]) -> bool:
    return len(vector) == EMBEDDING_DIMS and all(map(math.isfinite, vector)) and any(vector)


async def ensure_vectors(
    conn: Connection,
    llm: LLMClient,
    *,
    listener_id: int,
    model: str,
    budget: TokenBudget,
    fits: Callable[[int], bool],
    save: Callable[[], None],
) -> None:
    """Embed the listener's changed topics, and the offered ones, where a vector is missing.

    At most one call. ``fits`` says whether that many more tokens still fit the day's spend cap
    with the script's and TTS's reserve kept; ``save`` records the usage and commits, and is
    called whenever tokens were charged, whatever became of the vectors. Never raises for a
    provider, budget or vector failure: the next run tries again.
    """
    if listener_id == PRIMARY:
        return
    charged = False
    try:
        with conn.begin_nested():
            wanted = _to_embed(conn, listener_id, model)
        if not wanted:
            return
        if not fits(EMBED_ESTIMATE_TOKENS):
            log.warning("topic mix: no room under the spend cap for topic vectors")
            return
        budget.check()
        with anyio.fail_after(EMBED_TIMEOUT_S):
            reply = await llm.embed([source for _, source in wanted], model=model)
        budget.charge(reply.input_tokens)
        charged = True
        if len(reply.vectors) != len(wanted) or not all(map(_usable, reply.vectors)):
            raise ValueError("unusable topic vectors")
        with conn.begin_nested():
            for (key, source), vector in zip(wanted, reply.vectors, strict=True):
                conn.execute(
                    _UPSERT_VECTOR,
                    {
                        "key": key,
                        "model": model,
                        "source": source,
                        "embedding": profiles._vector_literal(vector),
                    },
                )
    except Exception as exc:
        log.warning("topic mix: no topic vectors (%s)", type(exc).__name__)
    if charged:
        save()


def adjusted(
    embedding: Sequence[float] | None,
    added: Sequence[tuple[Sequence[float], float]],
    removed: Sequence[Sequence[float]],
) -> Sequence[float] | None:
    """The similarity vector with the topic changes applied. Pure.

    A removed topic takes back only the part of the vector that points towards it, at most
    ``STEP``. The added topics push towards themselves, each scaled by its fade. When that moves
    nothing, or cancels everything, the input itself is returned.
    """
    if not added and not removed:
        return embedding
    p = list(embedding) if embedding is not None else [0.0] * EMBEDDING_DIMS
    moved = False
    for vector in removed:
        v = profiles.normalize(vector)
        back = min(STEP, max(0.0, sum(a * b for a, b in zip(p, v, strict=True))))
        if back:
            p = [a - back * b for a, b in zip(p, v, strict=True)]
            moved = True
    push = [0.0] * len(p)
    for vector, fade in added:
        v = profiles.normalize(vector)
        push = [d + STEP * fade * b for d, b in zip(push, v, strict=True)]
    length = math.sqrt(sum(d * d for d in push))
    if length:
        scale = min(1.0, MAX_ADDED / length)
        p = [a + scale * d for a, d in zip(p, push, strict=True)]
        moved = True
    # Rounding can leave a vector that should have cancelled out, which is no direction.
    if not moved or math.sqrt(sum(a * a for a in p)) < 1e-6:
        return embedding
    return profiles.normalize(p)


def _load(conn: Connection, listener_id: int, model: str) -> Adjustment | None:
    changes = conn.execute(_CHANGES, {"listener": listener_id}).fetchall()
    if not changes:
        return None
    vectors = _fresh(conn, model)
    if any(row.topic_key not in vectors for row in changes):
        return None
    rated = profiles.rated_segments(conn, listener_id=listener_id)
    added = [
        (
            vectors[r.topic_key],
            min(1.0, max(0.0, 1 - (rated - r.rated_at_change) / profiles.SEED_FADE_SEGMENTS)),
        )
        for r in changes
        if r.change == "added"
    ]
    removed = [r.topic_key for r in changes if r.change == "removed"]
    return Adjustment(added, [vectors[k] for k in removed], frozenset(removed), vectors)


def apply(
    conn: Connection, embedding: Sequence[float] | None, *, listener_id: int, model: str
) -> tuple[Sequence[float] | None, Adjustment | None]:
    """The similarity input for this listener's episode, and the changes behind it.

    ``(embedding, None)``, the input untouched, for the primary, for no changes, while a changed
    topic has no fresh vector, and after any failure.
    """
    if listener_id == PRIMARY:
        return embedding, None
    try:
        with conn.begin_nested():
            adjustment = _load(conn, listener_id, model)
            if adjustment is None:
                return embedding, None
            return adjusted(embedding, adjustment.added, adjustment.removed), adjustment
    except Exception as exc:
        log.warning("topic mix: changes not applied (%s)", type(exc).__name__)
        return embedding, None


def _words(value: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", value.casefold()))


def _typed_words(conn: Connection, listener_id: int) -> set[str]:
    """The words the listener typed at sign-up: the setup text less its headings and topics."""
    setups = [
        s for s in preferences.submissions(conn, listener_id=listener_id) if s.kind == "setup"
    ]
    if not setups:
        return set()
    names = conn.execute(text("SELECT name FROM topics")).scalars()
    skipped = tuple(f"- {name}: " for name in names)
    headings = {preferences.SETUP_WANT, preferences.SETUP_DONT_WANT}
    return _words(
        "\n".join(
            line
            for line in setups[0].text_raw.splitlines()
            if line not in headings and not line.startswith(skipped)
        )
    )


def _nearest_topic(vectors: dict[str, list[float]], stories: list[list[float]]) -> str:
    mean = [sum(column) / len(stories) for column in zip(*stories, strict=True)]
    return max(sorted(vectors), key=lambda key: cosine(mean, vectors[key]))


def demote(
    conn: Connection,
    arms: list[Arm],
    candidates: Sequence[Candidate],
    adjustment: Adjustment,
    *,
    listener_id: int,
) -> list[Arm]:
    """``arms`` with those of removed topics at the "everything else" prior, ratings kept.

    An arm belongs to the catalog topic nearest to today's candidates of its label. Only
    ``stated`` and ``adjacent`` arms move, and none whose words were typed at sign-up. In memory
    only; any failure leaves the arms as stored.
    """
    if not adjustment.removed_keys:
        return arms
    by_label: dict[str, list[list[float]]] = {}
    for c in candidates:
        if c.topic and c.embedding:
            by_label.setdefault(c.topic, []).append(c.embedding)
    try:
        with conn.begin_nested():
            priors = dict(
                conn.execute(
                    text("SELECT topic, prior FROM bandit_arms WHERE listener_id = :l"),
                    {"l": listener_id},
                ).fetchall()
            )
            typed = _typed_words(conn, listener_id)
            other = profiles.PRIORS["other"]
            out = []
            for arm in arms:
                kind = priors.get(arm.topic)
                if (
                    kind in ("stated", "adjacent")
                    and arm.topic in by_label
                    and not _words(arm.topic.replace("_", " ")) <= typed
                    and _nearest_topic(adjustment.vectors, by_label[arm.topic])
                    in adjustment.removed_keys
                ):
                    was = profiles.PRIORS[kind]
                    # The ratings part is never negative: a later setup can relabel a tried arm.
                    arm = replace(
                        arm,
                        alpha=other.alpha + max(0.0, arm.alpha - was.alpha),
                        beta=other.beta + max(0.0, arm.beta - was.beta),
                    )
                out.append(arm)
            return out
    except Exception as exc:
        log.warning("topic mix: arms left as stored (%s)", type(exc).__name__)
        return arms
