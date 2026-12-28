# EAR-B40 test report

Status: PASS
Suite: scripts/test.sh, narrowed (rule 14; no full run), 374 passed, 0 skipped, 0 failed over 13
files: voice_cache, audio_cleanup, account_deletion(+probes), tts, legal_pages, public_site(+claims),
jobs(+more), fallback, guards, shards, run. Last line of the final run: `== all checks passed`

Done when (in tests/test_voice_cache.py unless named; [T] = added by the tester):
- Unused > 7 days goes, a hit stays, through the TTS stage: proven by test_a_clip_the_tts_stage_used_stays_and_an_unused_one_goes, test_the_morning_run_prunes_by_the_clock_... [T]
- Unfinished episodes' files kept, dated `local` too: proven by test_an_unfinished_episodes_clips_are_kept_at_any_age, test_a_resume_after_a_cleanup_makes_no_new_tts_call [T]
- Second cleanup, odd names, symlinks, `.partial`: proven by test_only_old_keys_and_partials_go_and_a_second_run_removes_nothing
- Deletion and one drain, shared key, second drain, stuck file: proven by test_deleting_an_account_removes_its_clips_but_not_a_shared_one, test_a_clip_that_cannot_be_removed_stays_queued, test_a_committed_deletion_then_one_tick_removes_the_clips [T]
- Bad voice settings in web: proven by test_bad_voice_settings_still_delete_the_account_..., test_the_web_form_deletes_the_account_with_a_bad_bitrate [T]
- A cache failure leaves the older part working: proven by test_unreadable_voice_settings_remove_no_clip_..., test_neither_half_of_the_drain_stops_the_other (and the reverse, test_a_failing_older_cleanup_...)
- Migration 0033 with rows, completeness: proven by test_migration_0033_upgrades_and_downgrades_with_rows, tests/test_account_deletion.py
- Privacy sentences: proven by tests/test_legal_pages.py (both claims, the periods tied to CACHE_KEEP_DAYS)
- Narrowed suite: passes, as above

Tests added or changed:
- tests/test_voice_cache.py: five tests: the four marked [T], and the drain unlinking a symlinked clip without following it
- tests/test_audio_cleanup.py: test_a_cleanup_that_raises_... sets AUDIO_DIR to its tmp_path; no assertion changed
- tests/durations.json: test_voice_cache.py 3.5 to 4.8

Extra item, pruning outside a temporary directory: none left. By search, only test_audio_cleanup.py and
test_voice_cache.py turn AUDIO_CLEANUP on, and each such test that prunes now uses a temporary directory.
Other tests that call `_main` without AUDIO_DIR reach only the drain, which removes nothing with an
empty queue. `var/audio` does not exist in this worktree.

Failures: none

Beyond the brief:
- Low: scripts/test.sh does not unset AUDIO_CLEANUP. Exported in the caller's shell, it would let those `_main` tests prune the default var/audio. It is unset here.
- Low: the `queue` fixture in test_account_deletion.py does not truncate cache_deletions. No test there leaves rows today; the new committed test clears its own.
Notes: whether each test could fail was judged by reading, not by breaking the code. test_jobs and
test_jobs_more together take 290 s.
