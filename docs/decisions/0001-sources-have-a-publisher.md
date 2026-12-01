# 0001: Independence is counted by publisher, not by feed

Date: 2026-12-01 · Story: EAR-38 · Status: decided by the orchestrator, flagged for Peter

## Problem
`cluster.independent_source_count` counts distinct `outlet_key(cites_source or sources.name)`. A
source row is one feed, so one publisher with several feeds counts several times: a story in both
ESPN NFL and ESPN NBA has count 2 and passes the single-source rule, and the same holds for the New
York Post's three feeds (EAR-38), BBC's four, NPR's and CNBC's two. And a credit "ESPN" never matches
the feed name "ESPN NFL", so an outlet re-running ESPN's copy corroborates ESPN. Both contradict
DESIGN §3 rule 5 (no laundering) and §7 ("distinct originating outlets"). EAR-38 makes it matter:
its new outlets exist to corroborate ESPN.

## Decision
- Each source has a `publisher`: the outlet as a reader would name it ("ESPN", "New York Post",
  "BBC", "NPR", "CNBC", "NBC Sports"). Optional in `config/sources.yaml`; unset means the source's
  `name`, so a single-feed outlet needs nothing. Stored on `sources` as a nullable `publisher` column
  (migration 0019), written by `sources sync`.
- An item's origin is the old key, `outlet_key(cites_source or name)`, mapped through the publisher
  table: `aliases = {outlet_key(name): outlet_key(publisher)}` for sources with a publisher, origin =
  `aliases.get(k, k)`. So a credit naming a feed ("Pro Football Talk", "NPR News") resolves to the
  same publisher as that feed's own items, and because the count is the old key passed through a
  function, it can only fall, never rise.
- This is a correction toward the design rule, not a change of rule or threshold: no score moves, and
  it can only lower a count, never raise one. Existing `stories.independent_source_count` values are
  not rewritten in bulk; the corrected count applies to stories clustered from deploy on, and to an
  older story when a new item joins it (its count is recomputed and may drop).

## Why not the alternatives
- Merge the feeds into one source per publisher: loses per-feed topics, health and auto-disable.
- Fuzzy-match credits against feed names: guesses, and still counts two feeds of one publisher twice.

## For Peter
It tightens what counts as corroboration. Some stories that ran because two feeds of one publisher
carried them will now be single-source. Listed under "Needs Peter" to confirm.
