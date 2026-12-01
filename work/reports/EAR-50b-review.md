# EAR-50b review report

Verdict: PASS
Summary: For a story with a member hidden from the listener, `_as_listener_sees` now takes `last_seen_at` from the latest visible member and `embedding` from the representative item. `load_candidates` drops the story when that recency is before the window start. The change is small and touches only hidden-member stories, so the primary's path is unchanged. It follows the spec bullets and the EAR-50 reviewer's suggested fix exactly. The tests would fail if the stored all-member values leaked through.

Findings:
- [Note] src/earbrief/script.py:617, 703: the visible `seen_at` uses the same `COALESCE(published_at, fetched_at)` as `cluster._MEMBERS`/`_refresh`, and `_refresh` runs on every join. So the visible max is never above the stored `last_seen_at`. That is why skipping an upper-bound (`< end`) re-check is safe, and why a non-owner's stories can only drop out (EI-1).
- [Note] src/earbrief/script.py:705: the window check sits inside the hidden-member branch. Stories with nothing hidden keep the SQL filter on stored values, so the owner's results are exactly as before. `test_the_primarys_recency_and_vector_equal_the_stored_columns` (tester) proves this on a pool with email items.
- [Note] src/earbrief/script.py:617: `_VISIBLE_MEMBERS` now returns a 1536-float vector for each visible member. This only covers stories in the 48-hour window that have a hidden member, so memory on the box stays small.
- [Note] rank.py:324: `newest` (the recency anchor) is computed from the guest's own pool, so lowering one story's recency can shift the others' relative recency for that guest. That is the intended effect of "recency from the items they can see", not a leak.
- [Note] tests/test_private_items.py: the embedding test moves the feed item's vector after clustering. It would pass whichever item was canonical, but the fixture's docstring says the newsletter is canonical, which is the case the brief names.

Invariants checked: EI-1 (no threshold or rule touched; guest stories are a subset with recency <= the primary's, tested), EI-4 (a non-owner's text, counts, recency and vector come only from `listener_id IS NULL OR = :listener` members), EI-6 (deterministic order; load-twice test), EI-11 (no setting; the primary's path is unchanged), EI-3/EI-9 (no provider calls), EI-10 (no migration). All hold.
For the orchestrator: none. The spec's old "Known gap (EAR-50b)" paragraph is removed, and the new "As built" sentence matches the code. EAR-50b has no board story; grooming it is still listed under Needs Peter.
