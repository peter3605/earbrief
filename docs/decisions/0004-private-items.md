# 0004: Email items are private to a listener; stories are seen per listener

Date: 2026-12-01 · Story: EAR-50 · Status: decided by the orchestrator

## Context
Forwarded newsletters (email-in) feed the shared story pool. With a second listener, Peter's paid
newsletters could air in someone else's episode, and a story corroborated only by a newsletter
would pass the single-source rule for everyone. Stories are shared, and every listener-facing
field of a story (title, summary, source, show-notes link, chapter title) comes from its canonical
item, which can itself be a newsletter. Spec: `docs/specs/private-items.md`.

## Decision
- **Tag the item, not the source:** `raw_items.listener_id`, NULL for shared items. The story notes
  suggest it, and it allows per-forwarder ownership later without a source per listener.
- **Owner today is the primary listener**, fixed in code. Nothing records the forwarder, and only
  Peter's address may forward. No setting.
- **Clustering stays shared and unchanged; each listener's view is computed at candidate load**:
  visible members, a representative item, and counts over visible members. The stored counts stay
  the all-member values, so the primary's episodes and every existing test are unchanged.
- **Segments record the item they were written from** (`segments.item_id`), and every listener-facing
  page reads it, so show notes and chapters never fall back to a private canonical item.

## Why not the alternatives
- Filter at selection only: a newsletter would still count toward another listener's sources, and
  its headline could still be the canonical title (the story notes warn about the first).
- Keep email items out of clustering: the primary would lose newsletter corroboration it has today.
- Store per-listener counts on stories: one column set per listener; recomputed on every join.
- Recompute the representative in each page query: the same choice in five SQL queries drifts.

## Revisit when
Accounts let other listeners forward mail (map the forwarder to a listener at email-in), or the
candidate load gets slow (precompute shared-only counts at cluster time).
