"""The traffic-and-weather segment, against recorded API replies.

``tests/fixtures/local`` holds real replies: the NWS Sterling (LWX) forecast
for the downtown DC grid point, recorded on the evening of 2026-11-13, and
DDOT's road closures layer from the DC GIS server, recorded the same evening.
Every request is served by ``httpx.MockTransport``; nothing here touches the
network. The whole-pipeline tests (published episode, every source down) are
in ``test_run.py`` with the rest of the run.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from pathlib import Path

import httpx
import pytest

from earbrief.local import (
    Closure,
    Forecast,
    LocalConfig,
    LocalDataError,
    LocalReport,
    compose,
    local_segment,
    parse_closures,
    parse_forecast,
)
from earbrief.tts import TTSConfig

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent / "fixtures" / "local"
FORECAST = json.loads((FIXTURES / "nws_lwx_forecast.json").read_text())
CLOSURES = json.loads((FIXTURES / "ddot_road_closures.json").read_text())

#: The day the recorded forecast is for.
DAY = dt.date(2026, 11, 14)
#: A day the one recorded closure was in effect (25 April to 10 May 2024).
CLOSURE_DAY = dt.date(2024, 5, 1)

CONFIG = LocalConfig(
    forecast_url="https://forecast.invalid/forecast",
    closure_urls=("https://gis.invalid/1/query", "https://gis.invalid/0/query"),
    user_agent="earbrief-test (tests@example.invalid)",
)


class Sources:
    """Serves each source's reply by URL and records every request."""

    def __init__(self, replies: dict[str, httpx.Response | Exception]) -> None:
        self.replies = replies
        self.requests: list[httpx.Request] = []

    def client(self) -> httpx.AsyncClient:
        def handle(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            reply = self.replies[str(request.url.copy_with(query=None))]
            if isinstance(reply, Exception):
                raise reply
            return reply

        return httpx.AsyncClient(transport=httpx.MockTransport(handle))


def recorded() -> dict[str, httpx.Response | Exception]:
    return {
        CONFIG.forecast_url: httpx.Response(200, json=FORECAST),
        **{url: httpx.Response(200, json=CLOSURES) for url in CONFIG.closure_urls},
    }


# ── The forecast ───────────────────────────────────────────────────────────


def test_the_forecast_gives_todays_high_tonights_low_and_the_chance_of_rain() -> None:
    assert parse_forecast(FORECAST, DAY) == Forecast(
        high_f=52,
        low_f=40,
        precip_pct=3,
        day_summary="Partly Sunny",
        night_summary="Mostly Clear",
    )


def test_a_forecast_that_does_not_cover_the_day_is_not_read_out() -> None:
    with pytest.raises(LocalDataError):
        parse_forecast(FORECAST, DAY + dt.timedelta(days=7))
    with pytest.raises(LocalDataError):
        parse_forecast({"properties": {}}, DAY)


# ── Road closures ──────────────────────────────────────────────────────────


def test_only_closures_in_effect_on_the_day_are_read_out() -> None:
    assert parse_closures(CLOSURES, DAY) == []
    assert parse_closures(CLOSURES, CLOSURE_DAY) == [
        Closure(street="H Street, NW", closure_type="Full Closure", reason="Event", direction=None)
    ]


def test_a_gis_error_reply_is_a_failure_not_an_empty_list() -> None:
    with pytest.raises(LocalDataError):
        parse_closures({"error": {"code": 400, "message": "Invalid query"}}, DAY)


def test_the_text_names_closures_and_counts_the_rest() -> None:
    closure = Closure("K Street, NW", "Lane Closure", "Construction", "Eastbound")
    text = compose(None, [closure] * 5)

    assert text is not None
    assert "5 closures" in text
    assert "Lane Closure on K Street, NW, Eastbound (construction)." in text
    assert text.endswith("And 2 more.")


# ── The segment ────────────────────────────────────────────────────────────


async def test_the_segment_names_todays_high_low_and_precipitation_chance() -> None:
    sources = Sources(recorded())
    async with sources.client() as http:
        segment = await local_segment(http, episode_date=DAY, config=CONFIG)

    assert segment is not None
    assert "high of 52 degrees" in segment.text
    assert "low of 40" in segment.text
    assert "chance of precipitation is 3 percent" in segment.text
    assert "lists no closures today" in segment.text
    assert 0 < segment.est_seconds < 45
    # api.weather.gov refuses requests without a User-Agent.
    assert {r.headers["user-agent"] for r in sources.requests} == {CONFIG.user_agent}


async def test_one_dead_source_costs_its_part_not_the_segment() -> None:
    replies = recorded()
    replies[CONFIG.closure_urls[1]] = httpx.Response(500)
    report = LocalReport()
    async with Sources(replies).client() as http:
        segment = await local_segment(http, episode_date=DAY, config=CONFIG, report=report)

    assert segment is not None
    assert "high of 52 degrees" in segment.text
    # Half the closure layers is not "no closures": the roads part is left out.
    assert "road" not in segment.text.lower()
    assert report.sources["nws"] == "ok"
    assert report.sources["ddot[1]"].startswith("failed")


async def test_every_source_down_is_no_segment_and_a_logged_run(
    caplog: pytest.LogCaptureFixture,
) -> None:
    replies: dict[str, httpx.Response | Exception] = {
        CONFIG.forecast_url: httpx.ConnectError("no route to host"),
        **{url: httpx.Response(503) for url in CONFIG.closure_urls},
    }
    report = LocalReport()
    with caplog.at_level(logging.WARNING, logger="earbrief.local"):
        async with Sources(replies).client() as http:
            segment = await local_segment(http, episode_date=DAY, config=CONFIG, report=report)

    assert segment is None
    assert report.omitted
    assert set(report.sources) == {"nws", "ddot[0]", "ddot[1]"}
    assert all(outcome.startswith("failed") for outcome in report.sources.values())
    assert "every live-data source failed" in caplog.text


def test_the_segment_can_be_turned_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NWS_CONTACT", raising=False)
    monkeypatch.setenv("LOCAL_SEGMENT", "off")
    assert LocalConfig.from_env() is None
    monkeypatch.setenv("LOCAL_SEGMENT", "on")
    assert LocalConfig.from_env() == LocalConfig()


# ── TTS caching ────────────────────────────────────────────────────────────


def test_the_same_forecast_text_on_two_days_is_two_cache_entries(tmp_path: Path) -> None:
    tts = TTSConfig(voice="narrator", model="fake", settings={}, audio_dir=tmp_path)
    text = "The chance of precipitation is 3 percent."
    tomorrow = DAY + dt.timedelta(days=1)

    assert tts.segment_cache_key("local", text, DAY) != tts.segment_cache_key(
        "local", text, tomorrow
    )
    assert tts.segment_cache_key("local", text, DAY) == tts.segment_cache_key("local", text, DAY)
    # Stories keep the plain text-hash key, so yesterday's audio is still reused.
    assert tts.segment_cache_key("story", text, DAY) == tts.cache_key(text)
    assert tts.segment_cache_key("story", text, tomorrow) == tts.cache_key(text)
