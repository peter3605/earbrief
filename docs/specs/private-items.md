# Private items: forwarded newsletters belong to one listener

Story: EAR-50; `primary_only` sources, EAR-70; segments with no item, EAR-B54. Decisions: `docs/decisions/0004-private-items.md`,
`docs/decisions/0025-primary-only-sources.md`.

## Terms
- A **private item** is a `raw_items` row with `listener_id` set: only that listener may hear it
  or have it counted. A **shared item** has `listener_id` NULL (every feed item, today and after).
- A **`primary_only` source** (`sources.primary_only`, EAR-70) is one whose terms allow personal use
  only, or are unread and wait for Peter (the Decision column of `docs/source-terms.md`). Only the primary listener may hear its items.
- An item is **visible to listener L** when it is shared or private to L, and its source is not
  `primary_only` or L is the primary. One SQL condition says so: `script.VISIBLE_RAW_ITEM`.

## Schema (migration 0020)
- `raw_items.listener_id bigint NULL REFERENCES listeners(id)`. Backfill: every existing row whose
  source has `kind = 'email'` gets `listener_id = 1`. Index on `listener_id` where not null.
- `segments.item_id bigint NULL REFERENCES items(id)`: the item a story segment was written from.
  Existing rows stay NULL, which means "the story's canonical item" (all existing segments are
  listener 1's, so this is exactly today's behaviour).
- Downgrade drops both columns.

## Where private items come from
- `email_in.store` sets `listener_id` on the row it inserts. The owner is the primary listener
  (`listeners.PRIMARY`): nothing records who forwarded a message yet, and at launch only Peter's
  address can forward (the Cloudflare worker's `ALLOWED_SENDERS`). Mapping a forwarder's address to
  a listener comes with accounts; until then every email item is the primary's. No new setting.
- Feed ingest never sets it.

## Clustering is unchanged
Email items still join shared clusters. `stories.independent_source_count`, `max_trust` and
`canonical_item_id` keep their meaning: computed over all members. They are the primary listener's
view while only the primary owns private items, and nothing a non-owner sees may read them.

## A story as listener L sees it
Computed in the candidate load (`script.load_candidates`, `script.load_stories`), for every story:
- **Visible members:** the story's items visible to L. A story with no visible member is not a
  candidate for L at all.
- **Representative item:** the canonical item if visible to L; else the visible member that
  `cluster.canonical` would choose among the visible members (highest trust, longest summary,
  lowest id). Every per-item field of the candidate (`title`, `summary`, `entities`, `claim_type`,
  `cites_source`, `importance`, `topics`, `source`, the section's topic) comes from it.
- **`independent_source_count` and `max_trust`:** computed over the visible members only, with
  `cluster.independent_source_count` and `cluster.publisher_aliases` (decision 0001), and the
  highest visible source trust (the sources' current `trust_score`, which can differ from the
  stored value after a config change).
- **`last_seen_at`** (EAR-50b): the latest `seen_at` over the visible members. `load_candidates`
  leaves out a story whose visible `last_seen_at` falls before the window's start. The stored value
  is never lower, so stories can only drop out, and the owner's are unchanged.
- **`embedding`** (EAR-50b): the representative item's vector.
- **Order:** as today, best first by the representative's importance.
- The candidate carries the representative's item id (e.g. `Pick.item_id`).

For L = the owner (today: the primary), visible members are all members, so every value equals
today's: a test proves the primary's candidates are unchanged. As built, the per-listener values
are computed only for a story with a member hidden from L; every other story keeps its stored
values (including `last_seen_at` and `embedding`).

## After selection
- `_write` stores the representative item id in `segments.item_id` for every story segment.
- Everything that shows or learns from a listener's segment reads the segment's item,
  `COALESCE(g.item_id, st.canonical_item_id)`, not the story's canonical item: feed show notes
  (`web/app.py` `_STORIES`), the feedback page (`_RATED_SEGMENTS`), the admin page
  (`_SEGMENT_STORIES`), chapters and `/listen` (`publish.py` `_SEGMENTS`), and the profile's
  ratings (`profile.py` `_RATINGS`).
- **The item must be visible to the episode's listener (EAR-B54).** Each of those queries applies the
  visibility rule to the item it reads, so an old or unexpected segment with no `item_id` cannot show
  another listener's newsletter or a `primary_only` item through the canonical item. The rule is the
  same one sections and "why" use, whichever way the item was found.
  - The rule has one definition in `script.py`: `visible_raw_item(listener: str = ":listener")`
    returns the SQL, and `VISIBLE_RAW_ITEM` is its value for the default. A query that has only
    episode ids passes the episode's own column (`e.listener_id`), never a caller's listener.
  - A failed check hides the item, never the segment. The row stays, with its position, times and
    rating; title and url are NULL.
  - What the listener sees: "Story N", N being the story's place among the episode's stories, the
    same number everywhere; and no source title or link.
  - In the profile, the signal still counts with its story's vector, and has no topic.
- Not changed: `preferences._KNOWN_TOPICS` (topic names only) and admin `why`
  (`candidates.py` `_SELECT_DAY`, Peter-only; it keeps showing the stored, all-member counts).

## Not covered
- More than one email-in owner, forwarder mapping, per-listener email addresses (with accounts).
- Grounding needs nothing new: it checks a segment against its candidate's fields, which are the
  representative's.
