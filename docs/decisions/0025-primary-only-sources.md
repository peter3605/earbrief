# 0025: Personal-use sources are marked on the source and hidden by the one visibility rule

Date: 2026-12-21 · Story: EAR-70 · Status: Peter decided the policy in EAR-49; the design below is
proposed in the EAR-70 pull request

## Context
EAR-49 decided that sources whose terms allow personal use only, or are unread, feed the primary
listener's episode and nobody else's. EAR-50 already hides forwarded newsletters per listener.
Specs: `docs/specs/private-items.md`, `docs/specs/topic-catalog.md`.

## Decision
- **The mark is on the source** (`primary_only` in `config/sources.yaml`, synced to `sources`), not
  on each item. Terms belong to the source, and clearing one in EAR-71 frees its past items too.
- **It joins `script.VISIBLE_RAW_ITEM`**, the condition ranking and the sources view share. Finding
  the stories to recompute uses the negation of the same condition, so the two cannot drift.
- **Migration 0032 also marks the 32 sources by name.** A deploy runs migrations but not
  `sources sync`, and a first-episode job does not sync, so without this a job between the deploy
  and the next morning run could air them. The list is frozen; the file is the source of truth.
- **Topics without enough public outlets are `hidden`, not deleted from the file.** They keep their
  key and the sources they wait for, sync stores them as not enabled, and the 15-topic minimum
  stands. A topic that is offered cannot name a `primary_only` source.

## Options considered
- Set `raw_items.listener_id = 1` at ingest: reuses 0004 as is, but `raw_items` is append-only, so
  clearing a source later would leave its old items private, and existing items need a backfill.
- Drop the topics from the file: the catalog would fall to 4, under the loader's minimum.
- Count only public outlets but let an offered topic name `primary_only` sources: the file would
  then suggest coverage a listener never gets.

## Revisit when
A source is cleared (remove its mark, then add it to its topics or unhide them; EAR-71 did this for
20 sources on 2026-12-21, leaving 12), or a second listener gets a personal feed of their own.
