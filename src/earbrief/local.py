"""The morning's DC-area traffic and weather, from live local data.

Traffic and weather are wanted every morning (``config/interests.md``), but
they are live data, not news. So this segment goes around the news pipeline
entirely: it is never an item or a story, so clustering, corroboration, the
single-source rule and rank's MMR (design sections 3-4 and 7) never see it. It
is written by a template, not the model, so there is nothing for grounding or
the judge to check. It airs right after the open as its own segment kind,
``local``: it takes no ranked story slot, and it has no ``story_id`` for
listening outcomes to train topic weights or the bandit on.

The sources, both keyless:

- **Weather**: the National Weather Service forecast for Washington DC, the
  Sterling office's (LWX) grid point over the city. ``api.weather.gov`` needs
  no key but refuses requests without a User-Agent, so every request sends
  one. Today's high is the daytime period that starts on the episode date and
  the low is the night period that follows it.
- **Roads**: DDOT's road closures layer on the DC GIS server (the HSEMA road
  closures service, closures and road blocks). Only closures in effect at
  some point on the episode date are read out. WMATA's API needs a developer
  key and VDOT 511 needs a registration, so neither is wired in yet.

Each source fails on its own: a dead forecast leaves a roads-only segment and
the other way round. When every source fails the episode publishes without the
segment, and the run logs which source failed and why.

The text carries the date's forecast, which can repeat word for word on
another day, so TTS keys this kind's cache by the date as well as the text
(:data:`earbrief.tts.DATED_KINDS`).
"""

from __future__ import annotations

import datetime as dt
import logging
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from earbrief.grounding import spoken_seconds
from earbrief.ingest import USER_AGENT

log = logging.getLogger(__name__)

KIND = "local"

#: The episode date is a date in Washington, not in UTC.
TIMEZONE = ZoneInfo("America/New_York")

#: The forecast for the NWS Sterling (LWX) grid square over downtown DC
#: (``/points/38.8951,-77.0364`` resolves to it).
NWS_FORECAST_URL = "https://api.weather.gov/gridpoints/LWX/97,71/forecast"

_DDOT_SERVICE = "https://maps2.dcgis.dc.gov/dcgis/rest/services/DDOT/HSEMA_RoadClosures/MapServer"
#: Road closures (layer 1) and road blocks (layer 0).
DDOT_LAYER_URLS = (f"{_DDOT_SERVICE}/1/query", f"{_DDOT_SERVICE}/0/query")
_DDOT_PARAMS = {
    "where": "1=1",
    "outFields": "street,subtype,direction,starttime,endtime,status,closuretype",
    "returnGeometry": "false",
    "f": "json",
}

#: Closures read out by name; any beyond these are counted.
MAX_CLOSURES = 3

TIMEOUT_S = 15.0

_ACCEPT = "application/geo+json, application/json"


@dataclass(frozen=True)
class LocalConfig:
    """Where the segment's data comes from. Tests point these at fixtures."""

    forecast_url: str = NWS_FORECAST_URL
    closure_urls: Sequence[str] = DDOT_LAYER_URLS
    #: api.weather.gov asks for a User-Agent that identifies the app and a contact.
    user_agent: str = USER_AGENT

    @classmethod
    def from_env(cls) -> LocalConfig | None:
        """The live config, or None when ``LOCAL_SEGMENT=off`` turns the segment off."""
        if (os.environ.get("LOCAL_SEGMENT") or "on").strip().lower() in {"off", "0", "false"}:
            return None
        contact = os.environ.get("NWS_CONTACT")
        return cls(user_agent=f"{USER_AGENT} {contact}" if contact else USER_AGENT)


class LocalDataError(RuntimeError):
    """One source returned nothing usable."""


@dataclass(frozen=True)
class Forecast:
    high_f: int
    low_f: int
    #: The higher of today's and tonight's chance of precipitation, in percent.
    precip_pct: int
    day_summary: str
    night_summary: str


@dataclass(frozen=True)
class Closure:
    street: str
    closure_type: str
    reason: str | None
    direction: str | None


@dataclass
class LocalReport:
    #: Each source's outcome: "ok", or why it failed.
    sources: dict[str, str] = field(default_factory=dict)
    forecast: Forecast | None = None
    closures: list[Closure] | None = None
    text: str | None = None

    @property
    def omitted(self) -> bool:
        return self.text is None


@dataclass(frozen=True)
class LocalSegment:
    text: str

    @property
    def est_seconds(self) -> int:
        return spoken_seconds(self.text)


# ── Parsing ────────────────────────────────────────────────────────────────


def _start(period: Mapping[str, Any]) -> dt.datetime:
    return dt.datetime.fromisoformat(period["startTime"]).astimezone(TIMEZONE)


def _fahrenheit(period: Mapping[str, Any]) -> int:
    value = period["temperature"]
    if isinstance(value, Mapping):  # the newer schema nests it with a unit code
        value = value["value"]
    unit = period.get("temperatureUnit", "F")
    if unit == "C" or str(unit).endswith("degC"):
        value = value * 9 / 5 + 32
    return round(value)


def _precip(period: Mapping[str, Any]) -> int:
    pop = period.get("probabilityOfPrecipitation") or {}
    return round(pop.get("value") or 0)


def parse_forecast(body: Mapping[str, Any], episode_date: dt.date) -> Forecast:
    """Today's high, tonight's low and the chance of precipitation for ``episode_date``.

    Raises :class:`LocalDataError` when the forecast does not cover the date:
    a stale forecast must not be read out as today's.
    """
    try:
        periods = body["properties"]["periods"]
        day = next(p for p in periods if p["isDaytime"] and _start(p).date() == episode_date)
        night = next(p for p in periods if not p["isDaytime"] and _start(p) > _start(day))
        return Forecast(
            high_f=_fahrenheit(day),
            low_f=_fahrenheit(night),
            precip_pct=max(_precip(day), _precip(night)),
            day_summary=str(day.get("shortForecast") or "").strip(),
            night_summary=str(night.get("shortForecast") or "").strip(),
        )
    except StopIteration:
        raise LocalDataError(f"the forecast has no day and night for {episode_date}") from None
    except (KeyError, TypeError, ValueError) as exc:
        raise LocalDataError(f"unreadable forecast: {exc!r}") from exc


def _day_bounds(episode_date: dt.date) -> tuple[int, int]:
    """The episode date in Washington, as epoch milliseconds [start, end)."""
    start = dt.datetime.combine(episode_date, dt.time(), TIMEZONE)
    end = start + dt.timedelta(days=1)
    return int(start.timestamp() * 1000), int(end.timestamp() * 1000)


def parse_closures(body: Mapping[str, Any], episode_date: dt.date) -> list[Closure]:
    """The closures in a DC GIS layer that are in effect at some time on ``episode_date``."""
    if "error" in body:
        raise LocalDataError(f"DC GIS error: {body['error']}")
    try:
        features = body["features"]
    except KeyError:
        raise LocalDataError("DC GIS reply has no features") from None
    day_start, day_end = _day_bounds(episode_date)
    found = []
    for feature in features:
        a = feature.get("attributes") or {}
        street = (a.get("street") or "").strip()
        starts, ends = a.get("starttime"), a.get("endtime")
        if not street or (starts is not None and starts >= day_end):
            continue
        if ends is not None and ends <= day_start:
            continue
        found.append(
            Closure(
                street=street,
                closure_type=(a.get("closuretype") or "Closure").strip(),
                reason=(a.get("subtype") or "").strip() or None,
                direction=(a.get("direction") or "").strip() or None,
            )
        )
    return found


# ── The text ───────────────────────────────────────────────────────────────


def _closure_line(closure: Closure) -> str:
    where = closure.street + (f", {closure.direction}" if closure.direction else "")
    why = f" ({closure.reason.lower()})" if closure.reason else ""
    return f"{closure.closure_type} on {where}{why}."


def compose(forecast: Forecast | None, closures: Sequence[Closure] | None) -> str | None:
    """The segment's script, or None when there is nothing to read out."""
    if forecast is None and closures is None:
        return None
    lines = ["Now, traffic and weather around the D.C. area."]
    if forecast is not None:
        day = f"{forecast.day_summary.lower()}, " if forecast.day_summary else ""
        night = f"{forecast.night_summary.lower()}, " if forecast.night_summary else ""
        lines += [
            f"The National Weather Service forecast for today: {day}"
            f"with a high of {forecast.high_f} degrees.",
            f"Tonight, {night}with a low of {forecast.low_f}.",
            f"The chance of precipitation is {forecast.precip_pct} percent.",
        ]
    if closures is not None:
        if not closures:
            lines.append("On the roads, D.C.'s transportation department lists no closures today.")
        else:
            named = closures[:MAX_CLOSURES]
            count = len(closures)
            lines.append(
                "On the roads, D.C.'s transportation department lists "
                f"{count} closure{'s' if count != 1 else ''} today."
            )
            lines.extend(_closure_line(c) for c in named)
            if count > len(named):
                lines.append(f"And {count - len(named)} more.")
    return " ".join(lines)


# ── Fetching ───────────────────────────────────────────────────────────────


def _first_line(exc: Exception) -> str:
    # httpx appends a second line pointing at MDN; the log needs the first.
    return (str(exc) or type(exc).__name__).splitlines()[0]


async def _get_json(http: httpx.AsyncClient, url: str, config: LocalConfig, **kw: Any) -> Any:
    response = await http.get(
        url,
        headers={"User-Agent": config.user_agent, "Accept": _ACCEPT},
        timeout=TIMEOUT_S,
        **kw,
    )
    response.raise_for_status()
    return response.json()


async def local_segment(
    http: httpx.AsyncClient,
    *,
    episode_date: dt.date,
    config: LocalConfig,
    report: LocalReport | None = None,
) -> LocalSegment | None:
    """The morning's traffic-and-weather segment, or None when every source failed.

    Never raises for a source failure: a dead feed costs this segment, never the
    episode. Each source's outcome lands in ``report.sources`` and the log.
    """
    report = report if report is not None else LocalReport()
    try:
        body = await _get_json(http, config.forecast_url, config)
        report.forecast = parse_forecast(body, episode_date)
        report.sources["nws"] = "ok"
    except (httpx.HTTPError, ValueError, LocalDataError) as exc:
        report.sources["nws"] = f"failed: {_first_line(exc)}"
        log.warning("local: NWS forecast failed: %s", _first_line(exc))

    closures: list[Closure] = []
    layers_ok = 0
    for n, url in enumerate(config.closure_urls):
        name = f"ddot[{n}]"
        try:
            body = await _get_json(http, url, config, params=_DDOT_PARAMS)
            closures += parse_closures(body, episode_date)
            report.sources[name] = "ok"
            layers_ok += 1
        except (httpx.HTTPError, ValueError, LocalDataError) as exc:
            report.sources[name] = f"failed: {_first_line(exc)}"
            log.warning("local: DDOT closures layer %s failed: %s", url, _first_line(exc))
    # A partial list would read out as "no closures" when there may be some.
    report.closures = closures if layers_ok == len(config.closure_urls) and layers_ok else None

    report.text = compose(report.forecast, report.closures)
    if report.text is None:
        log.warning(
            "local: every live-data source failed for %s; the episode goes without "
            "traffic and weather (%s)",
            episode_date,
            "; ".join(f"{k} {v}" for k, v in report.sources.items()),
        )
        return None
    log.info(
        "local: traffic and weather for %s from %s",
        episode_date,
        ", ".join(k for k, v in report.sources.items() if v == "ok"),
    )
    return LocalSegment(report.text)
