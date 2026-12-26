# EAR-B39 test report

Status: PASS
Suite: scripts/test.sh in 7 narrowed groups, 260 passed, 0 skipped, 0 failed. Last line of each,
the final run included: `== all checks passed`. The full suite was not run (CLAUDE.md rule 14).

Done when (files: O = test_build_order.py, R = test_build_order_run.py, M = test_build_order_more.py):
- Longest wait, then rotation; never published; skipped/failed not counting: proven by O
  `test_the_primary_is_first_then_the_longest_wait`, `test_a_listener_never_published_...`,
  `test_only_an_episode_published_before_the_date_counts`, `test_ties_rotate_by_date_...`; in a real
  run by R `test_the_run_builds_the_primary_then_the_longest_wait` (concurrency 1 and 2)
- Same date same order, ties differ between dates: proven by O `test_ties_rotate_by_date_...`
- Rerun keeps the order, builds nobody twice, charges nothing again: proven by R `test_a_rerun_keeps_...`
- Cap over two days: proven by R `test_a_cap_that_fits_only_some_...`. That id order fails it: proven
  by M `test_id_order_would_leave_the_same_guests_out_two_days_running` (same two guests both days)
- Tick, own local date: proven by R `test_the_tick_orders_by_each_listeners_own_local_date`, O
  `test_each_listener_is_judged_by_their_own_date`, M `test_a_tick_builds_the_primary_then_...`
- Ordering query fails, id order: proven by R `test_a_failed_ordering_leaves_every_episode_...`, and M
  for a statement timeout and in a tick
- Connect refused once / twice: proven by R `test_a_refused_connection_is_tried_once_more[1]`, `[2]`
- Narrowed suite: passes (the new tests, run_concurrency*, run_crash*, multi_listener,
  delivery_tick*, guards; also shards)

Also checked: the last line names the first failure in id order when the build order is the reverse
(M). The edits to existing tests only set start dates; no assertion was changed. `tick_db` and
`TICK_DAY` are gone from test_run_crash.py. README describes the order in both places.

Tests added:
- tests/test_build_order_more.py (9): last line in id order; the longest wait builds the stories,
  alone, when the primary fails before cluster; statement timeout; tick with the primary, ordering
  working and broken, concurrency 1 and 2; the id-order contrast

Failures: none

Beyond the brief:
- README (trivial): "A run counts as having built the stories when..." now ends the "Who builds first"
  paragraph; it belongs to the paragraph before it.
Notes: the new files are slow (R about 200 s with O, M about 140 s) and not in tests/durations.json;
nor are test_run_crash*.py (264 s together). Shard balance may need new durations.

## Retest (fix round 1)
Status: PASS
Suite: scripts/test.sh in 3 narrowed groups, 86 passed, 0 skipped, 0 failed (19 + 23 + 44). Last line
of each, the final run included: `== all checks passed`. Not rerun: test_run_concurrency*.py,
test_run_crash_more.py, test_delivery_tick*.py, or the full suite.

- 1, connection lost, database reachable: proven by R `test_a_lost_connection_while_ordering_still_...`
  (concurrency 1 and 2). It kills the real backend; the history is the reverse of id order, so the
  id-order assertion can fail.
- 1, database unreachable: proven by R `test_a_database_unreachable_while_ordering_...`: only the
  primary starts and publishes, exit 1, last line `status=failed stage=database`.
- 2, docstrings in run.py and test_run_concurrency.py: read, they match the code.
- 3, durations: five entries added, no other line changed.
- 4, `DEFAULT_SHARDS = 12`, README lines match: test_shards.py proves 12 is the smallest M with every
  shard at 240 s or less.
- The misplaced README sentence from the first round is fixed.

Tests added: none. Failures: none.
Notes: test_build_order_run.py is recorded at 234.5 s against the 240 s per-file limit, so the next
test added there probably means splitting it. CLAUDE.md rule 14 still says 9 (left for Peter).
