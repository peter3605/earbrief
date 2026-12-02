# EAR-48 test report

Status: PASS
Suite: scripts/test.sh, 1321 passed, 0 skipped (27 deselected), 0 failed; Worker tests 15 passed. Final line: "== all checks passed"

Scope: the 2026-12-02 "Changes" (second run, restored from stash a46e4df). I diffed docs/source-terms.md and tests/test_source_terms.py against the stash. The doc changes are exactly the four listed items. No new candidates and no new quotes, so no quote needed re-checking. All nine quotes were checked verbatim in rounds 1-3. No WebFetch this round.

Done when:
- Header, a row per source, Method: test_one_row_per_source_in_file_order, test_header_states_date_disclaimer_and_uses, test_method_section_lists_fetched_and_failed_pages
- Allowed values, quotes under 15 words, every `replace` names a replacement: test_values_quotes_and_replacements, test_replace_rows_name_an_outlet_not_already_allowlisted, test_replace_candidates_avoid_rejected_feeds
- Quotes from fetched pages: unchanged since rounds 1-3, where all 9 were spot-checked verbatim (diff confirms no quote changed)
- scripts/test.sh passes: run twice to completion, both "== all checks passed"
- Change 1 (aggregators dropped, ESPN NBA "no candidate yet", NY Post NBA remark kept): test_no_aggregator_hosts_in_the_file, test_no_candidate_yet_is_exact_and_only_for_espn_nba, test_no_candidate_yet_rows_name_no_host_after_it (added), test_no_new_candidates_since_review (added)
- Change 2 (header lines): test_header_says_candidates_are_never_aggregators
- Change 3 (Method: "nine quotes ... word for word", Cloudflare moved, no "fix round", five attempts in Method and both NPR rows): test_method_matches_the_rows (added). Nothing tested these before.
- Change 4 (tests and docstring): present. The "no candidate yet" alternative is checked in test_replace_rows_name_an_outlet_not_already_allowlisted. test_values_quotes_and_replacements still accepts any non-empty "Replace with:" text, so the exactness is proven by the tests above, not by that one.

Tests added:
- tests/test_source_terms.py: test_method_matches_the_rows; test_no_candidate_yet_rows_name_no_host_after_it (the startswith skip can't hide a candidate host placed after "no candidate yet."); test_no_new_candidates_since_review (candidate hosts are a subset of the 11 in the reviewed table, minus the four dropped)

Failures: none

Beyond the brief: none
Notes: Each full run takes about 8-9 minutes. The machine's build-slot guard delayed two pytest calls, which ran unchanged once a slot came free. Run 1 (1318 passed) predates my three tests; run 2 (1321) includes them.
