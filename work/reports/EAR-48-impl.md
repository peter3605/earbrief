# EAR-48 implementation report

Status: DONE
Summary: Applied the 2026-12-02 "Changes" list. Aggregator candidates dropped, header and Method
corrected, tests extended. No new research, no fetches, no new candidates.

Files changed:
- docs/source-terms.md (changed): dropped Hoops Rumors, HoopsHype (ESPN NBA now "Replace with: no
  candidate yet."; NY Post NBA remark kept), MLB Trade Rumors (ESPN MLB), Science Daily (NPR
  Science); header gains the "never aggregators" line and the replace/ask-permission line; Method
  says the nine quotes were checked word for word, Cloudflare moved to "Fetched, no usable feed
  terms", "fix round" line folded into the NPR item; both NPR rows say "timed out on five attempts".
- tests/test_source_terms.py (changed): docstring lists all checks; the replace-candidate test
  accepts exactly `Replace with: no candidate yet.` as the one alternative (other replace rows still
  need a non-allowlisted host); new tests: no aggregator host in the file, header has the "never
  aggregators" line, "no candidate yet" appears only on ESPN NBA.

Done when:
- Changes 1-4: met by tests/test_source_terms.py (test_no_aggregator_hosts_in_the_file,
  test_header_says_candidates_are_never_aggregators, test_no_candidate_yet_is_exact_and_only_for_espn_nba,
  test_replace_rows_name_an_outlet_not_already_allowlisted, test_values_quotes_and_replacements).

Tests: scripts/test.sh, final line: "== all checks passed" (run to completion)
Migrations: none
Paid calls: none
Tests whose expected result changed: test_replace_rows_name_an_outlet_not_already_allowlisted now
skips the "no candidate yet." row (the brief's change 4).
Deviations from the brief: none
Questions for the orchestrator: none
