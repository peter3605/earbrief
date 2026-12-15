# EAR-B29b test report

Status: PASS
Suite: scripts/test.sh --shard N/8, N = 1..8, 2413 passed, 0 skipped, 0 failed (27 deselected in 7/8, the suite's own markers)
Each shard ran in its own foreground call. Last line of every one, 1/8 to 8/8: `== all checks passed`
(1/8 59 passed 9m48s; 2/8 27, 6m58s; 3/8 31, 5m18s; 4/8 225, 5m05s; 5/8 622, 4m26s; 6/8 661, 5m22s; 7/8 356, 5m55s; 8/8 432, 8m16s)
Also `scripts/test.sh tests/test_metrics.py`: 48 passed, `== all checks passed`.

Done when:
- App complete/skip move rated_to_date and seed_weight on their occurred_at day; a thumb on the same segment counts once; start/stop count nothing: proven by test_app_completes_and_skips_move_the_seed_on_their_day_and_a_thumb_counts_once (impl), plus tester tests test_a_thumbed_segment_counts_once_on_its_thumbs_day_not_its_events, test_many_app_events_on_one_segment_are_one_signal_on_the_latest_events_day, test_an_event_counts_on_the_utc_date_of_its_occurred_at
- Guest thumbs and guest events do not move the primary curve (EI-4): proven by test_a_guests_thumbs_and_events_do_not_move_the_primary_seed (impl; guest thumb on a guest episode, guest event on a primary segment; would read 5 under the old unfiltered query) and test_a_guests_events_on_their_own_episode_do_not_move_the_primary_seed (tester)
- Existing seed-curve tests pass with assertions unchanged: proven by test_the_seed_fades_with_every_story_thumb_given_by_each_day and test_the_crossover_is_the_first_day_the_learned_share_leads; `git diff HEAD tests/test_metrics.py` shows only additions plus the impl's two formatting-only reflows, no assertion edited. Old query had no rating filter but the column is CHECK (rating IN (-1, 1)), so `g.rating IN (1, -1)` changes nothing (EI-11)
- Caption and aria-label wording checked by a page test: proven by test_metrics_renders_an_empty_history (impl, loose substrings) and test_the_seed_chart_caption_and_label_name_signals_and_the_fade (tester: exact "It fades out over 60 signals.", full aria-label, no leftover "thumbs given"/"over 60 thumbs", scoped to the crossover section)
- Narrowed run ends `== all checks passed`: superseded by the brief's Changes (8-way full run above), all green

Tests added:
- tests/test_metrics.py: thumb and event on different days count once on the thumb's day; repeated complete/skip/complete on one segment is one signal on the latest event's day; UTC date of occurred_at across a New York evening; events on an open segment count nothing; a guest's events on the guest's own episode leave the primary curve alone; exact caption and aria-label wording

Failures: none

Beyond the brief: a segment's signal moves to the day of its latest app event, so re-listening shifts an earlier count forward on the chart (today's total is unchanged). Consistent with the spec ("counted per UTC date of `at`") and with "a re-rated segment counts from its latest rating"; low, noted only.
Notes: shard 1/8 is a single file and took 9m48s, 12 s under the 10-minute cap; it is the one most likely to time out under load (EAR-69b). No code outside tests/ changed by the tester.
