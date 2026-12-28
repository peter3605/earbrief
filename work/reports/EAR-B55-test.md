# EAR-B55 test report

Status: PASS (round 3, after fix round 2). Round 1 FAIL, round 2 PASS.

## Round 1 (condensed)
FAIL, 2 failures: undoing a flip lost the older change. Fixed in fix round 1.

## Round 2 (condensed)
PASS: 598 passed, 0 skipped, 0 failed, in 6 narrowed batches. Every "Done when" item was matched to a test in
tests/test_topic_mix.py (migration, isolation, failures, EI-8 logs and arms included) or tests/test_account_deletion.py.

## Round 3
Suite: scripts/test.sh, narrowed (rule 14), 7 batches: 670 passed, 0 skipped, 0 failed. Last line of each: `== all checks passed`. The full suite was not run; CI stands in.
Files: topic_mix, account_deletion, account_deletion_probes (FRESH_DB=1); onboarding, onboarding_probes, api_onboarding_probes; topics, account_pages, jobs; api_listener, api_onboarding, shards; your_mix, multi_listener, run; script, worker, fallback; profile, bandit, run_concurrency.

Done when: the round 2 mapping stands; those tests passed again. What changed since:
- A save does not wait for a script: proven by test_a_save_does_not_wait_for_a_script_being_written. With the lock swapped for `FOR UPDATE` (test process only) it fails with LockNotAvailable.
- Two saves at once: proven by test_two_saves_at_once_*; it fails with no lock.
- Double sign-up: proven by the new lock test below. The older test_two_real_concurrent_submits_* still passes with no lock, so alone it does not prove the lock.
- Account deletion against a save: proven by the new test below, in both orders.
- Wording: proven by test_the_ready_time_line_follows_*, test_topics_are_saved_and_pre_checked_on_return (saved message). The Your mix line was checked by reading.

Tests added:
- tests/test_topic_mix.py: a save and an account deletion wait for each other, and no listener, topic or change row is left (2 cases). They also pass with no lock, because foreign keys and deletes block too: they prove the outcome, not the lock.
- tests/test_api_onboarding_probes.py: a second sign-up submit waits at the lock, then sees the listener started; fails with no lock.

Failures: none
Findings that do not meet the FAIL bar:
- Low: src/earbrief/onboarding.py:8 still says "The ranking does not read the table yet." The brief ("What to build") asks for this docstring to be updated, and no round changed it. It should point to topic_mix.py.
- Low: docs/screens/EAR-B55/onboarding_topics-*.png show the sentence in its old place (the implementer's note says so).
Beyond the brief: a save that waited behind an account deletion ends in a foreign-key IntegrityError at the service level, with nothing stored. Low; I did not test what the page shows.
Notes: no refusals; no paid calls. One pair of runs stopped on a quoting mistake of mine (no tests ran) and was repeated.
