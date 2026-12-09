# EAR-69c: Test cleanup follow-ups

Story: none on the board (an orchestrator follow-up from the EAR-69b and EAR-B34 reviews; a Needs Peter
entry asks Peter to groom it).
Depends on: EAR-69b (done), EAR-B34 (done)

## Goal
A run that stops part-way can no longer break the next run's setup, and two small test-hygiene items
from EAR-B34's review are closed. Test-only change: no application code.

## Context to read
- `work/reports/EAR-69b-review.md`: should-fix 1 and 2.
- `work/reports/EAR-B34-review.md`: the "Covers:" docstrings and the `_blocked_signin` timeout note.
- `tests/conftest.py`: `clear_other_listeners` and the `conn` fixture.
- `tests/test_run_concurrency.py` ~line 189: the `committed` fixture's `wipe()`.
- `tests/test_schema.py`: `test_conn_cleanup_removes_listeners_that_have_referencing_rows`.
- `tests/test_api.py` ~line 907: `_blocked_signin`.
- `docs/conventions.md`, Layout and Tests.

## What to build
1. **`committed` wipe.** In `tests/test_run_concurrency.py`, `wipe()` calls `clear_other_listeners`
   (imported from conftest, or moved to a support module if conftest imports are awkward) instead of
   its bare `DELETE FROM listeners WHERE id <> 1`. Look for any other fixture in `tests/` with the
   same bare delete on committed rows, and change those the same way.
2. **Deeper cleanup.** `clear_other_listeners` also clears rows that block deleting a leftover user or
   listener one step further away. That includes at least `sessions` and `signin_links` rows for
   users who will be deleted, and any other non-cascading reference to `users` (or to a table the
   function deletes from). Prefer following the catalog, as the function already does, so a table
   added later is covered. Listener 1 and the users it belongs to, along with their rows, are kept.
   - If deleting listeners does not delete their users today, keep that behaviour. Only clear what
     would otherwise raise.
3. **The probe test.** Extend `test_conn_cleanup_removes_listeners_that_have_referencing_rows`, or add
   a sibling test, with a leftover listener whose user has a session and a sign-in link. The cleanup
   must succeed and leave listener 1 intact. The test must fail against the current function, so
   create every row it needs itself and depend on no leftovers.
4. **B34 nits.**
   - Bring the "Covers:" docstrings of `tests/test_api.py` and `tests/test_apple.py` up to date.
     test_api.py gains "two first sign-ins at once (lock wait, a sub taken before the write, a holder
     who cannot sign in), on committed rows". test_apple.py's "a fetch error" becomes "a fetch error,
     and its one warning with no token".
   - In `_blocked_signin`, if waiting for the block times out, end the blocked backend
     (`pg_terminate_backend`) and close its connection before re-raising, so a shard fails rather
     than hangs.

## Out of scope
Application code, any migration, the shard plan (`scripts/shards.py`, `tests/durations.json`) unless a
moved test makes a file exceed 240 s, and narrowing or removing any existing assertion.

## Done when
- [ ] `committed` in test_run_concurrency.py (and any like it) uses the shared cleanup. Checked by
      reading the code and by the suite passing.
- [ ] A leftover listener whose user has a session and a sign-in link is cleaned up by `conn` and by
      `committed`-style wipes. Covered by a test that fails against the old function.
- [ ] The two Covers docstrings list the new tests.
- [ ] `_blocked_signin` terminates and closes the blocked connection on timeout. This is read in
      review; no test is required for a timeout path.
- [ ] `scripts/test.sh tests/test_schema.py tests/test_run_concurrency.py tests/test_api.py
      tests/test_apple.py` ends with `== all checks passed`. The tester also runs all nine shards
      (`--shard 1/9` ... `9/9`), because conftest changes reach every test.

## After merge (Peter)
none

## Paid calls
none

## Invariants
EI-3: `scripts/test.sh` and its environment are unchanged. No other invariant is touched.

## Changes
- 2026-12-09 (fix round 1, answering BLOCKED): the cleanup is bounded. It deletes non-cascading refs
  to `listeners`, then non-cascading refs to the leftover users, and walks no further. A leftover it
  does not reach makes it raise a foreign-key error rather than delete more. The tester's
  `test_conn_cleanup_ends_on_a_reference_cycle` was written in this task against the earlier
  recursive design, so it is not an existing suite test. It changes to expect that refusal on the
  two-table case (`ForeignKeyViolation`, rolled back), and keeps its self-reference and termination
  checks.
