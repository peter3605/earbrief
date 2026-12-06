# EAR-B29 test report

Status: PASS
Suite: scripts/test.sh (narrowed: test_signals, test_profile, test_bandit, test_follow_up, test_metrics, test_rank, test_listen_events), 211 passed, 0 skipped, 0 failed. Last line: `== all checks passed`

Done when:
- Signals: proven by test_signals.py: test_a_thumb_beats_a_complete_and_a_skip_on_the_same_segment, test_the_latest_complete_or_skip_wins, test_start_and_stop_alone_give_nothing, test_non_story_chapters_and_segmentless_events_are_ignored, test_another_listeners_events_and_thumbs_are_never_used, test_the_cutoff_filters_events_by_received_at_and_thumbs_by_updated_at (event occurred before the cutoff but was received after it, so it is excluded)
- Profile: proven by test_a_completed_or_skipped_segment_acts_as_a_thumb (embedding, learned vector and topic weight equal the thumb run, both signs), test_thumbs_and_events_mix_in_one_update, from_app in both, test_the_seed_fade_counts_app_signals
- Bandit: proven by test_exploration_rewards_come_from_completes_and_skips, test_a_thumbs_down_beats_a_completion_in_the_arm, test_a_normal_slot_segment_changes_no_arm
- follow_up: proven by the five new tests in test_follow_up.py (completed, thumbed down then completed, skipped, replay cutoff before received_at via load_candidates and load_stories, a guest's completion on the guest's own episode)
- /admin/metrics: proven by test_app_listening_rates_by_position_across_listeners_with_the_latest_event_winning, test_the_app_listening_section_renders_behind_the_admin_token, test_app_listening_is_404_without_the_token, test_the_app_listening_empty_state_is_one_sentence, plus my render test below
- EI-11: `git diff HEAD -- tests/` has no removed or changed lines, only additions. The existing profile, bandit, follow-up and metrics tests pass. test_another_listeners_events_change_nothing_for_the_first compares the update result, embeddings, topic weights and arms with and without a guest's events
- One shared definition: `profile._RATINGS`, `rated_segments` (and so the seed fade), `arm_counts` (through `ratings()`) and `script._CANDIDATE_COLUMNS` all prepend `signals.SIGNALS_CTE`. No copied SQL; the old `segment_ratings` read in follow_up is gone. Pinned by my test_every_reader_uses_the_one_signals_definition
- EI-8: test_the_update_log_line_counts_app_signals_and_no_event_contents. The only new log text is a count
- README updated: profile update, follow_up_bonus and the metrics section (checked in the diff)
- Narrowed run: passed, last line above

Tests added:
- tests/test_signals.py: every reader starts from SIGNALS_CTE, and no raw `segment_ratings` or `app_listen_events` read appears in profile/script/bandit/rank; a guest's event on the primary's segment reaches neither listener (EI-4); a cutoff equal to received_at excludes the event; the latest verdict goes by occurred_at, not upload order, under a replay cutoff
- tests/test_follow_up.py: a guest's completion on the primary's own segment gives no bonus (EI-4); a parent that was only started (start or stop) gives none; across airings, the latest signal by time decides, thumb against event (3 cases)
- tests/test_metrics.py: the rendered rows and the total row show the right counts and rates (100%, 50%, 25%); events on a non-story (open) chapter are not counted

Failures: none (my first draft of the non-story metrics test reused an episode date the fixture already had; I fixed it in the test)

Beyond the brief:
- Nit: the module docstring in src/earbrief/profile.py (lines 18-21) still says the nightly update learns "from the thumbs ... not from completes and skips", which is now false for app listeners. Doc only.
- Low: the "seed versus learned" chart in /admin/metrics still counts thumbs only, while the seed now fades on all signals. The implementer flagged this and the spec does not cover it.
Notes: 2 pytest warnings are dependency deprecation notices, not skips. I ran ruff format on the three test files I touched; it changed no existing lines.
