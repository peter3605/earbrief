# EAR-58 test report (after fix round 1)

Status: PASS
Suite: scripts/test.sh, 1691 passed, 0 skipped, 0 failed (27 deselected by the suite's own live-test config); Worker 15/15. Last line: `== all checks passed`

Fix round 1: `onboarding.complete` and `onboarding.prechecked` moved out of the routes. The routes now only call them. Every existing route-level test passes unchanged, so behaviour is unchanged.
- complete, failure branch (None): test_complete_with_no_result_keeps_the_text_with_no_rules_and_starts_the_listener (implementer)
- complete, success branch with a seed: test_complete_with_a_parsed_and_seeded_result_applies_it_for_that_listener_only (added: rules, arms, seeded profile, started, token opens the feed, primary untouched)
- complete, parsed with no seed (embed failed): test_complete_with_a_parse_but_no_seed_keeps_the_rules_unseeded (added)
- prechecked, waitlist-only and saved-topics branches: test_prechecked_never_holds_a_region_topic_from_the_waitlist (implementer; asserts both, region request excluded, saved region kept)

Done when:
- End-to-end flow (feed 200, started, in all_listeners, two listener_topics, rules and arms for that listener only): test_invite_to_feed_end_to_end
- Seed text: test_seed_text_* (4), test_the_model_sees_only_the_seed_text_and_the_opml_statements, test_opml_show_statements_..., and the probes test_real_catalog_seed_text_trims_the_typed_want_before_the_dont_want and test_with_an_opml_file_the_parse_prompt_is_exactly_the_seed_text
- Topics offered: test_onboarding_topics_leaves_out_..., test_beta_local_and_disabled_..., test_region_topics_..._never_prechecked, test_no_topic_re_renders_...
- Failures never block: test_a_failed_parse_..., test_a_failed_embed_..., test_no_model_configured_..., test_a_bad_opml_..., test_more_than_five_submits_...
- Redirects: test_redirects_between_onboarding_and_the_account, test_invite_to_feed_end_to_end
- Feed link: test_app_links_..., test_every_response_that_shows_a_token_is_no_store_..., test_a_later_visit_shows_no_url_... (old token works for feed_tokens.GRACE = 7 days, then 404), test_with_the_feed_off_..., probe test_the_copy_button_is_hidden_...
- Access EI-4: test_no_session_..., test_sign_in_off_..., test_a_second_user_never_..., test_no_route_takes_a_listener_...; probes test_a_forged_session_cookie_..., test_unset_salt_or_base_url_..., test_the_primary_listeners_rows_are_unchanged_...
- Escaping: test_typed_text_and_opml_titles_come_back_escaped; probe test_catalog_text_and_a_posted_key_with_markup_are_escaped
- Layout and .table-wrap: tests/test_web_layout.py test_page_structure (three pages added; tabindex, role and aria-label on every wrap)
- Migration 0025 with rows: test_migration_0025_upgrades_and_downgrades_over_existing_rows
- render-pages: I ran it; it wrote onboarding_topics.html, onboarding_about.html and onboarding_subscribe.html
- README: Onboarding note and test command present
- scripts/test.sh: `== all checks passed`

Tests added:
- tests/test_onboarding_probes.py, 10 tests: a forged cookie gives 404; an unset salt or base URL gives 404, not 500; markup in catalog text and posted keys is escaped; the real-catalog trim order; the exact parse prompt with OPML; resubmitting step 2 changes nothing; the copy button is hidden without JS; the primary listener's rows stay byte-identical; complete's success branch with a seed and with no seed

Failures: none

Beyond the brief:
- Low: the existing "OPML title escaped" assertion cannot fail, because no onboarding page renders OPML titles.
- Low: concurrent double submits of step 2 (already carried to EAR-59 in the brief's Changes).
Notes: a full run takes about 15 minutes.
