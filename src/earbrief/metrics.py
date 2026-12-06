"""What ``/admin/metrics`` shows: the last 30 days of runs, fetches and thumbs (EAR-B6).

Design section 10's live metrics, as built. Podcast apps fetch whole episodes
(EAR-25), so the server never sees a completion or a skip. The metrics that
needed them are replaced by what the server does see:

- **episodes fetched**: the devices that fetched each episode, from the
  ``fetch`` events the sessionizer writes (EAR-26);
- **rating rate**: rated story segments over story segments, per episode;
- **thumbs-up share by position**: up over rated, by a story's place among the
  episode's stories (1 is the first story, whatever comes before it);
- **exploration versus baseline**: the thumbs-up share of exploration segments
  against every other story segment. Trials are thumbs, and thumbs are sparse,
  so every rate here goes out with the count it rests on;
- **grounding pass rate**: per day, from the last run that scripted it;
- **cost**: the day's ``episodes.cost_cents``, or the runs' own costs for a day
  with no episode cost (one that failed before publish still spent);
- **on-time publishing**: published by 06:00 America/New_York on its date, the
  moment the missed-publish check (``earbrief-check.timer``) fires;
- **seed versus learned**: how much of the profile is still the seed at the end
  of each day, ``profile.seed_weight`` of the signals (story thumbs, and the app's
  completes and skips) given by then. The
  learned share overtaking the seed is the design's evidence (section 9.0) that
  the learning loop works. A re-rated segment counts from its latest rating.

Every function takes the window's last day, so tests pin it.
"""

from __future__ import annotations

import datetime as dt
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from sqlalchemy import Connection, text

from earbrief import profile
from earbrief.signals import SIGNALS_CTE

#: Days the dashboard covers, today included.
WINDOW_DAYS = 30
#: An episode published after this local time on its date is late.
PUBLISH_DEADLINE = dt.time(6, 0)
PUBLISH_TIMEZONE = "America/New_York"
#: Recent runs listed under the charts.
RECENT_RUNS = 10

_FETCHES = text("""
    SELECT e.episode_date,
           count(l.id) AS fetches,
           count(DISTINCT (l.ip_hash, l.ua_hash)) FILTER (WHERE l.id IS NOT NULL) AS devices
    FROM episodes e
    LEFT JOIN listen_events l ON l.episode_id = e.id AND l.event = 'fetch'
    WHERE e.listener_id = 1 AND e.status = 'published'
      AND e.episode_date BETWEEN :start AND :end
    GROUP BY e.episode_date
""")

#: Story segments of the window's published episodes, numbered among their
#: episode's stories, with their thumb (if any).
_STORY_SEGMENTS = """
    WITH story AS (
      SELECT s.id, e.episode_date, s.was_exploration,
             row_number() OVER (PARTITION BY s.episode_id ORDER BY s.position) AS n
      FROM segments s
      JOIN episodes e ON e.id = s.episode_id
      WHERE e.listener_id = 1 AND e.status = 'published' AND s.kind = 'story'
        AND e.episode_date BETWEEN :start AND :end
    )
"""

_RATINGS_BY_DAY = text(
    _STORY_SEGMENTS
    + """
    SELECT story.episode_date, count(*) AS segments, count(g.rating) AS rated
    FROM story LEFT JOIN segment_ratings g ON g.segment_id = story.id
    GROUP BY story.episode_date
"""
)

_BY_POSITION = text(
    _STORY_SEGMENTS
    + """
    SELECT story.n AS position, count(*) AS segments,
           count(g.rating) FILTER (WHERE g.rating = 1) AS up,
           count(g.rating) FILTER (WHERE g.rating = -1) AS down
    FROM story LEFT JOIN segment_ratings g ON g.segment_id = story.id
    GROUP BY story.n ORDER BY story.n
"""
)

_BY_SLOT = text(
    _STORY_SEGMENTS
    + """
    SELECT story.was_exploration, count(*) AS segments,
           count(g.rating) FILTER (WHERE g.rating = 1) AS up,
           count(g.rating) FILTER (WHERE g.rating = -1) AS down
    FROM story LEFT JOIN segment_ratings g ON g.segment_id = story.id
    GROUP BY story.was_exploration
"""
)

#: The last run of each day that scripted, and its grounding counts.
_GROUNDING = text("""
    SELECT DISTINCT ON (episode_date) episode_date, grounding_checked, grounding_rejected
    FROM pipeline_runs
    WHERE listener_id = 1 AND grounding_checked IS NOT NULL
      AND episode_date BETWEEN :start AND :end
    ORDER BY episode_date, started_at DESC, id DESC
""")

_COST = text("""
    WITH runs AS (
      SELECT episode_date, sum(cost_cents) AS cents
      FROM pipeline_runs
      WHERE listener_id = 1 AND episode_date BETWEEN :start AND :end
      GROUP BY episode_date
    ), days AS (
      SELECT episode_date, cost_cents FROM episodes
      WHERE listener_id = 1 AND episode_date BETWEEN :start AND :end
    )
    SELECT coalesce(d.episode_date, r.episode_date) AS episode_date,
           coalesce(d.cost_cents::numeric, ceil(r.cents)) AS cents
    FROM days d FULL JOIN runs r ON r.episode_date = d.episode_date
""")

_PUBLISHED = text("""
    SELECT episode_date, published_at,
           published_at <= ((episode_date + CAST(:deadline AS time)) AT TIME ZONE :tz)
             AS on_time
    FROM episodes
    WHERE listener_id = 1 AND status = 'published' AND published_at IS NOT NULL
      AND episode_date BETWEEN :start AND :end
""")

#: When each of listener 1's learning signals arrived (a thumb's latest change, an app event's
#: ``occurred_at``), as a UTC date: the same signals the profile's seed fades on (EAR-B29b).
_RATING_DAYS = text(
    SIGNALS_CTE
    + """
    SELECT CAST(at AT TIME ZONE 'UTC' AS date) AS day, count(*) AS n
    FROM signals
    GROUP BY 1
"""
)

_RECENT_RUNS = text("""
    SELECT id, episode_date, started_at, finished_at, started_from, outcome, stage_ms,
           tokens, tts_characters, cost_cents::float AS cost_cents,
           grounding_checked, grounding_rejected
    FROM pipeline_runs
    WHERE listener_id = 1
    ORDER BY started_at DESC, id DESC
    LIMIT :limit
""")


#: Per (listener, story segment) with a start in the window: whether the latest complete or skip
#: is a complete. Positions number a story as ``_STORY_SEGMENTS`` does. Every listener's events,
#: admin-only (EAR-B29, decision 0019). Thumbs play no part: this is what the player saw.
_APP_LISTENING = text("""
    WITH numbered AS (
      SELECT s.id AS segment_id,
             row_number() OVER (PARTITION BY s.episode_id ORDER BY s.position) AS n
      FROM segments s
      WHERE s.kind = 'story'
    ),
    events AS (
      SELECT v.listener_id, v.segment_id, v.kind, v.occurred_at, v.id
      FROM app_listen_events v
      WHERE v.segment_id IS NOT NULL
        AND v.occurred_at >= :start AND v.occurred_at < CAST(:end AS date) + 1
    ),
    started AS (
      SELECT DISTINCT listener_id, segment_id FROM events WHERE kind = 'start'
    ),
    verdict AS (
      SELECT DISTINCT ON (listener_id, segment_id) listener_id, segment_id, kind
      FROM events WHERE kind IN ('complete', 'skip')
      ORDER BY listener_id, segment_id, occurred_at DESC, id DESC
    )
    SELECT numbered.n AS position,
           count(*) AS started,
           count(*) FILTER (WHERE verdict.kind = 'complete') AS completed,
           count(*) FILTER (WHERE verdict.kind = 'skip') AS skipped
    FROM started
    JOIN numbered ON numbered.segment_id = started.segment_id
    LEFT JOIN verdict ON verdict.listener_id = started.listener_id
                     AND verdict.segment_id = started.segment_id
    GROUP BY numbered.n ORDER BY numbered.n
""")


def window(today: dt.date, days: int = WINDOW_DAYS) -> list[dt.date]:
    """The window's days, oldest first, ending on ``today``."""
    return [today - dt.timedelta(days=n) for n in range(days - 1, -1, -1)]


def share(part: int, whole: int) -> float | None:
    """``part / whole``, or None when there is nothing to divide."""
    return part / whole if whole else None


@dataclass(frozen=True)
class Thumbs:
    """Thumbs over a set of story segments."""

    segments: int = 0
    up: int = 0
    down: int = 0

    @property
    def rated(self) -> int:
        return self.up + self.down

    @property
    def up_share(self) -> float | None:
        return share(self.up, self.rated)


@dataclass(frozen=True)
class AppListening:
    """The app player's outcomes for story chapters that were started, at one position."""

    started: int = 0
    completed: int = 0
    skipped: int = 0

    @property
    def completion_rate(self) -> float | None:
        return share(self.completed, self.started)

    @property
    def skip_rate(self) -> float | None:
        return share(self.skipped, self.started)


@dataclass(frozen=True)
class Day:
    day: dt.date
    #: Devices that fetched the day's episode, and the fetches; None: not published.
    devices: int | None = None
    fetches: int | None = None
    story_segments: int = 0
    rated_segments: int = 0
    grounding_checked: int | None = None
    grounding_rejected: int | None = None
    cost_cents: float | None = None
    #: ``on time``, ``late``, ``missed`` or ``not yet`` (today, still unpublished).
    publishing: str = "missed"
    published_at: dt.datetime | None = None
    #: Signals (thumbs, app completes and skips) given by the end of the day, ever,
    #: and the seed's share then.
    rated_to_date: int = 0
    seed_weight: float = 1.0

    @property
    def rating_rate(self) -> float | None:
        return share(self.rated_segments, self.story_segments)

    @property
    def grounding_pass_rate(self) -> float | None:
        if self.grounding_checked is None or self.grounding_rejected is None:
            return None
        return share(self.grounding_checked - self.grounding_rejected, self.grounding_checked)


@dataclass(frozen=True)
class Metrics:
    today: dt.date
    days: list[Day]
    by_position: dict[int, Thumbs] = field(default_factory=dict)
    exploration: Thumbs = Thumbs()
    baseline: Thumbs = Thumbs()
    arms: list[dict] = field(default_factory=list)
    runs: list[dict] = field(default_factory=list)
    #: Story position -> the app player's outcomes there, over every listener.
    app_listening: dict[int, AppListening] = field(default_factory=dict)

    @property
    def app_total(self) -> AppListening:
        rows = self.app_listening.values()
        return AppListening(
            sum(r.started for r in rows),
            sum(r.completed for r in rows),
            sum(r.skipped for r in rows),
        )

    @property
    def published(self) -> list[Day]:
        return [d for d in self.days if d.devices is not None]

    @property
    def rating_rate(self) -> float | None:
        return share(
            sum(d.rated_segments for d in self.days), sum(d.story_segments for d in self.days)
        )

    @property
    def on_time(self) -> int:
        return sum(d.publishing == "on time" for d in self.days)

    @property
    def due(self) -> int:
        """Days an episode was due by now: every day but an unpublished today."""
        return sum(d.publishing != "not yet" for d in self.days)

    @property
    def grounding_pass_rate(self) -> float | None:
        checked = [d for d in self.days if d.grounding_checked is not None]
        total = sum(d.grounding_checked or 0 for d in checked)
        return share(total - sum(d.grounding_rejected or 0 for d in checked), total)

    @property
    def cost_cents(self) -> float:
        return sum(d.cost_cents or 0 for d in self.days)

    @property
    def crossover(self) -> dt.date | None:
        """The first day the learned share passed the seed's, if it has."""
        return next((d.day for d in self.days if d.seed_weight < 0.5), None)


def _by_day(rows: Iterable[Mapping]) -> dict[dt.date, Mapping]:
    return {row["episode_date"]: row for row in rows}


def collect(conn: Connection, today: dt.date) -> Metrics:
    """Everything the page shows, for the 30 days ending on ``today``."""
    days = window(today)
    span = {"start": days[0], "end": today}
    fetches = _by_day(conn.execute(_FETCHES, span).mappings())
    ratings = _by_day(conn.execute(_RATINGS_BY_DAY, span).mappings())
    grounding = _by_day(conn.execute(_GROUNDING, span).mappings())
    cost = _by_day(conn.execute(_COST, span).mappings())
    published = _by_day(
        conn.execute(
            _PUBLISHED, {**span, "deadline": PUBLISH_DEADLINE, "tz": PUBLISH_TIMEZONE}
        ).mappings()
    )
    signal_days = conn.execute(_RATING_DAYS, {"listener": 1, "rated_before": None}).mappings()
    rated_on = Counter({row["day"]: row["n"] for row in signal_days})
    rated = sum(n for day, n in rated_on.items() if day < days[0])

    out = []
    for day in days:
        rated += rated_on.get(day, 0)
        f, r, g, c, p = (m.get(day) for m in (fetches, ratings, grounding, cost, published))
        if p is not None:
            publishing = "on time" if p["on_time"] else "late"
        else:
            publishing = "not yet" if day == today else "missed"
        out.append(
            Day(
                day=day,
                devices=f["devices"] if f else None,
                fetches=f["fetches"] if f else None,
                story_segments=r["segments"] if r else 0,
                rated_segments=r["rated"] if r else 0,
                grounding_checked=g["grounding_checked"] if g else None,
                grounding_rejected=g["grounding_rejected"] if g else None,
                cost_cents=float(c["cents"]) if c and c["cents"] is not None else None,
                publishing=publishing,
                published_at=p["published_at"] if p else None,
                rated_to_date=rated,
                seed_weight=profile.seed_weight(rated),
            )
        )

    slots = {
        row["was_exploration"]: Thumbs(row["segments"], row["up"], row["down"])
        for row in conn.execute(_BY_SLOT, span).mappings()
    }
    return Metrics(
        today=today,
        days=out,
        by_position={
            row["position"]: Thumbs(row["segments"], row["up"], row["down"])
            for row in conn.execute(_BY_POSITION, span).mappings()
        },
        exploration=slots.get(True, Thumbs()),
        baseline=slots.get(False, Thumbs()),
        arms=profile.arms(conn),
        runs=[dict(r) for r in conn.execute(_RECENT_RUNS, {"limit": RECENT_RUNS}).mappings()],
        app_listening={
            row["position"]: AppListening(row["started"], row["completed"], row["skipped"])
            for row in conn.execute(_APP_LISTENING, span).mappings()
        },
    )


# ── Chart geometry ─────────────────────────────────────────────────────────


def nice_max(value: float) -> float:
    """A round axis top at or above ``value``: 1, 2 or 5 times a power of ten."""
    if value <= 0:
        return 1.0
    power = 10 ** math.floor(math.log10(value))
    return next(step * power for step in (1, 2, 5, 10) if step * power >= value)


#: The plot area every chart is drawn in, in SVG user units.
CHART_WIDTH = 600
CHART_HEIGHT = 120
#: Surface gap between adjacent bars, and the radius of a bar's data end.
BAR_GAP = 2
BAR_RADIUS = 4


@dataclass(frozen=True)
class Bar:
    x: float
    width: float
    #: The bar's outline: square at the baseline, rounded at the data end. Empty
    #: when there is no value (the hit area still carries the tooltip).
    path: str
    title: str
    label: str


def _bar_path(x: float, width: float, height: float) -> str:
    if height <= 0:
        return ""
    r = min(BAR_RADIUS, width / 2, height)
    base = CHART_HEIGHT
    top = base - height
    return (
        f"M{x:.1f},{base}V{top + r:.1f}"
        f"Q{x:.1f},{top:.1f} {x + r:.1f},{top:.1f}"
        f"H{x + width - r:.1f}"
        f"Q{x + width:.1f},{top:.1f} {x + width:.1f},{top + r:.1f}"
        f"V{base}Z"
    )


def bars(
    values: Sequence[float | None],
    *,
    top: float,
    titles: Sequence[str],
    labels: Sequence[str] | None = None,
) -> list[Bar]:
    """One bar per value across the plot, scaled so ``top`` fills its height."""
    slot = CHART_WIDTH / max(len(values), 1)
    width = max(slot - BAR_GAP, 1)
    out = []
    for i, value in enumerate(values):
        x = i * slot + BAR_GAP / 2
        height = 0.0 if value is None else CHART_HEIGHT * min(value, top) / top
        out.append(
            Bar(
                x=x,
                width=width,
                path=_bar_path(x, width, height),
                title=titles[i],
                label=labels[i] if labels else "",
            )
        )
    return out


def line(values: Sequence[float], *, top: float = 1.0) -> str:
    """SVG polyline points for ``values`` spread across the plot."""
    step = CHART_WIDTH / max(len(values) - 1, 1)
    return " ".join(
        f"{i * step:.1f},{CHART_HEIGHT - CHART_HEIGHT * min(v, top) / top:.1f}"
        for i, v in enumerate(values)
    )


def y_of(value: float, top: float) -> float:
    """The plot's y for ``value`` on a 0..``top`` axis."""
    return CHART_HEIGHT - CHART_HEIGHT * min(value, top) / top


def percent(value: float | None) -> str:
    return "no data" if value is None else f"{value * 100:.0f}%"


def axis_count(value: float) -> str:
    return f"{value:g}"


def axis_cents(value: float) -> str:
    return f"{value:g}¢"


#: What the template needs besides the data: the plot size and the formatters.
TEMPLATE_HELPERS = {
    "width": CHART_WIDTH,
    "height": CHART_HEIGHT,
    "percent": percent,
    "pct_fmt": percent,
    "int_fmt": axis_count,
    "cents_fmt": axis_cents,
    "zip": zip,
    "seed_fade": profile.SEED_FADE_SEGMENTS,
}


def charts(m: Metrics, cap_cents: float) -> dict:
    """Every chart's marks, ready for the template."""
    days = m.days
    label = [d.day.strftime("%b %-d") for d in days]

    devices = [d.devices for d in days]
    devices_top = nice_max(max((v or 0 for v in devices), default=0))
    cost = [d.cost_cents for d in days]
    cost_top = nice_max(max([*(v or 0 for v in cost), cap_cents]))
    positions = sorted(m.by_position)
    seed = [d.seed_weight for d in days]
    return {
        "fetched": {
            "top": devices_top,
            "bars": bars(
                devices,
                top=devices_top,
                titles=[
                    f"{lab}: not published"
                    if d.devices is None
                    else f"{lab}: {d.devices} device{'s' * (d.devices != 1)}, "
                    f"{d.fetches} fetch{'es' * (d.fetches != 1)}"
                    for lab, d in zip(label, days, strict=True)
                ],
            ),
        },
        "rating": bars(
            [d.rating_rate for d in days],
            top=1.0,
            titles=[
                f"{lab}: {d.rated_segments} of {d.story_segments} story segments rated"
                if d.story_segments
                else f"{lab}: no story segments"
                for lab, d in zip(label, days, strict=True)
            ],
        ),
        "position": bars(
            [m.by_position[p].up_share for p in positions],
            top=1.0,
            titles=[
                f"Story {p}: {m.by_position[p].up} up, {m.by_position[p].down} down "
                f"({percent(m.by_position[p].up_share)} up)"
                for p in positions
            ],
            labels=[f"{p}" for p in positions],
        ),
        "positions": [(p, m.by_position[p]) for p in positions],
        "slots": bars(
            [m.exploration.up_share, m.baseline.up_share],
            top=1.0,
            titles=[
                f"Exploration: {m.exploration.up} up of {m.exploration.rated} rated "
                f"({percent(m.exploration.up_share)})",
                f"Baseline: {m.baseline.up} up of {m.baseline.rated} rated "
                f"({percent(m.baseline.up_share)})",
            ],
            labels=["Exploration", "Baseline"],
        ),
        "grounding": bars(
            [d.grounding_pass_rate for d in days],
            top=1.0,
            titles=[
                f"{lab}: no script run"
                if d.grounding_checked is None
                else f"{lab}: {d.grounding_checked - (d.grounding_rejected or 0)} of "
                f"{d.grounding_checked} segments passed"
                for lab, d in zip(label, days, strict=True)
            ],
        ),
        "cost": {
            "top": cost_top,
            "cap_y": y_of(cap_cents, cost_top),
            "bars": bars(
                cost,
                top=cost_top,
                titles=[
                    f"{lab}: no spend recorded"
                    if d.cost_cents is None
                    else f"{lab}: {d.cost_cents:.0f}¢"
                    for lab, d in zip(label, days, strict=True)
                ],
            ),
        },
        "publishing": bars(
            [1.0] * len(days),
            top=1.0,
            titles=[
                f"{lab}: {d.publishing}"
                + (f", published {d.published_at:%H:%M} UTC" if d.published_at else "")
                for lab, d in zip(label, days, strict=True)
            ],
        ),
        "crossover": {
            "seed": line(seed),
            "learned": line([1 - w for w in seed]),
            "seed_end": y_of(seed[-1], 1.0),
            "learned_end": y_of(1 - seed[-1], 1.0),
            "half": y_of(0.5, 1.0),
        },
        "first": label[0],
        "last": label[-1],
    }
