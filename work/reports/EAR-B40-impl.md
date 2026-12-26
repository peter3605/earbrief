# EAR-B40 implementation report

Status: DONE
Summary: The voice cache is pruned 7 days after last use (a hit refreshes the mtime), and account
deletion queues cache keys (migration 0033) that the drain removes unless another segment holds them.

Files changed:
- src/earbrief/tts.py (changed): touch on a hit, `CACHE_KEY`, `segment_cache_keys`
- src/earbrief/audio_cleanup.py (changed): `cleanup_cache`, `CACHE_KEEP_DAYS`, cache count
- src/earbrief/run.py (changed): cache step in its own transaction, `now=`, one summary line
- src/earbrief/account.py (changed): queue keys before the segments are deleted
- src/earbrief/audio_deletions.py (changed): second drain half, own transaction
- migrations/versions/0033_cache_deletions.py (new): the queue table
- src/earbrief/web/templates/privacy.html (changed): the two sentences
- README.md (changed): Cleanup, Account deletion, TTS cache bullet
- tests/test_voice_cache.py (new), tests/test_legal_pages.py, tests/durations.json (changed)

Done when (tests in tests/test_voice_cache.py):
- unused > 7 days goes, a hit stays: test_a_clip_the_tts_stage_used_stays_and_an_unused_one_goes
- unfinished episodes' keys, dated local: test_an_unfinished_episodes_clips_are_kept_at_any_age
- second run, odd names, symlinks, partial: test_only_old_keys_and_partials_go_and_a_second_run_removes_nothing
- deletion and drain: test_deleting_an_account_removes_its_clips_but_not_a_shared_one, test_a_clip_that_cannot_be_removed_stays_queued
- bad settings in web: test_bad_voice_settings_still_delete_the_account_and_log_one_line_without_text
- cache failure leaves the rest: test_unreadable_voice_settings_remove_no_clip_and_the_rest_still_runs, test_neither_half_of_the_drain_stops_the_other
- migration and completeness: test_migration_0033_upgrades_and_downgrades_with_rows, tests/test_account_deletion.py
- privacy: tests/test_legal_pages.py (two new claims, the periods)
- narrowed suite: voice_cache, legal_pages, audio_cleanup, account_deletion(+probes), tts, jobs, fallback, public_site, web_layout(+probes), guards, shards, run, db, entry_points; each run passed

Tests: scripts/test.sh, narrowed runs of the files above, 0 skipped, 0 failed; last line of the final run: `== all checks passed`
Migrations: 0033: adds `cache_deletions`; downgrade drops it (tested with a row)
Paid calls: none
Tests whose expected result changed: test_the_retention_section_states_only_the_confirmed_periods: the section now also states 8 days, as the brief adds that sentence
Deviations from the brief: none. Choice within the spec: a needed key's old `.partial` is kept too.
Questions for the orchestrator: none

## Fix round 1
- Review "should fix": the cache drain now streams the segments (`yield_per=1000`) and keeps only hashes that are queued (src/earbrief/audio_deletions.py). The loop only hashes rows, so nothing else uses the connection while the cursor is open, and it is exhausted before the DELETE, in the same transaction. Behaviour is unchanged; no test edited.
- `scripts/test.sh tests/test_voice_cache.py tests/test_account_deletion.py`: 47 passed; last line: `== all checks passed`
