# EAR-B54 review report

Verdict: PASS
Summary: All five queries that fall back to the canonical item now apply the one visibility rule,
against the episode's own listener. A failed check hides title and link and keeps the row. The change
is small, matches the spec, and leaves the primary's output as it was.

Findings:
- [Note] src/earbrief/profile.py:516: `_RATINGS` became a function with a lazy import, because `script`
  imports `profile`. This follows `script.py`'s own lazy import of `cluster`. If a third module needs
  it, move the rule to a small module that imports neither.
- [Note] tests/test_hidden_items.py `ID_ONLY`: the scan's exemption is a string removed from any query
  in any file, not only `why.py`. A later query using exactly that text would be missed. The scan also
  only sees the COALESCE fallback, as the brief asks, not a query that joins on `item_id` alone.
- [Note] README.md:433: the text covers segments with no `item_id`. The code (and the spec) also hides
  an item named by `item_id` when the rule fails, so if a source is marked `primary_only` later,
  guests' older episodes change to "Story N" on every page. This is as specified.
- [Note] src/earbrief/web/app.py `_SOURCES`: the admin page's sources table still lists every source
  name. It was there before, is Peter's page, and the implementer reported it.

Checked beyond the reports:
- `raw_items.url`, `items.title` and `stories.canonical_item_id` are NOT NULL, and a story segment must
  have a `story_id` (migration 0004). So a NULL title means "hidden" only, the inner joins lose no row,
  and the numbering agrees across pages.
- The other readers of `canonical_item_id` (`preferences`, `candidates`, `script`'s candidate query) are
  out of scope or already handled by `_as_listener_sees`.
- The added joins are on primary keys; no new round trip or unbounded query. No migration or setting.
- The test_signals.py edit only follows the rename; its assertions are unchanged.
- Ran `scripts/test.sh` on test_hidden_items, test_hidden_items_probes and test_signals: 36 passed,
  `== all checks passed`. I did not rerun the other files the tester lists.

Invariants checked: EI-4, EI-6, EI-8, EI-10, EI-11 hold for everything rendered from the database; see
the published-MP3 point below for EI-4. EI-1, EI-2, EI-3, EI-5, EI-7, EI-9 are not touched.

For the orchestrator:
- I agree with the tester: chapter titles are also written into each MP3's ID3 tag at publish, and this
  change does not rewrite files already published. A guest's old episode with such a segment would still
  carry the headline in its file. Nobody has checked whether any exist; a backfill is out of scope.
  Log it under "Needs Peter" with a read-only count for production: segments of non-primary listeners'
  published episodes whose item (`COALESCE(item_id, canonical_item_id)`) fails the visibility rule.
