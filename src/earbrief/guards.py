"""The two alarms of design section 11: the daily spend cap and the missed publish.

**Spend cap.** :class:`SpendGuard` is checked immediately before each paid stage
(normalize, script, TTS). If the day's spend so far plus that stage's estimate
is over ``DAILY_SPEND_CAP_CENTS``, the run stops before the stage starts.

The day's usage is stored in ``daily_spend`` at every checkpoint, because the
in-memory budgets reset with each process and a day retried in a loop would
otherwise never reach the cap. Usage since the last checkpoint is lost if the
process is killed. For TTS that costs nothing on the retry, since audio already
paid for is a cache hit, which is also why the TTS estimate leaves cached
segments out.

**Missed publish.** ``python -m earbrief.guards check-published`` is run by the
scheduler at 06:00 and sends one ntfy notification unless the day's episode is
``published``, the only status the run treats as final.

With ``DELIVERY_BY_TIME_ZONE`` on, ``check-published`` (without ``--date``) and
``check-published --tick`` run hourly and name each listener whose local 06:00 hour has come
without a published episode (EAR-B32b, :func:`check_tick`); off, ``--tick`` does nothing.

Exit status of the check: 0 when it ran (alert sent or not needed), 1 when the
alert could not be delivered or the database could not be read, 2 when
``NTFY_TOPIC`` is unset. A broken alarm must not look like a quiet morning.

The topic name is the only access control on ntfy, so it is a secret: errors
here never include the URL.
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import math
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass

import anyio
import httpx
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from earbrief import delivery
from earbrief.db import database_url
from earbrief.ingest import new_client
from earbrief.listeners import PRIMARY, all_listeners
from earbrief.llm import TokenBudget
from earbrief.tts import CharacterBudget, TTSConfig

log = logging.getLogger(__name__)

#: ``PipelineError.stage`` when the run was halted by the cap.
SPEND_CAP_STAGE = "spend_cap"
#: ``pipeline_runs.outcome`` of a listener the global daily cap kept from starting (EAR-56).
GLOBAL_CAP_STAGE = "global_spend_cap"

#: $10 a month (design section 13) over 30 days.
DEFAULT_SPEND_CAP_CENTS = 33
#: Deliberately high, so the cap trips early rather than late: at the volumes
#: below and about 6,300 characters of audio, an ordinary day comes to about 27
#: cents. The live OpenAI mix (EAR-34) is ~100 cents per million tokens blended
#: and tts-1 is 1.5 cents per thousand characters; set those in the environment.
DEFAULT_CENTS_PER_MILLION_TOKENS = 200.0
DEFAULT_CENTS_PER_THOUSAND_CHARACTERS = 3.0
#: The expected volumes of design section 13, for a stage not yet run.
DEFAULT_NORMALIZE_TOKENS = 30_000
DEFAULT_SCRIPT_TOKENS = 10_000

DEFAULT_NTFY_SERVER = "https://ntfy.sh"

_LOAD_SPEND = text("""
    SELECT tokens, tts_characters FROM daily_spend
    WHERE listener_id = :listener AND episode_date = :date
""")

_ADD_SPEND = text("""
    INSERT INTO daily_spend (listener_id, episode_date, tokens, tts_characters)
    VALUES (:listener, :date, :tokens, :characters)
    ON CONFLICT (listener_id, episode_date) DO UPDATE SET
      tokens = daily_spend.tokens + EXCLUDED.tokens,
      tts_characters = daily_spend.tts_characters + EXCLUDED.tts_characters
""")

# After a rollback (:func:`set_spend`): the row as it should now stand, not an addition to it.
_SET_SPEND = text("""
    INSERT INTO daily_spend (listener_id, episode_date, tokens, tts_characters)
    VALUES (:listener, :date, :tokens, :characters)
    ON CONFLICT (listener_id, episode_date) DO UPDATE SET
      tokens = EXCLUDED.tokens, tts_characters = EXCLUDED.tts_characters
""")

_RAISE_SPEND = text("""
    INSERT INTO daily_spend (listener_id, episode_date, tokens, tts_characters)
    VALUES (:listener, :date, :tokens, :characters)
    ON CONFLICT (listener_id, episode_date) DO UPDATE SET
      tokens = GREATEST(daily_spend.tokens, EXCLUDED.tokens),
      tts_characters = GREATEST(daily_spend.tts_characters, EXCLUDED.tts_characters)
""")

# Deleted listeners' usage stays in the day's total (EAR-60b, design 18.9).
_GLOBAL_SPEND = text("""
    SELECT
      COALESCE((SELECT SUM(tokens) FROM daily_spend WHERE episode_date = :date), 0)
        + COALESCE((SELECT SUM(tokens) FROM retired_spend WHERE episode_date = :date), 0),
      COALESCE((SELECT SUM(tts_characters) FROM daily_spend WHERE episode_date = :date), 0)
        + COALESCE((SELECT SUM(tts_characters) FROM retired_spend WHERE episode_date = :date), 0)
""")

_SET_COST = text("""
    UPDATE episodes SET cost_cents = :cents
    WHERE listener_id = :listener AND episode_date = :date
""")

_SEGMENT_TEXTS = text("""
    SELECT s.kind, s.script_text FROM segments s
    JOIN episodes e ON e.id = s.episode_id
    WHERE e.listener_id = :listener AND e.episode_date = :date
""")

_EPISODE_STATUS = text("""
    SELECT status FROM episodes WHERE listener_id = :listener AND episode_date = :date
""")

# True for a listener who started after that date's morning run did: they were not in it, and
# their first episode is the first-episode job's (EAR-59). No marker row: not late, as before.
_JOINED_AFTER_RUN = text("""
    SELECT l.started_at > m.started_at
    FROM listeners l JOIN morning_runs m ON m.episode_date = :date
    WHERE l.id = :listener
""")


class SpendCapExceededError(RuntimeError):
    """The next paid stage would take the day over its cap."""


@dataclass(frozen=True)
class SpendConfig:
    cap_cents: int = DEFAULT_SPEND_CAP_CENTS
    cents_per_million_tokens: float = DEFAULT_CENTS_PER_MILLION_TOKENS
    cents_per_thousand_characters: float = DEFAULT_CENTS_PER_THOUSAND_CHARACTERS
    normalize_tokens: int = DEFAULT_NORMALIZE_TOKENS
    script_tokens: int = DEFAULT_SCRIPT_TOKENS

    @classmethod
    def from_env(cls) -> SpendConfig:
        return cls(
            cap_cents=int(os.environ.get("DAILY_SPEND_CAP_CENTS") or DEFAULT_SPEND_CAP_CENTS),
            cents_per_million_tokens=float(
                os.environ.get("LLM_CENTS_PER_MILLION_TOKENS") or DEFAULT_CENTS_PER_MILLION_TOKENS
            ),
            cents_per_thousand_characters=float(
                os.environ.get("TTS_CENTS_PER_THOUSAND_CHARACTERS")
                or DEFAULT_CENTS_PER_THOUSAND_CHARACTERS
            ),
        )

    def cents(self, tokens: int = 0, characters: int = 0) -> float:
        return (
            tokens * self.cents_per_million_tokens / 1_000_000
            + characters * self.cents_per_thousand_characters / 1_000
        )


@dataclass
class SpendGuard:
    """One run's view of the day's spend: earlier runs' usage plus this run's."""

    config: SpendConfig
    episode_date: dt.date
    tokens: TokenBudget
    characters: CharacterBudget
    earlier_tokens: int = 0
    earlier_characters: int = 0
    _saved_tokens: int = 0
    _saved_characters: int = 0
    listener_id: int = PRIMARY

    @classmethod
    def load(
        cls,
        conn: Connection,
        *,
        config: SpendConfig,
        episode_date: dt.date,
        tokens: TokenBudget,
        characters: CharacterBudget,
        listener_id: int = PRIMARY,
    ) -> SpendGuard:
        row = conn.execute(
            _LOAD_SPEND, {"listener": listener_id, "date": episode_date}
        ).one_or_none()
        earlier_tokens, earlier_characters = row if row is not None else (0, 0)
        return cls(
            config,
            episode_date,
            tokens,
            characters,
            earlier_tokens,
            earlier_characters,
            listener_id=listener_id,
        )

    @property
    def spent_cents(self) -> float:
        return self.config.cents(
            self.earlier_tokens + self.tokens.used,
            self.earlier_characters + self.characters.used,
        )

    def check(self, stage: str, *, tokens: int = 0, characters: int = 0) -> None:
        """Raise when ``stage``, at the given estimate, would exceed the cap."""
        projected = self.spent_cents + self.config.cents(tokens, characters)
        if projected > self.config.cap_cents:
            raise SpendCapExceededError(
                f"projected spend of {projected:.1f} cents before {stage} is over the "
                f"{self.config.cap_cents} cent daily cap for {self.episode_date}"
            )

    def allows(self, *, tokens: int = 0, characters: int = 0) -> bool:
        """Whether that much more usage still fits under the cap."""
        return self.spent_cents + self.config.cents(tokens, characters) <= self.config.cap_cents

    def record(self, conn: Connection) -> None:
        """Store the usage since the last call. The caller owns the transaction."""
        tokens = self.tokens.used - self._saved_tokens
        characters = self.characters.used - self._saved_characters
        if not tokens and not characters:
            return
        conn.execute(
            _ADD_SPEND,
            {
                "listener": self.listener_id,
                "date": self.episode_date,
                "tokens": tokens,
                "characters": characters,
            },
        )
        self._saved_tokens = self.tokens.used
        self._saved_characters = self.characters.used

    def write_episode_cost(self, conn: Connection) -> None:
        """Set ``episodes.cost_cents``, rounded up since the column is whole cents."""
        conn.execute(
            _SET_COST,
            {
                "listener": self.listener_id,
                "date": self.episode_date,
                "cents": math.ceil(self.spent_cents),
            },
        )


def spend_so_far(conn: Connection, *, listener_id: int, episode_date: dt.date) -> tuple[int, int]:
    """The tokens and TTS characters ``daily_spend`` holds for the listener's date."""
    row = conn.execute(_LOAD_SPEND, {"listener": listener_id, "date": episode_date}).one_or_none()
    return (int(row[0]), int(row[1])) if row is not None else (0, 0)


def set_spend(
    conn: Connection,
    *,
    listener_id: int,
    episode_date: dt.date,
    tokens: int,
    characters: int,
    never_lower: bool = False,
) -> None:
    """Make the listener's ``daily_spend`` row hold these totals. The caller owns the transaction.

    For a run whose stage in flight was rolled back after the provider was paid: the caller
    passes what the row held before the run plus everything the run used, so nothing is lost or
    counted twice whatever its checkpoints committed. ``never_lower`` keeps a larger figure
    that is already there (EAR-B38).
    """
    conn.execute(
        _RAISE_SPEND if never_lower else _SET_SPEND,
        {
            "listener": listener_id,
            "date": episode_date,
            "tokens": tokens,
            "characters": characters,
        },
    )


def global_spent_cents(conn: Connection, *, episode_date: dt.date, config: SpendConfig) -> float:
    """What ``episode_date`` has cost so far across every listener, shared stages included.

    Priced with the same :class:`SpendConfig` as the per-listener cap, so the two caps cannot
    disagree about what a token or a character costs (decision 0008).
    """
    tokens, characters = conn.execute(_GLOBAL_SPEND, {"date": episode_date}).one()
    return config.cents(int(tokens), int(characters))


def global_cap_reached(
    conn: Connection, *, episode_date: dt.date, config: SpendConfig, cap_cents: int | None
) -> bool:
    """Whether no new listener episode may start for ``episode_date`` (design 18.7).

    False with no cap. EAR-59's first-episode jobs call this too.
    """
    if cap_cents is None:
        return False
    return global_spent_cents(conn, episode_date=episode_date, config=config) >= cap_cents


def uncached_tts_characters(
    conn: Connection,
    *,
    episode_date: dt.date,
    config: TTSConfig,
    listener_id: int = PRIMARY,
) -> int:
    """Characters the TTS stage would pay for: every segment not already cached."""
    rows = conn.execute(_SEGMENT_TEXTS, {"listener": listener_id, "date": episode_date}).all()
    return sum(
        len(script_text)
        for kind, script_text in rows
        if not config.cache_path(
            config.segment_cache_key(kind, script_text, episode_date)
        ).is_file()
    )


# ── Alerts ─────────────────────────────────────────────────────────────────


class AlertError(RuntimeError):
    """The notification was not delivered. The message never carries the topic."""


@dataclass(frozen=True)
class AlertConfig:
    topic: str
    server: str = DEFAULT_NTFY_SERVER

    @classmethod
    def from_env(cls) -> AlertConfig | None:
        """The configured alert target, or None when ``NTFY_TOPIC`` is unset."""
        topic = os.environ.get("NTFY_TOPIC", "").strip()
        if not topic:
            return None
        server = os.environ.get("NTFY_SERVER") or DEFAULT_NTFY_SERVER
        return cls(topic=topic, server=server.rstrip("/"))


async def notify(
    client: httpx.AsyncClient, config: AlertConfig, message: str, *, title: str = "earbrief"
) -> None:
    """Send one push notification, or raise :class:`AlertError`."""
    try:
        response = await client.post(
            f"{config.server}/{config.topic}",
            content=message.encode(),
            headers={"Title": title},
        )
    except httpx.HTTPError as exc:
        # Not chained: httpx's errors can carry the URL, and the topic is secret.
        raise AlertError(f"could not reach ntfy ({type(exc).__name__})") from None
    if response.is_error:
        raise AlertError(f"ntfy answered {response.status_code}")


async def alert_best_effort(client: httpx.AsyncClient, message: str, *, title: str) -> None:
    """Notify if possible and log if not, for a caller already failing for its own reason."""
    config = AlertConfig.from_env()
    if config is None:
        log.warning("NTFY_TOPIC is not set; no alert sent: %s", message)
        return
    try:
        await notify(client, config, message, title=title)
    except AlertError as exc:
        log.error("alert not delivered: %s", exc)


async def check_published(
    conn: Connection,
    client: httpx.AsyncClient,
    *,
    episode_date: dt.date,
    alerts: AlertConfig,
) -> bool:
    """Alert unless every listener's ``episode_date`` episode is published.

    One alert names every listener still without one. True when it was sent. A listener who
    started after that day's morning run began is left out: their episode is the job's (EAR-59).
    """
    missing = []
    for listener in all_listeners(conn):
        if conn.execute(
            _JOINED_AFTER_RUN, {"listener": listener.id, "date": episode_date}
        ).scalar():
            continue
        status = conn.execute(
            _EPISODE_STATUS, {"listener": listener.id, "date": episode_date}
        ).scalar()
        if status != "published":
            missing.append((listener, status))
    if not missing:
        return False
    if [listener.id for listener, _ in missing] == [PRIMARY] and len(all_listeners(conn)) == 1:
        status = missing[0][1]
        message = f"No episode published for {episode_date} (status: {status or 'no episode'})."
    else:
        detail = ", ".join(f"{li.name}: {status or 'no episode'}" for li, status in missing)
        message = f"No episode published for {episode_date} ({detail})."
    await notify(client, alerts, message, title="earbrief: missed publish")
    return True


def _missed_message(missed: list[delivery.Missed], *, started: int) -> str:
    """The tick check's push, in the format of :func:`check_published`.

    Listeners are named by their listener name, as today; dates are each one's local date.
    """
    dates = ", ".join(sorted({str(m.episode_date) for m in missed}))
    if len(missed) == 1 and missed[0].listener.id == PRIMARY and started == 1:
        return f"No episode published for {dates} (status: {missed[0].status or 'no episode'})."
    detail = ", ".join(f"{m.listener.name}: {m.status or 'no episode'}" for m in missed)
    return f"No episode published for {dates} ({detail})."


async def check_tick(
    conn: Connection, client: httpx.AsyncClient, *, now: dt.datetime, alerts: AlertConfig
) -> bool:
    """The hourly check (EAR-B32b): one push naming every listener whose local 06:00 hour has
    come without a published episode. True when it was sent.
    """
    missed = delivery.missed_listeners(conn, now)
    if not missed:
        return False
    await notify(
        client,
        alerts,
        _missed_message(missed, started=len(all_listeners(conn))),
        title="earbrief: missed publish",
    )
    return True


async def _check_tick_command(now: dt.datetime, alerts: AlertConfig) -> int:
    engine = create_engine(database_url(), poolclass=NullPool)
    async with new_client() as http:
        try:
            with engine.connect() as conn:
                sent = await check_tick(conn, http, now=now, alerts=alerts)
        except OperationalError:
            print("cannot read the database; alerting", file=sys.stderr)
            await alert_best_effort(
                http,
                "Could not check the episodes: the database is unreachable.",
                title="earbrief: missed publish",
            )
            return 1
        except AlertError as exc:
            print(f"alert not delivered: {exc}", file=sys.stderr)
            return 1
        finally:
            engine.dispose()
    print("tick check: " + ("missed episodes, alert sent" if sent else "nothing missed"))
    return 0


async def _check_command(episode_date: dt.date, alerts: AlertConfig) -> int:
    engine = create_engine(database_url(), poolclass=NullPool)
    async with new_client() as http:
        try:
            with engine.connect() as conn:
                sent = await check_published(conn, http, episode_date=episode_date, alerts=alerts)
        except OperationalError:
            # Not knowing is not the same as published.
            print("cannot read the database; alerting", file=sys.stderr)
            await alert_best_effort(
                http,
                f"Could not check the {episode_date} episode: the database is unreachable.",
                title="earbrief: missed publish",
            )
            return 1
        except AlertError as exc:
            print(f"alert not delivered: {exc}", file=sys.stderr)
            return 1
        finally:
            engine.dispose()
    print(f"{episode_date}: {'not published, alert sent' if sent else 'published'}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m earbrief.guards", description="Operational alarms."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser(
        "check-published", help="send one ntfy alert unless the day's episode is published"
    )
    check.add_argument(
        "--date",
        type=dt.date.fromisoformat,
        default=None,
        help="episode date, YYYY-MM-DD (default: today, UTC, as for the run). Always the "
        "one-date check, whether or not delivery by time zone is on",
    )
    check.add_argument(
        "--tick",
        action="store_true",
        help="the hourly per-listener check (needs DELIVERY_BY_TIME_ZONE; otherwise does nothing)",
    )
    args = parser.parse_args(argv)
    if args.tick and args.date is not None:
        parser.error("--tick and --date cannot be used together")
    settings = delivery.DeliveryConfig.from_env()
    if args.tick and not settings.enabled:
        print("delivery by time zone is off; nothing checked")
        return 0
    alerts = AlertConfig.from_env()
    if alerts is None:
        print("NTFY_TOPIC is not set; the check cannot alert anyone", file=sys.stderr)
        return 2
    if settings.enabled and args.date is None:
        return anyio.run(_check_tick_command, dt.datetime.now(dt.UTC), alerts)
    return anyio.run(_check_command, args.date or dt.datetime.now(dt.UTC).date(), alerts)


if __name__ == "__main__":
    sys.exit(main())
