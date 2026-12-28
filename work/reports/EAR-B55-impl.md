# EAR-B55 implementation report

Status: DONE
Summary: Topic changes after sign-up are recorded in `topic_changes` and nudge the profile vector and the exploration arms from the next episode, using catalog vectors in `topic_vectors`. Listeners with no changes, and the primary, take today's path.

Files changed:
- migrations/versions/0034_topic_changes.py (new): `topic_changes`, `topic_vectors`
- src/earbrief/topic_mix.py (new): record, ensure_vectors, the nudge, arm demotion
- src/earbrief/onboarding.py, account.py (changed): save_topics locks and records; deletion covers topic_changes
- src/earbrief/worker/pipeline.py, script.py (changed): vectors before the script; adjusted vector and arms (`script()` gains `embed_model`)
- web/app.py, account_mix.html, onboarding_topics.html, README.md (changed): wording and "Topic changes"
- tests/test_topic_mix.py (new); conftest.py, durations.json, test_account_pages.py, test_account_deletion.py, test_topics.py (changed)

Done when (tests in tests/test_topic_mix.py unless named):
- Frozen stories, also at 60+ ratings: test_frozen_stories_gain_an_added_topic_and_lose_a_removed_one, test_frozen_stories_at_sixty_ratings_where_the_seed_is_gone
- Web and API end to end: test_topics_saved_on_the_web_shape_the_next_episode, test_topics_saved_through_the_api_shape_the_next_episode
- No change / differs from sign-up / reordered / primary: test_without_a_change_picks_order_and_scores_are_equal, test_the_primary_listener_is_left_out
- Nothing learned is written: test_a_change_and_an_episode_write_nothing_the_listener_taught
- Off/on, flip, not offered, two saves: the four tests of those names, plus test_sign_up_saves_record_nothing
- One embedding call, usage, no room: test_ten_saves_cost_one_call_and_others_reuse_it, test_the_pipeline_makes_the_vectors_and_counts_them, test_no_call_without_room_or_budget
- Failures and no private text in logs (EI-8): test_a_failure_means_the_old_mix_and_a_retry_next_run (6 cases)
- Arms: test_a_removed_topics_arm_is_sampled_as_everything_else, test_the_script_explores_with_the_demoted_arms
- Isolation, deletion: test_another_listeners_changes_never_affect_this_mix, tests/test_account_deletion.py
- Migration up/down: test_migration_0034_down_and_up_over_listeners_and_topics
- README updated; narrowed suite passes. tests/test_shards.py passes with the new duration.

Tests: scripts/test.sh in batches of at most 3 files, 1223 passed, 0 skipped, 0 failed (27 deselected). Last line: `== all checks passed`. The full suite was left to CI (CLAUDE.md rule 14).
Migrations: 0034: two additive tables; downgrade drops both, tested
Paid calls: none
Tests whose expected result changed: test_account_pages.py: new saved message. test_account_deletion.py: completeness set includes topic_changes. test_topics.py migration 0021: no result changed, but its setup now downgrades 0034 first (new FKs on topics) and re-upgrades it. conftest.py truncates topic_vectors.
Deviations from the brief:
- demote() clamps the ratings part of a swapped arm at zero, so alpha and beta never fall below the new prior.
- The "words typed at sign-up" check also strips our own header lines from the setup text, not only the topic lines.
Note: with box rates (LLM 100c/M, TTS 1.5c/k) the script+TTS reserve leaves room for the embedding. With the code defaults (200, 3.0) it does not fit the 33c cap, so no vectors are made there (spec followed as written).
Docs: nothing found now wrong in docs/ (your-mix.md and decision 0010 already point to topic changes).
Questions for the orchestrator: none

## Fix round 1
Status: DONE
- Undoing a flip lost the older change (both tester failures): `topic_changes` has `prev_changed_at` and `prev_rated_at_change` with the both-or-neither CHECK (migration 0034 edited in place); `topic_mix.record` fills them on a flip and restores them on an undo. Added test_undoing_a_flip_restores_the_older_change; the tester's two tests pass unchanged.
- README: decision file name fixed (`0035-topic-changes-count.md`); one line on undo.
- tests/durations.json: test_topic_mix.py re-measured, 49.5 s.
Tests: scripts/test.sh in three-file batches (topic_mix with account_deletion and topics, FRESH_DB=1; shards, your_mix, account_pages; onboarding, API onboarding, API) and test_topic_mix.py alone: 133 + 141 + 178 passed, 41 passed alone, 0 failed. Last line: `== all checks passed`. Other neighbours from round 0 were not rerun (only `record`, the migration, README and durations changed); the full suite is left to CI.
Migrations: 0034 edited; down and up tested
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none
Questions for the orchestrator: none

## Fix round 2
Status: DONE
- Blocker, a save waited for the script: `onboarding.lock_listener` now uses `FOR NO KEY UPDATE`, and its docstring says why. New test_a_save_does_not_wait_for_a_script_being_written failed with `FOR UPDATE` (`LockNotAvailable`) and passes now; the two-saves test and the onboarding tests pass unchanged.
- Docstrings in `worker/pipeline.py` and `topics.py`: the catalog reaches ranking only through topic changes.
- Sign-up step 1: the sentence replaces "You can change this any time." under the heading; the yellow panel has its old words. Asserted in tests/test_onboarding_probes.py.
- The review's two notes needed no action; its "For the orchestrator" items are left to you.
Tests: scripts/test.sh in three-file batches (topic_mix, onboarding_probes, onboarding; topics, account_deletion, account_pages; api_onboarding, api_listener, shards): 115 + 160 + 104 passed, 0 skipped, 0 failed. Last line of each: `== all checks passed`. Full suite left to CI.
Migrations: none this round
Paid calls: none
Tests whose expected result changed: none (test_onboarding_probes.py only gained assertions)
Deviations from the brief: none
Questions for the orchestrator: none
Note: docs/screens/EAR-B55/onboarding_topics-*.png were taken before the sentence moved; I did not retake them.
