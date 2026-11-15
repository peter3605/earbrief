"""A claim type for items that are not news.

Revision ID: 0013
Revises: 0012

A quiz, puzzle, listicle or "guess the ..." item is not a story. Normalize now
marks one with ``claim_type = 'not_news'`` (prompt version n2) and eligibility
never lets it run. ``event_type`` could not carry this: it is free text the
model invents.
"""

from __future__ import annotations

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE items
          DROP CONSTRAINT items_claim_type_check,
          ADD CONSTRAINT items_claim_type_check CHECK (claim_type IN
            ('reported_fact','analysis','opinion','speculation','not_news'))
    """)


def downgrade() -> None:
    # Stories reference items, so they cannot simply be deleted. speculation is
    # the old value that is likewise never eligible.
    op.execute("UPDATE items SET claim_type = 'speculation' WHERE claim_type = 'not_news'")
    op.execute("""
        ALTER TABLE items
          DROP CONSTRAINT items_claim_type_check,
          ADD CONSTRAINT items_claim_type_check CHECK (claim_type IN
            ('reported_fact','analysis','opinion','speculation'))
    """)
