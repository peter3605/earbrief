"""Helpers shared by the halves of test_delivery_tick_probes (EAR-69b). Not a test file."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import Engine, text

FEED_DAY = dt.date(2026, 12, 2)


def morning_runs_dates(engine: Engine) -> list[dt.date]:
    with engine.connect() as conn:
        return list(conn.execute(text("SELECT episode_date FROM morning_runs")).scalars())
