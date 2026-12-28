"""The account pages' service functions (design 18.2 and 18.11, EAR-60).

``docs/specs/account-pages.md`` and decision 0012. Routes in ``web/app.py`` call these and hold no
SQL or business logic, so the iOS API (EAR-B26) can call the same functions. Each takes the
``listener_id`` of the signed-in user and touches only that listener's rows (EI-4).

``delete_account`` removes every row of one listener and user (design 18.9, EAR-60b,
``docs/specs/account-deletion.md``, decision 0013); the audio files, the voiced texts in the cache
among them (EAR-B40, decision 0029), go through queues the worker drains
(:mod:`earbrief.audio_deletions`).

Topics reuse :mod:`earbrief.onboarding` unchanged. Nothing here logs typed text, an email, a
token or a feed URL (EI-8).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import anyio.from_thread
from sqlalchemy import Connection, text

from earbrief import feed_tokens, jobs, listeners, preferences
from earbrief.llm import LLMClient, TokenBudget
from earbrief.tts import TTSConfig

log = logging.getLogger(__name__)

#: Tokens one typed-rules submission may spend parsing. One small call.
PARSE_TOKEN_CAP = 20_000


class NotFound(LookupError):  # noqa: N818
    """The id belongs to no row of this listener's (another listener's counts as none)."""


@dataclass(frozen=True)
class EpisodeSummary:
    id: int
    episode_date: dt.date
    title: str


@dataclass(frozen=True)
class RuleGroup:
    """One submission's text and the rules parsed from it."""

    id: int
    text: str
    created_at: Any
    #: True for the answer given at sign-up or in setup.
    from_signup: bool
    #: ``(index in the stored list, rule)``; ``rule.active`` is the on/off state.
    rules: list[tuple[int, preferences.Rule]]


@dataclass(frozen=True)
class AddResult:
    #: ``empty`` and ``too-long`` store nothing. ``saved``: the text and its rules. ``no-rules``:
    #: the text, parsed to nothing. ``unparsed``: the text, the model failed or is not configured.
    status: str
    preference_id: int | None = None
    rule_count: int = 0

    @property
    def stored(self) -> bool:
        return self.preference_id is not None


def latest_episode(conn: Connection, listener_id: int) -> EpisodeSummary | None:
    """The listener's most recent published episode, or None."""
    from earbrief.publish import episode_title

    row = conn.execute(
        text("""
            SELECT id, episode_date FROM episodes
            WHERE listener_id = :l AND status = 'published'
            ORDER BY episode_date DESC, id DESC LIMIT 1
        """),
        {"l": listener_id},
    ).one_or_none()
    if row is None:
        return None
    return EpisodeSummary(row.id, row.episode_date, episode_title(row.episode_date))


def rules(conn: Connection, listener_id: int) -> list[RuleGroup]:
    """The listener's submissions with their rules and each rule's state, newest first."""
    return [
        RuleGroup(s.id, s.text_raw, s.created_at, s.kind == "setup", s.rules)
        for s in preferences.submissions(conn, listener_id=listener_id)
    ]


async def parse_rules(
    client: LLMClient | None, text_raw: str, topics: list[str], model: str
) -> list[preferences.Rule] | None:
    """The rules in ``text_raw``, or None when they could not be parsed at all."""
    if client is None:
        return None
    try:
        parsed = await preferences.parse(
            client,
            text_raw,
            known_topics=topics,
            model=model,
            budget=TokenBudget(limit=PARSE_TOKEN_CAP),
        )
    except Exception:
        # A provider outage or a spent budget must not lose what was typed: the text is saved
        # either way, and the page says it has no rules yet.
        log.exception("preferences: parse failed")
        return None
    return parsed.rules


def _run[**P, T](fn: Callable[P, Awaitable[T]], *args: P.args, **kwargs: P.kwargs) -> T:
    """Run an async call from sync code: on the event loop when in a request's worker thread
    (as ``POST /feedback`` always has), in a fresh loop otherwise (a script or a test).

    Only "not in a worker thread" falls back, and it is decided before the call is made, so an
    error raised by ``fn`` itself never runs it twice.
    """
    if _in_worker_thread():
        return anyio.from_thread.run(lambda: fn(*args, **kwargs))
    return asyncio.run(_await(fn(*args, **kwargs)))


def _in_worker_thread() -> bool:
    """True when ``anyio.from_thread.run`` has an event loop to call into."""
    try:
        anyio.from_thread.run_sync(lambda: None)
    except RuntimeError:
        return False
    return True


async def _await[T](awaitable: Awaitable[T]) -> T:
    return await awaitable


def add_rules(
    conn: Connection,
    listener_id: int,
    text_raw: str,
    *,
    llm: LLMClient | None,
    now: dt.datetime,
    model: str = "small",
    episode_id: int | None = None,
) -> AddResult:
    """Store typed text and the rules the model reads in it: ``POST /feedback``'s path.

    Empty text (after strip) and text over ``preferences.MAX_TEXT`` make no model call and store
    nothing. A failed parse stores the text with no rules. The model sees only the text and the
    known topics. ``now`` is for the caller's rate limit and kept for the iOS API's signature.
    """
    typed = text_raw.strip()
    if not typed:
        return AddResult("empty")
    if len(typed) > preferences.MAX_TEXT:
        return AddResult("too-long")
    known = preferences.known_topics(conn)
    parsed = _run(parse_rules, llm, typed, known, model)
    stored = preferences.store(
        conn, typed, parsed or [], episode_id=episode_id, listener_id=listener_id
    )
    status = "unparsed" if parsed is None else "saved" if parsed else "no-rules"
    return AddResult(status, stored, len(parsed or []))


def set_rule(
    conn: Connection, listener_id: int, preference_id: int, index: int, active: bool
) -> None:
    """Switch one of the listener's rules on or off; ``NotFound`` for anything else."""
    if not preferences.set_active(conn, preference_id, index, active, listener_id=listener_id):
        raise NotFound(preference_id)


def new_feed_link(
    conn: Connection, listener_id: int, *, now: dt.datetime, env_token: str | None = None
) -> str:
    """Issue the listener a new feed token and return it raw (shown once).

    The current token keeps working for ``feed_tokens.GRACE`` so a podcast app can be updated.
    ``env_token`` (the service's ``FEED_TOKEN``) is needed only for the primary listener's first
    rotation, where it is the token being retired.
    """
    return feed_tokens.rotate(conn, env_token, now, listener_id=listener_id).token


class CannotDelete(Exception):  # noqa: N818 - a refusal, not an error
    """``reason`` is ``admin`` (the primary listener's user) or ``busy`` (episodes are building)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


#: Tables that hang off one listener, children first. ``segments``, ``segment_ratings`` and
#: ``listen_events`` go through the listener's episodes before this list runs.
_LISTENER_TABLES = (
    "preferences",
    "episodes",
    "profile",
    "bandit_arms",
    "candidate_outcomes",
    "daily_spend",
    "pipeline_runs",
    "feed_tokens",
    "listener_topics",
    "jobs",
    "topic_changes",
)

_RETIRE_SPEND = text("""
    INSERT INTO retired_spend (episode_date, tokens, tts_characters)
    SELECT episode_date, tokens, tts_characters FROM daily_spend WHERE listener_id = :l
    ON CONFLICT (episode_date) DO UPDATE SET
      tokens = retired_spend.tokens + EXCLUDED.tokens,
      tts_characters = retired_spend.tts_characters + EXCLUDED.tts_characters
""")


def _queue_cache_keys(conn: Connection, listener: int) -> None:
    """Queue the voice-cache keys of the listener's segments, while the segments still exist.

    The queue holds hashes only (EI-8). With voice settings the keys cannot be worked out from,
    the account is deleted all the same: the cache cleanup removes the files within days.
    """
    rows = conn.execute(
        text("""
            SELECT s.kind, s.script_text, e.episode_date FROM segments s
            JOIN episodes e ON e.id = s.episode_id
            WHERE e.listener_id = :l
        """),
        {"l": listener},
    ).all()
    try:
        keys = TTSConfig.from_env().segment_cache_keys(rows)
    except Exception as exc:  # the type only: the message could quote a script
        log.warning("account deletion: voice cache not queued: %s", type(exc).__name__)
        return
    if keys:
        conn.execute(
            text(
                "INSERT INTO cache_deletions (cache_key) VALUES (:k) "
                "ON CONFLICT (cache_key) DO NOTHING"
            ),
            [{"k": k} for k in sorted(keys)],
        )


def delete_account(conn: Connection, user_id: int, *, now: dt.datetime) -> None:
    """Delete the user's listener and everything keyed by it, in the caller's transaction.

    Raises :class:`CannotDelete` and changes nothing for the admin or the primary listener's user,
    and while the episode-build lock is held elsewhere (deleting a listener mid-build would fail
    their run with a foreign-key error). The user row stays as ``deleted`` with a placeholder
    address, so the real one can sign up again. Their usage moves to ``retired_spend`` so the day's
    global spend never drops, and their episode ids queue in ``audio_deletions`` for the worker.
    ``raw_items`` is never touched (EI-7). The log line carries ids and a count only (EI-8).

    The build lock is transaction-scoped, so it is held until the caller's transaction commits or
    rolls back: no build can start between the deletes and the commit. ``conn`` must therefore be
    in a transaction, not AUTOCOMMIT.
    """
    user = conn.execute(
        text("SELECT is_admin, listener_id FROM users WHERE id = :u"), {"u": user_id}
    ).one_or_none()
    if user is None or user.is_admin or user.listener_id in (None, listeners.PRIMARY):
        raise CannotDelete("admin")
    got = conn.execute(
        text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": jobs.EPISODE_BUILD_LOCK}
    ).scalar()
    if not got:
        raise CannotDelete("busy")
    listener, count = _delete_rows(conn, user_id)
    log.info("account deleted: user %d, listener-%d, %d episodes", user_id, listener, count)


def _delete_rows(conn: Connection, user_id: int) -> tuple[int, int]:
    """The deletes of :func:`delete_account`; returns ``(listener id, episode count)``."""
    row = conn.execute(
        text("SELECT listener_id FROM users WHERE id = :u FOR UPDATE"), {"u": user_id}
    ).one()
    listener = row.listener_id
    if listener in (None, listeners.PRIMARY):  # a second request that waited behind a deletion
        raise CannotDelete("admin")
    conn.execute(text("SELECT 1 FROM listeners WHERE id = :l FOR UPDATE"), {"l": listener})
    p = {"l": listener, "u": user_id}
    placeholder = f"deleted-{secrets.token_hex(16)}@deleted.invalid"
    conn.execute(_RETIRE_SPEND, p)
    conn.execute(
        text("""
            INSERT INTO audio_deletions (episode_id)
            SELECT id FROM episodes WHERE listener_id = :l
            ON CONFLICT DO NOTHING
        """),
        p,
    )
    count = conn.execute(
        text("SELECT count(*) FROM episodes WHERE listener_id = :l"), p
    ).scalar_one()
    mine = "SELECT id FROM episodes WHERE listener_id = :l"
    conn.execute(
        text(
            "DELETE FROM segment_ratings WHERE segment_id IN "
            f"(SELECT id FROM segments WHERE episode_id IN ({mine}))"
        ),
        p,
    )
    conn.execute(text(f"DELETE FROM listen_events WHERE episode_id IN ({mine})"), p)
    conn.execute(text("DELETE FROM app_listen_events WHERE listener_id = :l"), p)
    _queue_cache_keys(conn, listener)
    conn.execute(text(f"DELETE FROM segments WHERE episode_id IN ({mine})"), p)
    for table in _LISTENER_TABLES:
        conn.execute(text(f"DELETE FROM {table} WHERE listener_id = :l"), p)
    conn.execute(text("DELETE FROM signin_links WHERE user_id = :u"), p)
    conn.execute(text("DELETE FROM sessions WHERE user_id = :u"), p)
    conn.execute(
        text("""
            UPDATE users SET status = 'deleted', listener_id = NULL, requested_topics = '{}',
              email = :email, apple_sub = NULL
            WHERE id = :u
        """),
        {**p, "email": placeholder},
    )
    conn.execute(text("DELETE FROM listeners WHERE id = :l"), p)
    return listener, count
