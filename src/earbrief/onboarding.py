"""Onboarding: pick topics and say anything more, then subscribe (design 18.5, EAR-58, EAR-B44).

The service functions behind ``/onboarding/*`` (docs/specs/onboarding.md, decision 0010). Routes
stay thin and the iOS API reuses these. Every function takes the listener id from the caller,
which is always the session user's own (EI-4).

The chosen topics are stored in ``listener_topics`` and their names and descriptions open the
text that seeds the profile through the same path ``/setup`` uses. Changes made after sign-up
reach the ranking through :mod:`earbrief.topic_mix`. Beta and ``local`` topics are never offered.
"""

from __future__ import annotations

import datetime as dt
import logging
import math
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from urllib.parse import quote

from sqlalchemy import Connection, text

from earbrief import feed_tokens, jobs, listeners, opml, preferences, topic_mix, topics
from earbrief import profile as profiles
from earbrief.account import _run
from earbrief.llm import LLMClient, TokenBudget

log = logging.getLogger(__name__)

#: Tokens one setup answer may spend: one parse and one embeddings call.
SETUP_TOKEN_CAP = 40_000
#: The most interest statements an import may leave a profile with.
MAX_INTERESTS = 300

#: Opens a connection in a transaction that commits on exit: ``engine.begin``.
Transactions = Callable[[], AbstractContextManager[Connection]]

#: Place names for the region codes in ``config/topics.yaml``; an unknown code shows as itself.
REGION_NAMES = {"dc": "Washington, DC"}


class OnboardingError(ValueError):
    """``args[0]`` is a short code: ``no-topics``; from ``submit_about`` ``time-zone`` or
    ``opml`` too; from ``import_shows`` ``opml``, ``no-shows``, ``unavailable`` or ``gone``."""


@dataclass(frozen=True)
class OfferedTopic:
    key: str
    name: str
    description: str
    region: str | None


@dataclass(frozen=True)
class TopicCard:
    """A topic as step 1 shows it: the catalog file's short text and section colour."""

    about: str | None
    section: str | None


def topic_cards() -> dict[str, TopicCard]:
    """Card text and colour by topic key, from ``config/topics.yaml`` (EAR-B44).

    Empty when the file cannot be read or is invalid, so the page shows descriptions on neutral
    cards and never fails for it (EI-11).
    """
    catalog = topics.load_best_effort() or []
    return {t.key: TopicCard(t.about, t.section) for t in catalog}


def region_name(region: str) -> str:
    return REGION_NAMES.get(region, region)


def is_started(conn: Connection, listener_id: int) -> bool:
    return (
        conn.execute(
            text("SELECT started_at IS NOT NULL FROM listeners WHERE id = :l"), {"l": listener_id}
        ).scalar()
        is True
    )


def needs_onboarding(conn: Connection, user_id: int) -> bool:
    """True when the user has a listener that onboarding has not started yet."""
    return (
        conn.execute(
            text("""
                SELECT l.started_at IS NULL FROM users u JOIN listeners l ON l.id = u.listener_id
                WHERE u.id = :u
            """),
            {"u": user_id},
        ).scalar()
        is True
    )


def topic_groups(
    conn: Connection,
) -> tuple[list[OfferedTopic], list[tuple[str, list[OfferedTopic]]]]:
    """The offered topics, and the region ones grouped under their region's name."""
    offered = onboarding_topics(conn)
    regions: dict[str, list[OfferedTopic]] = {}
    for topic in offered:
        if topic.region:
            regions.setdefault(region_name(topic.region), []).append(topic)
    return offered, list(regions.items())


def onboarding_topics(conn: Connection) -> list[OfferedTopic]:
    """The topics a listener may choose: enabled, not beta, not local, in catalog order."""
    rows = conn.execute(
        text("""
            SELECT key, name, description, region FROM topics
            WHERE enabled AND NOT beta AND NOT local ORDER BY position
        """)
    ).all()
    return [OfferedTopic(*row) for row in rows]


def requested_topics(conn: Connection, user_id: int) -> list[str]:
    """The topics the user asked for on the waitlist."""
    value = conn.execute(
        text("SELECT requested_topics FROM users WHERE id = :u"), {"u": user_id}
    ).scalar()
    return list(value or [])


def saved_keys(conn: Connection, listener_id: int) -> list[str]:
    return list(
        conn.execute(
            text("""
                SELECT lt.topic_key FROM listener_topics lt JOIN topics t ON t.key = lt.topic_key
                WHERE lt.listener_id = :l ORDER BY t.position
            """),
            {"l": listener_id},
        ).scalars()
    )


def lock_listener(conn: Connection, listener_id: int) -> bool:
    """Lock the listener's row until commit and say whether onboarding already started it.

    A double submit waits here for the first request, then finds the listener started. Two saves
    and account deletion wait here too. ``NO KEY UPDATE`` and not ``UPDATE``: the worker's
    uncommitted ``episodes`` row holds a foreign-key lock on this row for as long as a script
    takes, and a save must not wait for that (EAR-B55).
    """
    return (
        conn.execute(
            text("SELECT started_at IS NOT NULL FROM listeners WHERE id = :l FOR NO KEY UPDATE"),
            {"l": listener_id},
        ).scalar()
        is True
    )


def chosen_topics(conn: Connection, listener_id: int) -> list[OfferedTopic]:
    """The listener's saved topics with their names and descriptions, in catalog order."""
    rows = conn.execute(
        text("""
            SELECT t.key, t.name, t.description, t.region
            FROM listener_topics lt JOIN topics t ON t.key = lt.topic_key
            WHERE lt.listener_id = :l ORDER BY t.position
        """),
        {"l": listener_id},
    ).all()
    return [OfferedTopic(*row) for row in rows]


def save_topics(
    conn: Connection, listener_id: int, keys: Sequence[str], *, now: dt.datetime
) -> list[str]:
    """Replace the listener's chosen topics with the offered ones among ``keys``.

    Raises ``OnboardingError("no-topics")`` when none is offered; nothing changes then. For a
    started listener other than the primary, what the save turns on or off is recorded for the
    next episode (:mod:`earbrief.topic_mix`); no model is called.
    """
    # Locked before reading the old list, so two saves cannot both diff against it.
    started = lock_listener(conn, listener_id)
    offered = [t.key for t in onboarding_topics(conn)]
    wanted = set(keys)
    valid = [k for k in offered if k in wanted]
    if not valid:
        raise OnboardingError("no-topics")
    before = set(saved_keys(conn, listener_id)).intersection(offered)
    conn.execute(text("DELETE FROM listener_topics WHERE listener_id = :l"), {"l": listener_id})
    for key in valid:
        conn.execute(
            text("""
                INSERT INTO listener_topics (listener_id, topic_key, chosen_at)
                VALUES (:l, :k, :now)
            """),
            {"l": listener_id, "k": key, "now": now},
        )
    if started and listener_id != listeners.PRIMARY:
        topic_mix.record(conn, listener_id, before, valid, now=now)
    return valid


def seed_text(topics: Sequence[OfferedTopic], want: str, dont_want: str) -> str:
    """The text that seeds the profile: a line per chosen topic, then what the listener typed.

    Cut to ``preferences.MAX_SETUP_TEXT`` by trimming the typed "want" first, then the typed
    "don't want". The topic lines are never cut: 25 topics fit well inside the limit.
    """
    lines = "\n".join(f"- {t.name}: {t.description}" for t in topics)
    # What the text costs before any typed words, with the "don't want" line break counted.
    room = preferences.MAX_SETUP_TEXT - (len(preferences.setup_text(lines, "x")) - 1)
    typed_dont = dont_want.strip()[: max(room, 0)].rstrip()
    # Two newlines join the topic lines to the typed text.
    typed_want = want.strip()[: max(room - len(typed_dont) - 2, 0)].rstrip()
    head = f"{lines}\n\n{typed_want}" if typed_want else lines
    return preferences.setup_text(head, typed_dont)


def finish(conn: Connection, listener_id: int, *, now: dt.datetime) -> str:
    """Start the listener and issue their feed token; return the raw token (shown once).

    Called for an already started listener it only rotates the token, which is the "new feed
    link" path: the old token keeps working for ``feed_tokens.GRACE``.
    """
    conn.execute(
        text("UPDATE listeners SET started_at = :now WHERE id = :l AND started_at IS NULL"),
        {"now": now, "l": listener_id},
    )
    return feed_tokens.rotate(conn, None, now, listener_id=listener_id).token


def complete(
    conn: Connection,
    listener_id: int,
    text_raw: str,
    result: tuple[preferences.Parsed, profiles.Seed | None] | None,
    *,
    now: dt.datetime,
) -> str:
    """Store what the model made of the seed text, start the listener, return the raw token.

    The ``/setup`` rule: no result (a failed parse) keeps the text with no rules; a parse with a
    failed embed keeps the rules with no seed. A model failure never stops onboarding.

    The listener's row is locked first: a double submit waits for the first request to commit,
    then finds the listener started, stores no second setup row and does not seed again. It still
    returns a working token (EAR-59).
    """
    if lock_listener(conn, listener_id):
        return finish(conn, listener_id, now=now)
    if result is None:
        preferences.store(conn, text_raw, [], episode_id=None, setup=True, listener_id=listener_id)
    else:
        parsed, seed = result
        profiles.apply_setup(conn, text_raw, parsed, seed, listener_id=listener_id)
    return finish(conn, listener_id, now=now)


async def interpret_setup(
    client: LLMClient | None,
    text_raw: str,
    known_topics: list[str],
    arm_topics: list[str],
    *,
    parse_model: str,
    embed_model: str,
    shows: list[str],
) -> tuple[preferences.Parsed, profiles.Seed | None] | None:
    """The parsed setup answer and its seed, or None when it could not be parsed.

    None for no client or any model error; the log line never holds the text (EI-8).
    """
    if client is None:
        return None
    try:
        return await profiles.interpret_setup(
            client,
            text_raw,
            known_topics=known_topics,
            arm_topics=arm_topics,
            parse_model=parse_model,
            embed_model=embed_model,
            budget=TokenBudget(limit=SETUP_TOKEN_CAP),
            shows=shows,
        )
    except Exception:
        log.exception("setup: parse failed")
        return None


def submit_about(
    conn: Connection,
    listener_id: int,
    *,
    want: str,
    dont_want: str,
    opml_data: bytes | None,
    time_zone: str,
    llm: LLMClient | None,
    parse_model: str,
    embed_model: str,
    first_episode_jobs: bool,
    now: dt.datetime,
) -> str:
    """What the listener wants, an optional OPML export (the API only) and a zone. Returns the raw
    feed token, shown once.

    Raises ``OnboardingError`` (``time-zone``, ``opml``, ``no-topics``) before anything is
    written. The started check and the rate limit belong to the caller, before this runs
    (docs/specs/api.md, B26c). A model failure never stops onboarding (EI-11).
    """
    if not listeners.valid_time_zone(time_zone):
        raise OnboardingError("time-zone")
    shows: list[str] = []
    if opml_data:
        try:
            shows = opml.statements(opml.parse(opml_data))
        except opml.OPMLError as exc:
            log.info("onboarding: OPML upload refused: %s", exc)
            raise OnboardingError("opml") from None
    chosen = chosen_topics(conn, listener_id)
    if not chosen:
        raise OnboardingError("no-topics")
    text_raw = seed_text(chosen, want, dont_want)
    result = _run(
        interpret_setup,
        llm,
        text_raw,
        preferences.known_topics(conn),
        profiles.arm_topics(conn, listener_id=listener_id),
        parse_model=parse_model,
        embed_model=embed_model,
        shows=shows,
    )
    listeners.set_time_zone(conn, listener_id, time_zone)
    token = complete(conn, listener_id, text_raw, result, now=now)
    if first_episode_jobs:
        jobs.enqueue_first_episode(conn, listener_id, now=now)
    return token


def _missing(stored: Sequence[str], statements: Sequence[str]) -> list[str]:
    """The statements not already in ``stored`` (casefold), each once, as far as the cap allows."""
    seen = {statement.casefold() for statement in stored}
    new: list[str] = []
    for statement in statements:
        if statement.casefold() not in seen:
            seen.add(statement.casefold())
            new.append(statement)
    return new[: max(MAX_INTERESTS - len(stored), 0)]


def _interests(current: profiles.Profile | None) -> list[str]:
    return list(current.interests) if current else []


def _merged_seed(
    current: profiles.Profile | None, shows: Sequence[str], seed: profiles.Seed
) -> tuple[profiles.Seed | None, int]:
    """The seed to save when another file was imported during this one's model call.

    ``seed`` covers what was stored before the call plus this file's additions; ``shows`` are all
    the file's statements, and the stored list is now ``current``'s. Returns the seed (None when
    nothing is left to add) and how many statements it adds. The vector is an estimate, not a
    second model call (decision 0037):
    ``normalize(n * r * s + sum(v))``, where ``r``, the length of the plain mean of this call's
    vectors, stands in for the length ``s`` had before it was stored at length 1.
    """
    vectors = {
        statement.casefold(): vector
        for statement, vector in zip(seed.interests, seed.statement_vectors, strict=True)
    }
    stored = _interests(current)
    # A show the cap kept out of the call has no vector and stays out.
    adding = _missing(stored, [s for s in shows if s.casefold() in vectors])
    if not adding:
        return None, 0
    final = [*stored, *adding]
    if current is None or current.seed_embedding is None:
        vector = profiles.seed_vector(
            [vectors[s.casefold()] for s in final if s.casefold() in vectors]
        )
    else:
        columns = list(zip(*seed.statement_vectors, strict=True))
        r = math.hypot(*(sum(column) / len(column) for column in columns))
        added = zip(*(vectors[s.casefold()] for s in adding), strict=True)
        vector = profiles.normalize(
            [
                len(stored) * r * old + sum(column)
                for old, column in zip(current.seed_embedding, added, strict=True)
            ]
        )
    return profiles.Seed(final, vector, {}), len(adding)


def import_shows(
    transactions: Transactions,
    listener_id: int,
    data: bytes,
    *,
    llm: LLMClient | None,
    embed_model: str,
) -> int:
    """Add the shows of an OPML export to a started listener's interests; return how many.

    One embeddings call and nothing else: rules, bandit arms, ratings, the learned vector and
    topics are not touched (docs/specs/your-mix.md). Read, embed and merge are separate
    transactions, so no lock is held during the model call and a file imported meanwhile is kept
    (EAR-B57, decision 0037). Raises ``OnboardingError`` (``opml``, ``no-shows``,
    ``unavailable``, ``gone``) with nothing stored. Titles are never logged (EI-8).
    """
    try:
        shows = opml.parse(data[: opml.MAX_OPML_BYTES + 1])
    except opml.OPMLError:
        log.info("import: OPML upload refused")
        raise OnboardingError("opml") from None
    if not shows:
        raise OnboardingError("no-shows")
    with transactions() as conn:
        stored = _interests(profiles.load(conn, listener_id=listener_id))
    new = _missing(stored, opml.statements(shows))
    if not new:
        return 0
    if llm is None:
        raise OnboardingError("unavailable")
    try:
        seed = _run(
            profiles.build_seed,
            llm,
            [*stored, *new],
            (),
            model=embed_model,
            budget=TokenBudget(limit=SETUP_TOKEN_CAP),
        )
    except Exception as exc:
        # The type only: a provider's message can repeat what it was sent (EI-8).
        log.warning("import: embedding failed (%s)", type(exc).__name__)
        raise OnboardingError("unavailable") from None
    added = len(new)
    with transactions() as conn:
        if not lock_listener(conn, listener_id):
            raise OnboardingError("gone")
        current = profiles.load(conn, listener_id=listener_id)
        merged: profiles.Seed | None = seed
        if _interests(current) != stored:
            merged, added = _merged_seed(current, opml.statements(shows), seed)
        if merged is not None:
            profiles.save_seed(conn, merged, listener_id=listener_id, keep_seeded_at=True)
    log.info("import: added %d of %d shows", added, len(shows))
    return added


def prechecked(conn: Connection, user_id: int, listener_id: int) -> set[str]:
    """The topic boxes that start checked on step 1.

    Saved choices if any (region ones too, the user chose them); otherwise the waitlist requests
    that are offered and not region topics, because a region topic is always opt-in (18.4).
    """
    saved = saved_keys(conn, listener_id)
    if saved:
        return set(saved)
    plain = {t.key for t in onboarding_topics(conn) if not t.region}
    return plain & set(requested_topics(conn, user_id))


def _without_scheme(url: str) -> str:
    return url.split("://", 1)[-1]


def app_links(feed_url: str) -> list[tuple[str, str]]:
    """``(app name, href)`` one-tap subscribe links. Formats are unverified until tried on a
    device (docs/checklists/after-merge.md)."""
    return [
        ("Apple Podcasts", "podcast://" + _without_scheme(feed_url)),
        ("Overcast", "overcast://x-callback-url/add?url=" + quote(feed_url, safe="")),
        ("Pocket Casts", "pktc://subscribe/" + _without_scheme(feed_url)),
    ]
