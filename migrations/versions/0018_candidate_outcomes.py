"""Candidate outcomes: why each story was or was not in an episode (EAR-39).

Revision ID: 0018
Revises: 0017

One row per story in a listener's candidate window for a date, with its score
and its outcome (picked, exploration, or the reason it was left out). Today
those reasons are recomputed and lost; ``python -m earbrief.admin why`` reads
this table instead. The contract is ``docs/specs/candidate-log.md``.

Purely additive: a new table nothing else depends on, so existing rows stay
valid and the downgrade is a DROP.
"""

from __future__ import annotations

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

_OUTCOMES = (
    "picked",
    "exploration",
    "single_source",
    "recently_aired",
    "claim_type",
    "preference_exclude",
    "source_cap",
    "analysis_cap",
    "topic_floor",
    "dropped_grounding",
    "dropped_script",
    "not_selected",
)


def upgrade() -> None:
    allowed = ", ".join(f"'{o}'" for o in _OUTCOMES)
    op.execute(f"""
        CREATE TABLE candidate_outcomes (
          listener_id  bigint NOT NULL REFERENCES listeners(id),
          episode_date date NOT NULL,
          story_id     bigint NOT NULL REFERENCES stories(id),
          outcome      text NOT NULL CHECK (outcome IN ({allowed})),
          score        numeric,
          position     int,
          detail       jsonb NOT NULL DEFAULT '{{}}',
          created_at   timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (listener_id, episode_date, story_id)
        )
    """)
    op.execute("""
        CREATE INDEX candidate_outcomes_by_score
          ON candidate_outcomes (listener_id, episode_date, score DESC)
    """)


def downgrade() -> None:
    op.execute("DROP TABLE candidate_outcomes")
