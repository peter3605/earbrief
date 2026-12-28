# EAR-B39: Share the spend cap fairly

Story: https://app.notion.com/p/440074d920fe8160ae37db6bd55f3fe0
Depends on: EAR-B38

## Goal
When the global cap stops a morning early, the listeners left out are first in line the next day.
Today the order is listener id, so the newest always lose.

## Context to read
- `docs/specs/run-concurrency.md`, "Who goes first": the contract. Also "The global cap" and "When
  a listener's run crashes".
- `docs/decisions/0028-longest-wait-builds-first.md`.
- `src/earbrief/listeners.py`: `all_listeners`. `src/earbrief/run.py`: `_run_morning`,
  `run_concurrently`. `src/earbrief/delivery.py`: `Due`, `due_listeners`.
- `tests/test_run_concurrency.py`, `tests/test_run_concurrency_more.py`, `tests/test_run_crash.py`,
  `tests/run_crash_support.py`, `tests/test_multi_listener.py`: helpers and existing order tests.
- `README.md` line 53 and the text around it ("With more than one listener"), and the tick section
  near line 1587.

## What to build
- `listeners.build_order` as the spec gives it, used by the morning run and the tick.
- The failure line at the end of the run still goes in id order.
- The best-effort fallback to id order.
- The single retry of a refused `engine.connect()` in `run_concurrently` (from the EAR-B38 review).
- README: say who builds first and why, in the two places that describe the order.
- Tidy: remove the unused `tick_db` and `TICK_DAY` from `tests/test_run_crash.py`, if still unused.

If the new code fails: the primary is picked out before the query, so their episode is built first
and alone whatever happens; the others fall back to id order.

An existing test that relies on id order for non-primary listeners: do not weaken it. Give its
listeners a history that produces the order it needs, or assert the spec's order just as strictly,
and list each such edit in the report. If neither works, stop and report BLOCKED.

## Out of scope
- Any cap, its default or how it is checked. Which listeners are due. Alerts.
- The order of `all_listeners` for its other callers.

## Done when
- [ ] After the primary, listeners build in order of longest wait, then the date-keyed rotation;
      tests cover both, a never-published listener, and `skipped`/`failed` episodes not counting.
- [ ] The same date always gives the same order, and the tie order differs between some dates.
- [ ] A rerun of a date after some listeners published keeps the order, builds nobody twice and
      charges nothing again.
- [ ] A test with a global cap that fits half the listeners, run on two consecutive dates through
      the real run (fake providers), shows everyone has an episode within the two days. It fails
      with id order.
- [ ] The tick uses the same order, with each listener's own local date.
- [ ] The ordering query failing leaves the primary's and the others' episodes built, in id order.
- [ ] The first concurrent connect refused and the second accepted: that listener publishes and the
      run ends `published`. Refused twice: `stage=database`, as today.
- [ ] The narrowed suite passes: the new tests, the test files above, `tests/test_delivery_tick*.py`
      and `tests/test_guards.py`.

## Running the checks
`caffeinate -i scripts/test.sh <paths>`, in the foreground, one run at a time, in small groups that
each finish well under 10 minutes. `FRESH_DB=1` in front clears rows left by a killed run.

## After merge
Nothing new for Peter: production has few listeners and the cap is not reached.

## Paid calls
None.

## Invariants
- EI-6: a rerun has the same order and repeats nothing.
- EI-11: the primary is first and alone; a failure to order never stops an episode.

## Changes
**Fix round 1 (after review PASS).** Read `work/reports/EAR-B39-review.md`.
1. A lost connection while ordering must not cost the remaining listeners. The spec's "Best effort"
   bullet has changed: call `_require_database(conn)`, then use id order; only an unreachable
   database ends the run. Replace `test_a_lost_connection_while_ordering_ends_the_run_after_the_primary`
   with two tests: connection lost but the database reachable (everyone publishes, in id order), and
   database unreachable (`stage=database`, the primary's episode published).
2. The two stale docstrings, `src/earbrief/run.py:22-28` and `tests/test_run_concurrency.py:7`.
3. Add the measured times of `tests/test_build_order*.py` and `tests/test_run_crash*.py` to
   `tests/durations.json`, in its existing format. Leave every other entry, and `DEFAULT_SHARDS`, as
   they are.
Run the three `test_build_order*` files, `test_run_concurrency.py` and the shards script's own tests.
4. (Answer to the fix-round question.) Option (a): set `DEFAULT_SHARDS = 12` in `scripts/shards.py`
   and update the two README lines that say 9 (213, 219). Decision 0021 names no number, so it does
   not change. Do not edit `CLAUDE.md`; the orchestrator logs that for Peter.
