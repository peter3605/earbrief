"""One row per daily run: per-stage timings, usage and cost (EAR-B6, design section 11).

Revision ID: 0016
Revises: 0015

Design section 11 asks for "one row per run in a ``pipeline_runs`` table with
per-stage timings and token counts". It is per run, not per episode: a day
that failed at script and was re-run has two rows, and the first is exactly the
one worth seeing. So nothing is unique here, and the row hangs off the episode
date, not the episode, since a run can fail before there is an episode.

- ``started_from`` is the episode's status when the run began (null: there was
  no episode), and ``outcome`` is ``published`` or the stage that failed, as
  the run's last log line has it.
- ``stage_ms`` maps each stage the run reached to how long it took. A failed
  stage is timed too, up to the failure. Rank is not timed: it is not built.
- ``tokens``, ``tts_characters`` and ``cost_cents`` are this run's usage, not
  the day's: ``daily_spend`` and ``episodes.cost_cents`` keep the day's.
  ``cost_cents`` is fractional for that reason; whole cents per run would add
  up to more than the day spent.
- ``grounding_checked`` and ``grounding_rejected`` are the script stage's
  counts. Null when the run did not script, so a run that resumed at TTS does
  not read as a perfect grounding day.
"""

from __future__ import annotations

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE pipeline_runs (
          id                  bigserial PRIMARY KEY,
          listener_id         bigint NOT NULL DEFAULT 1,
          episode_date        date NOT NULL,
          started_at          timestamptz NOT NULL,
          finished_at         timestamptz NOT NULL,
          started_from        text,
          outcome             text NOT NULL,
          stage_ms            jsonb NOT NULL DEFAULT '{}'
            CHECK (jsonb_typeof(stage_ms) = 'object'),
          tokens              int NOT NULL DEFAULT 0 CHECK (tokens >= 0),
          tts_characters      int NOT NULL DEFAULT 0 CHECK (tts_characters >= 0),
          cost_cents          numeric(10,4) NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
          grounding_checked   int CHECK (grounding_checked >= 0),
          grounding_rejected  int CHECK (grounding_rejected >= 0),
          CHECK (finished_at >= started_at),
          CHECK (grounding_rejected <= grounding_checked)
        )
    """)
    op.execute("CREATE INDEX pipeline_runs_by_date ON pipeline_runs (listener_id, episode_date)")


def downgrade() -> None:
    op.execute("DROP TABLE pipeline_runs")
