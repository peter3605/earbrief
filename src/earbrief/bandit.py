"""Exploration: Thompson sampling over topic arms, with graduation (design section 9).

Each topic is an arm with a ``Beta(alpha, beta)`` posterior in ``bandit_arms``,
seeded from the section 9.0 priors (:data:`earbrief.profile.PRIORS`). The
posteriors themselves are written by one job only, the nightly
:func:`earbrief.profile.update`; this module reads them.

- **Reward is a thumb** (EAR-25): podcast apps fetch the whole episode, so the
  server cannot see completes and skips. A *trial* is a rated exploration
  segment. Unrated is no trial at all, never a failure: thumbs are sparse, and
  counting silence as "skipped" would sink every arm. Graduation is slow as a
  result, and that is accepted.
- **How many slots** (:func:`exploration_slots`): 3 a day on days 1-3 after
  setup, 2 on days 4-13 and 1 from day 14 (section 9.0, point 6). Day 1 is the
  day ``profile.seeded_at`` falls on.
- **Which topics** (:func:`thompson_order`): one draw from each candidate arm's
  posterior, highest first. Selection walks that order and takes the first
  topics it can actually air, which is Thompson sampling restricted to the
  arms that have an eligible story today. A disabled (excluded) arm and a
  graduated one are never drawn.
- **Graduation** (:func:`graduates`): an arm with at least
  :data:`GRADUATION_TRIALS` rated trials whose posterior mean is above the
  median of the profile's topic weights has proved itself. It joins
  ``topic_weights`` and stops being explored; it competes for normal slots
  like any other topic, which it always could.

Where the picks go is :func:`earbrief.rank.select`'s business: story positions 4
up to the one before last, never first or last.
"""

from __future__ import annotations

import datetime as dt
import random
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

#: Rated exploration trials an arm needs before it can graduate.
GRADUATION_TRIALS = 8
#: The "median" with no profile topics to compare against: a ``Beta(1, 1)`` arm's mean.
NO_PROFILE_MEDIAN = 0.5


@dataclass(frozen=True)
class Arm:
    topic: str
    alpha: float
    beta: float
    trials: int = 0
    disabled: bool = False
    graduated: bool = False

    @property
    def mean(self) -> float:
        return self.alpha / (self.alpha + self.beta)

    @property
    def explorable(self) -> bool:
        return not self.disabled and not self.graduated


def day_number(episode_date: dt.date, seeded_on: dt.date | None) -> int | None:
    """Which day since setup ``episode_date`` is, setup's own day being 1.

    None without a setup. An episode dated before setup counts as day 1.
    """
    if seeded_on is None:
        return None
    return max(1, (episode_date - seeded_on).days + 1)


def exploration_slots(day: int | None) -> int:
    """Exploration slots on ``day`` since setup: front-loaded, 3, then 2, then 1.

    Section 9.0 asks for 3 on days 1-3, 2 on days 4-7, "decaying to the
    steady-state 1 by day 14". 2 holds until day 14: the first fortnight's job is
    collecting signal, and thumbs come in slower than the completes the design
    assumed. Without a setup (``None``) it is the steady state.
    """
    if day is None or day >= 14:
        return 1
    if day <= 3:
        return 3
    return 2


def thompson_order(arms: Iterable[Arm], rng: random.Random) -> list[str]:
    """Explorable arms' topics, ordered by one draw from each posterior, highest first.

    Ties in the draw (vanishingly rare) keep topic order, so a seeded ``rng``
    gives the same order every time.
    """
    candidates = sorted((a for a in arms if a.explorable), key=lambda a: a.topic)
    draws = [(rng.betavariate(a.alpha, a.beta), a.topic) for a in candidates]
    return [topic for _, topic in sorted(draws, key=lambda d: -d[0])]


def episode_rng(episode_date: dt.date) -> random.Random:
    """The draws for one episode: a re-run of the same day samples the same arms."""
    return random.Random(episode_date.toordinal())


def profile_median(topic_weights: Mapping[str, float], *, excluding: str | None = None) -> float:
    """The median topic weight, leaving out ``excluding``; 0.5 with none to compare."""
    values = [float(w) for t, w in topic_weights.items() if t != excluding]
    return statistics.median(values) if values else NO_PROFILE_MEDIAN


def graduates(arms: Sequence[Arm], topic_weights: Mapping[str, float]) -> list[Arm]:
    """The arms that graduate now: tried at least 8 times and better than the median.

    An arm's own weight is left out of the median it is compared with, so a
    topic cannot raise the bar it has to clear. Disabled and already-graduated
    arms are never candidates.
    """
    return [
        a
        for a in arms
        if a.explorable
        and a.trials >= GRADUATION_TRIALS
        and a.mean > profile_median(topic_weights, excluding=a.topic)
    ]
