"""Episode-level ``fetch`` events, derived from the raw ``range`` rows.

Revision ID: 0014
Revises: 0013

The listening test (EAR-25, ``docs/listening-test.md``) showed Apple Podcasts
fetching the whole episode within two seconds of play, so byte ranges say
nothing about which segments were heard. What they do say, in every podcast
app, is that an episode was fetched, when, and by which device. The
sessionizer (:mod:`earbrief.sessionize`) writes one ``fetch`` row per fetch.

A fetch row carries the ``request_id`` of the fetch's first request. The
partial unique index makes that the fetch's identity, so re-running the
sessionizer, or two runs racing, can never write a fetch twice.

``start``, ``progress``, ``complete`` and ``skip`` stay allowed: nothing writes
them now, but a web player (EAR-B12) could.
"""

from __future__ import annotations

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE listen_events
          DROP CONSTRAINT listen_events_event_check,
          ADD CONSTRAINT listen_events_event_check CHECK (event IN
            ('range','fetch','start','progress','complete','skip'))
    """)
    op.execute("""
        CREATE UNIQUE INDEX listen_events_one_fetch_per_request
          ON listen_events (request_id) WHERE event = 'fetch'
    """)


def downgrade() -> None:
    # Fetch rows are derived; the range rows they came from are kept.
    op.execute("DELETE FROM listen_events WHERE event = 'fetch'")
    op.execute("DROP INDEX listen_events_one_fetch_per_request")
    op.execute("""
        ALTER TABLE listen_events
          DROP CONSTRAINT listen_events_event_check,
          ADD CONSTRAINT listen_events_event_check CHECK (event IN
            ('range','start','progress','complete','skip'))
    """)
