# EAR-B43 test report

Status: PASS
Suite: scripts/test.sh in four narrowed runs, 463 passed, 0 skipped, 0 failed; each ended `== all checks passed`
(home + claims + sample 95; layout + layout probes + public site 97; web + legal + shards + shards script 170;
waitlist + waitlist probes + sections + story sections + their probes 101). Full suite not run (CLAUDE.md rule 14).
This replaces the earlier FAILs: round 1 found the bugs below; the round 2 retest ran before the fixes were finished.
Changes (fix round 1):
1. Non-finite numbers: MET. test_a_number_that_is_not_finite_never_breaks_the_page, all four cases, unchanged.
2. Title null or not text: MET. The file counts as unreadable: test_a_title_that_is_not_text_makes_the_sample_unreadable and my page-level test_a_title_that_is_not_text_is_never_printed (3 cases each).
3. Tall window: MET. Measured in headless Chrome at 1280x3000 and 375x5000 (and 1280x800, 375x700), light and dark, sign-in on and off: 0px between closing block and footer, same background, footer ends the page, no sideways scroll. The rule is on `.page--home` only. The suite's test for it matches CSS text; the layout itself is proven by this run.
4. Outlets claim: MET. The test asserts the email source is the only one with no URL, that a newsletter-only story is not another listener's candidate, and that a forwarded message is stored as the primary's. Page wording unchanged.
Done when (tests re-run now; browser items marked * were driven in round 1 and not repeated):
- Five blocks, wording, one h1, no style: test_the_five_blocks_stand_in_order_with_their_wording
- Six rows, order, labels, lengths, height classes, total: test_the_shipped_sample_draws_six_rows_in_playing_order, test_a_row_is_1_3px_a_second_in_5_second_steps_and_never_under_44px
- One audio, preload none, no-script markup: test_without_script_the_native_player_shows_and_nothing_else_offers_to_play; script behaviour: Chrome*, as the script test only matches strings
- Sign-in on/off: test_the_inline_home_form_posts_to_the_waitlist_like_its_own_page, test_the_closing_link_leads_to_the_form_and_both_go_with_sign_in_off
- No database, no outside request, 40 KB, contrast: test_public_pages_read_no_database_and_hold_no_secret, test_the_page_budget_for_speed_and_accessibility, test_contrast_pairs_meet_wcag, the dark ring test
- Claims: test_public_site_claims.py test_premise_*. The rating premise checks call order and ranking (learning is in test_profile.py, not run here); the wish premise starts at an already parsed rule
- No sections, unknown section, no sample, placeholder, bad field: the tests of those names, plus Changes 1 and 2
- OG image: its test passes; picture looked at in round 1
- 375 scroll: measured now. 44px: Chrome*. Reduced motion: the global rule. Focus ring: I read the CSS only; the implementer reports driving it in light
- Narrowed suite: passes, as above
Tests added: none this round. Earlier rounds, all in tests/test_home_page.py: non-finite numbers, titles that are not
text, dark ring and text contrast
Failures, beyond the brief, notes: none
## Round 3 (after fix round 2)
Status: PASS
Suite: scripts/test.sh on test_home_page, test_public_site_claims, test_public_site: 106 passed, 0 skipped, 0 failed; last line `== all checks passed`. Other files not rerun this round.
1. Rating claim: MET. test_premise_a_rating_changes_the_next_episode calls the real `run.profile_update_best_effort` and expects updates for listeners [1, 2]; without the call the list is empty, so it fails (read from the code; I did not mutate run.py). `src/earbrief/run.py` hash equals HEAD's.
2. Audio error: MET, driven in headless Chrome by me. Download cut mid-play, real error 2 after about 30 retries: all six rows "false", native controls back. Chrome pauses itself then, so the old script passes this too: the reviewer's case did not reproduce. With a simulated error that leaves `paused` false, the old script keeps row 2 marked and the new one clears it. The suite's test matches script text only.
3. Photographs: MET. All four looked at: second row heard, 1280 and 375 wide, light and dark (yellow ring in dark).
Tests added: none. Failures: none.
Beyond the brief: minor. While Chrome retries a cut download (over 20 s here) the row stays marked and the button says "Pause", though nothing is heard.
