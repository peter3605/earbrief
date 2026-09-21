"""Core schema: sources, raw capture, normalized items, stories, episodes.

Revision ID: 0001
Revises:
Create Date: 2026-09-20

The seven tables of design section 6 that the v0 pipeline needs. The learning
tables (``listen_events``, ``preferences``, ``profile``, ``bandit_arms``) are
also in section 6 but arrive with the stories that use them, so they are not
here — a table with no reader is a guess about a schema nobody has tried yet.

Written as SQL rather than ``op.create_table`` so this file can be read
side by side with section 6 and checked line for line.
"""

from __future__ import annotations

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Reverse creation order: every drop happens before the table it references.
_TABLES = (
    "segments",
    "episodes",
    "story_items",
    "stories",
    "items",
    "raw_items",
    "sources",
)


def upgrade() -> None:
    # items.embedding and stories.embedding are vector columns, so the
    # extension has to exist before the tables that use it.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.execute("""
        CREATE TABLE sources (
          id            bigserial PRIMARY KEY,
          name          text NOT NULL,
          kind          text NOT NULL CHECK (kind IN ('rss','api','email','sitemap')),
          class         text NOT NULL CHECK (class IN
                          ('wire','outlet','primary','reporter','newsletter')),
          url           text,
          trust_score   numeric(3,2) NOT NULL CHECK (trust_score BETWEEN 0 AND 1),
          topics        text[] DEFAULT '{}',
          enabled       boolean NOT NULL DEFAULT true,
          etag          text,
          last_modified text,
          last_ok_at    timestamptz,
          fail_count    int NOT NULL DEFAULT 0
        )
    """)

    # Append-only by design: this is the offline-replay substrate (section 6's
    # design notes, and section 10's replay harness). Everything downstream is
    # derivable from it, which only holds while nothing rewrites it. Add no
    # UPDATE path here.
    op.execute("""
        CREATE TABLE raw_items (
          id           bigserial PRIMARY KEY,
          source_id    bigint NOT NULL REFERENCES sources(id),
          external_id  text NOT NULL,
          url          text NOT NULL,
          raw_title    text NOT NULL,
          raw_body     text,
          author       text,
          published_at timestamptz,
          fetched_at   timestamptz NOT NULL DEFAULT now(),
          content_hash text NOT NULL,
          UNIQUE (source_id, external_id)
        )
    """)

    op.execute("""
        CREATE TABLE items (
          id            bigserial PRIMARY KEY,
          raw_item_id   bigint NOT NULL UNIQUE REFERENCES raw_items(id),
          title         text NOT NULL,
          summary       text NOT NULL,
          topics        text[] NOT NULL,
          entities      jsonb NOT NULL,
          event_type    text NOT NULL,
          claim_type    text NOT NULL CHECK (claim_type IN
                          ('reported_fact','analysis','opinion','speculation')),
          cites_source  text,
          importance    int NOT NULL CHECK (importance BETWEEN 1 AND 5),
          embedding     vector(1536) NOT NULL,
          model_version text NOT NULL
        )
    """)

    op.execute("""
        CREATE TABLE stories (
          id                       bigserial PRIMARY KEY,
          canonical_item_id        bigint NOT NULL REFERENCES items(id),
          first_seen_at            timestamptz NOT NULL,
          last_seen_at             timestamptz NOT NULL,
          independent_source_count int NOT NULL DEFAULT 1,
          max_trust                numeric(3,2) NOT NULL,
          embedding                vector(1536) NOT NULL,
          parent_story_id          bigint REFERENCES stories(id)
        )
    """)

    op.execute("""
        CREATE TABLE story_items (
          story_id bigint REFERENCES stories(id),
          item_id  bigint REFERENCES items(id),
          PRIMARY KEY (story_id, item_id)
        )
    """)

    # listener_id defaults to 1 everywhere; multi-listener is a later migration,
    # not a rewrite. The UNIQUE is what makes a nightly re-run idempotent
    # instead of publishing a second episode for the same morning.
    op.execute("""
        CREATE TABLE episodes (
          id            bigserial PRIMARY KEY,
          listener_id   bigint NOT NULL DEFAULT 1,
          episode_date  date NOT NULL,
          status        text NOT NULL,
          audio_url     text,
          duration_ms   int,
          cost_cents    int,
          published_at  timestamptz,
          UNIQUE (listener_id, episode_date)
        )
    """)

    op.execute("""
        CREATE TABLE segments (
          id               bigserial PRIMARY KEY,
          episode_id       bigint NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
          story_id         bigint NOT NULL REFERENCES stories(id),
          position         int NOT NULL,
          script_text      text NOT NULL,
          audio_url        text,
          start_ms         int,
          end_ms           int,
          was_exploration  boolean NOT NULL DEFAULT false,
          predicted_score  numeric,
          UNIQUE (episode_id, position)
        )
    """)

    # Cosine ivfflat, per section 6's design notes. `lists` is tuned to row
    # count; 100 suits the few thousand items a day this ingests. An ivfflat
    # index built on an empty table is valid but unselective until it is
    # reindexed with data — harmless here, since nothing queries it yet.
    op.execute(
        "CREATE INDEX items_embedding_idx ON items "
        "USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)"
    )
    op.execute(
        "CREATE INDEX stories_embedding_idx ON stories "
        "USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)"
    )


def downgrade() -> None:
    for table in _TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
    # The extension is left in place: it is database-wide and something else
    # may be using it.
