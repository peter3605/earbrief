"""What ``/admin/listeners`` shows: every listener's status, cost, ratings and failures (EAR-66).

Peter needs to spot one listener costing far more than the rest, or one whose episodes keep
failing (``docs/specs/admin-listeners.md``). Everything here reads existing tables; nothing is
written or logged. The number of queries is fixed whatever the number of listeners (EI-4 is kept
by grouping on ``listener_id``, never by mixing rows): one for the rows with their costs, ratings
and last episode, one for the topics, one for the topic names and one for the deleted accounts'
spend.

Windows are by ``episode_date`` and end today: 7 days is ``today - 6 .. today``. "Today" is the
date ``/admin/metrics`` uses. The rating rate is that page's definition (rated story segments over
story segments of published episodes), per listener. A deleted account's usage lives in
``retired_spend`` (design 18.9) and is priced with ``SpendConfig``, so the total never drops when
someone deletes their account.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import Connection, text

from earbrief import accounts
from earbrief.guards import SpendConfig
from earbrief.listeners import PRIMARY
from earbrief.metrics import share
from earbrief.publish import episode_title

SHORT_DAYS = 7
LONG_DAYS = 30
SORTS = ("cost_30d", "cost_7d")
DEFAULT_SORT = "cost_30d"

_ROWS = text("""
    WITH runs AS (
      SELECT listener_id,
             coalesce(sum(cost_cents) FILTER (WHERE episode_date >= :d7), 0) AS cost_7d,
             coalesce(sum(cost_cents), 0) AS cost_30d,
             count(*) FILTER (WHERE episode_date >= :d7 AND outcome <> 'published') AS failed_7d,
             count(*) FILTER (WHERE outcome <> 'published') AS failed_30d
      FROM pipeline_runs
      WHERE episode_date BETWEEN :d30 AND :today
      GROUP BY listener_id
    ), rated AS (
      SELECT e.listener_id, count(*) AS segments, count(g.rating) AS rated
      FROM segments s
      JOIN episodes e ON e.id = s.episode_id
      LEFT JOIN segment_ratings g ON g.segment_id = s.id
      WHERE e.status = 'published' AND s.kind = 'story'
        AND e.episode_date BETWEEN :d30 AND :today
      GROUP BY e.listener_id
    ), latest AS (
      SELECT DISTINCT ON (listener_id) listener_id, episode_date
      FROM episodes
      WHERE status = 'published'
      ORDER BY listener_id, episode_date DESC, id DESC
    )
    SELECT l.id, l.name, l.started_at IS NULL AS onboarding,
           u.status AS user_status,
           CAST(coalesce(u.created_at, l.created_at) AS date) AS signed_up,
           latest.episode_date AS last_episode_date,
           coalesce(runs.cost_7d, 0) AS cost_7d,
           coalesce(runs.cost_30d, 0) AS cost_30d,
           coalesce(runs.failed_7d, 0) AS failed_7d,
           coalesce(runs.failed_30d, 0) AS failed_30d,
           coalesce(rated.segments, 0) AS segments,
           coalesce(rated.rated, 0) AS rated
    FROM listeners l
    LEFT JOIN users u ON u.listener_id = l.id
    LEFT JOIN runs ON runs.listener_id = l.id
    LEFT JOIN rated ON rated.listener_id = l.id
    LEFT JOIN latest ON latest.listener_id = l.id
""")

_TOPICS = text("SELECT listener_id, topic_key FROM listener_topics")

_RETIRED = text("""
    SELECT coalesce(sum(tokens) FILTER (WHERE episode_date >= :d7), 0) AS tokens_7d,
           coalesce(sum(tts_characters) FILTER (WHERE episode_date >= :d7), 0) AS chars_7d,
           coalesce(sum(tokens), 0) AS tokens_30d,
           coalesce(sum(tts_characters), 0) AS chars_30d
    FROM retired_spend
    WHERE episode_date BETWEEN :d30 AND :today
""")


def dollars(cents: float) -> str:
    return f"${cents / 100:.2f}"


@dataclass(frozen=True)
class ListenerRow:
    id: int
    name: str
    status: str
    signed_up: dt.date
    topics: tuple[str, ...]
    last_episode_date: dt.date | None
    last_episode_title: str | None
    cost_7d_cents: float
    cost_30d_cents: float
    #: Rated over story segments in the 30 days; None when there are no story segments.
    rating_rate: float | None
    failed_7d: int
    failed_30d: int

    @property
    def cost_7d(self) -> str:
        return dollars(self.cost_7d_cents)

    @property
    def cost_30d(self) -> str:
        return dollars(self.cost_30d_cents)

    @property
    def rating(self) -> str:
        return "—" if self.rating_rate is None else f"{self.rating_rate * 100:.0f}%"


@dataclass(frozen=True)
class Totals:
    """Sums over the listed listeners, the deleted accounts' spend, and the two together."""

    deleted_cost_7d_cents: float
    deleted_cost_30d_cents: float
    cost_7d_cents: float
    cost_30d_cents: float
    failed_7d: int
    failed_30d: int

    @property
    def deleted_cost_7d(self) -> str:
        return dollars(self.deleted_cost_7d_cents)

    @property
    def deleted_cost_30d(self) -> str:
        return dollars(self.deleted_cost_30d_cents)

    @property
    def cost_7d(self) -> str:
        return dollars(self.cost_7d_cents)

    @property
    def cost_30d(self) -> str:
        return dollars(self.cost_30d_cents)


def _status(user_status: str | None, listener_id: int, onboarding: bool) -> str:
    if user_status is not None:
        status = user_status
    else:
        status = "primary" if listener_id == PRIMARY else "no account"
    return f"{status} (onboarding)" if onboarding else status


def listener_rows(
    conn: Connection, today: dt.date, *, sort: str = DEFAULT_SORT
) -> list[ListenerRow]:
    """Every listener, costliest first; an unknown ``sort`` gives the default order."""
    params = {
        "today": today,
        "d7": today - dt.timedelta(days=SHORT_DAYS - 1),
        "d30": today - dt.timedelta(days=LONG_DAYS - 1),
    }
    names = {key: name for key, name, _enabled in accounts.topic_names(conn)}
    picked: dict[int, list[str]] = defaultdict(list)
    for r in conn.execute(_TOPICS).all():
        picked[r.listener_id].append(names.get(r.topic_key, r.topic_key))

    rows = [
        ListenerRow(
            id=r.id,
            name=r.name,
            status=_status(r.user_status, r.id, r.onboarding),
            signed_up=r.signed_up,
            topics=tuple(sorted(picked[r.id], key=str.casefold)),
            last_episode_date=r.last_episode_date,
            last_episode_title=(
                episode_title(r.last_episode_date) if r.last_episode_date is not None else None
            ),
            cost_7d_cents=float(r.cost_7d),
            cost_30d_cents=float(r.cost_30d),
            rating_rate=share(r.rated, r.segments),
            failed_7d=r.failed_7d,
            failed_30d=r.failed_30d,
        )
        for r in conn.execute(_ROWS, params).all()
    ]
    key = (lambda r: r.cost_7d_cents) if sort == "cost_7d" else (lambda r: r.cost_30d_cents)
    return sorted(rows, key=lambda r: (-key(r), r.id))


def totals(
    conn: Connection, today: dt.date, rows: list[ListenerRow], *, spend: SpendConfig | None = None
) -> Totals:
    """The listed listeners' sums plus ``retired_spend`` (deleted accounts), priced as spend is."""
    spend = spend or SpendConfig.from_env()
    r = conn.execute(
        _RETIRED,
        {
            "today": today,
            "d7": today - dt.timedelta(days=SHORT_DAYS - 1),
            "d30": today - dt.timedelta(days=LONG_DAYS - 1),
        },
    ).one()
    deleted_7d = spend.cents(int(r.tokens_7d), int(r.chars_7d))
    deleted_30d = spend.cents(int(r.tokens_30d), int(r.chars_30d))
    return Totals(
        deleted_cost_7d_cents=deleted_7d,
        deleted_cost_30d_cents=deleted_30d,
        cost_7d_cents=sum(x.cost_7d_cents for x in rows) + deleted_7d,
        cost_30d_cents=sum(x.cost_30d_cents for x in rows) + deleted_30d,
        failed_7d=sum(x.failed_7d for x in rows),
        failed_30d=sum(x.failed_30d for x in rows),
    )
