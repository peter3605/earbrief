"""What we say about when an episode arrives (EAR-B56, ``docs/specs/delivery-words.md``).

The only place that writes a delivery time, or says "morning" about when an episode comes: pages,
job messages and the API take these sentences, so none can promise a time the schedule does not
keep. Pure functions of ``by_time_zone``, the ``DELIVERY_BY_TIME_ZONE`` flag as
:class:`earbrief.delivery.DeliveryConfig` reads it. No date and no listener goes in: the time is
never converted, because the zone picker changes without a reload and a converted time goes stale
when clocks change (decision 0036). We say when we start, never when we finish.
"""

from __future__ import annotations

import datetime as dt

from earbrief import delivery


def _hour(at: dt.time) -> str:
    """``05:00`` as ``5am``: the constants are all on the hour."""
    return f"{at.hour % 12 or 12}{'am' if at.hour < 12 else 'pm'}"


def schedule(by_time_zone: bool) -> str:
    """The standing answer to "when?": the zone picker's hint and the API's ``/me``."""
    if by_time_zone:
        return f"Your episode is usually ready by {_hour(delivery.CHECK_FROM)} in your time zone."
    start = _hour(delivery.RUN_STARTS_NEW_YORK)
    return f"We start making your episode at {start} New York time every day."


def first_episode(by_time_zone: bool) -> str:
    """For a listener whose first episode comes from the next daily run, not a job."""
    if by_time_zone:
        return (
            "Your first episode arrives in the morning, usually by "
            f"{_hour(delivery.CHECK_FROM)} in your time zone."
        )
    return (
        "We\u2019ll make your first episode in the next daily run, which starts at "
        f"{_hour(delivery.RUN_STARTS_NEW_YORK)} New York time."
    )


def run_start(by_time_zone: bool) -> str:
    """The short label on the ``/how-it-works`` diagram."""
    if by_time_zone:
        return f"{delivery.BUILD_FROM:%H:%M} local"
    return f"{delivery.RUN_STARTS_NEW_YORK:%H:%M} ET"
