"""Sources only the primary listener may hear (EAR-70, docs/decisions/0025).

Revision ID: 0032
Revises: 0031

``sources.primary_only`` marks a source whose terms allow personal use only, or are unread
(docs/source-terms.md). Everyone but the primary listener is shown nothing from it.

``config/sources.yaml`` is where a source is marked and ``sources sync`` copies the mark here,
but a deploy runs only the migrations, and a new listener's first-episode job does not sync. So
the sources marked on the day this shipped are marked here too, and no job between the deploy
and the next morning run can air one. Later changes come from the file.

Purely additive; the downgrade drops the column.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None

#: The ``primary_only`` sources of config/sources.yaml on 2026-12-21. Frozen: do not edit.
MARKED = (
    "NPR News",
    "BBC News World",
    "The Guardian World",
    "PBS NewsHour Politics",
    "NPR Science",
    "WTOP Local",
    "WAMU",
    "ESPN NFL",
    "ESPN NBA",
    "ESPN MLB",
    "ESPN NHL",
    "New York Post NFL",
    "New York Post NBA",
    "New York Post NHL",
    "Pro Football Talk",
    "Baltimore Ravens",
    "Baltimore Orioles (MLB.com)",
    "ESPN Soccer",
    "BBC Sport Football",
    "BBC Sport Tennis",
    "BBC Sport Golf",
    "Formula 1",
    "Ars Technica",
    "The Verge",
    "OpenAI News",
    "Google AI Blog",
    "AWS News Blog",
    "The GitHub Blog",
    "The Cloudflare Blog",
    "CNBC Top News",
    "CNBC Earnings",
    "MarketWatch Top Stories",
)


def upgrade() -> None:
    op.execute("ALTER TABLE sources ADD COLUMN primary_only boolean NOT NULL DEFAULT false")
    op.get_bind().execute(
        sa.text("UPDATE sources SET primary_only = true WHERE name = ANY(:names)"),
        {"names": list(MARKED)},
    )


def downgrade() -> None:
    op.execute("ALTER TABLE sources DROP COLUMN primary_only")
