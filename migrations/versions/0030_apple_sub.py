"""Sign in with Apple: the Apple user id on a user (EAR-B26a).

Revision ID: 0030
Revises: 0029

``users.apple_sub`` is the stable ``sub`` claim of an Apple identity token, set when the user signs
in with Apple for the first time (matched by verified email) or links Apple while signed in
(``docs/specs/api.md``, decision 0016). Unique, so one Apple identity belongs to one user; nullable,
so every existing row stays valid. Purely additive (EI-10); the downgrade drops the column.
"""

from __future__ import annotations

from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN apple_sub text UNIQUE")


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN apple_sub")
