"""The pipeline's shape is fixed by design section 7.

What the run does with that shape is tested in ``test_run.py``.
"""

from __future__ import annotations

from earbrief.worker import STAGES
from earbrief.worker.pipeline import RESUME_AT


def test_stages_are_the_seven_in_design_order() -> None:
    assert STAGES == (
        "ingest",
        "normalize",
        "cluster",
        "rank",
        "script",
        "tts",
        "publish",
    )


def test_every_episode_status_has_a_place_to_resume() -> None:
    # The statuses design section 6 gives episodes.status (the column has no CHECK).
    statuses = {"pending", "scripted", "rendered", "published", "failed"}

    assert set(RESUME_AT) == statuses | {None}
    assert all(stage is None or stage in STAGES for stage in RESUME_AT.values())
