# EAR-61b test report

Status: PASS
Suite: scripts/test.sh (full, no arguments, exit 0), 2042 passed, 0 skipped, 0 failed (27 deselected by the suite's own markers); email Worker 15 passed. Last line: `== all checks passed`

## Round 3 (after fix round 2)

Done when:
- `/` news-story check plus drop: proven by test_each_page_scopes_its_checking_claim_to_news_stories[/] and premise test_premise_script_drops_a_segment_that_fails_grounding.
- Traffic and weather written by code from NWS/DC: proven by test_how_it_works_describes_the_local_segment_as_written_by_code and test_premise_local_py_makes_no_model_call_and_fetches_the_named_urls.
- NWS/DC in the stage and `<desc>`: proven by test_how_it_works_names_the_live_data_fetches_beside_the_feeds.
- Script stage true on every path: met. The round-2 finding is fixed. The stage says "a fixed opening of its own when the open fails that check, and a fixed opening and sign-off when the line-up changes and the model cannot reword them". I read script.py to check each path:
  - compose always calls `_checked_open`, and so does the judge rewrite.
  - `FALLBACK_SIGNOFF` airs only from `_reframe`'s fallback: a spent budget, a provider error or an unusable reply.
  - Retry, backfill, reframe and judge rewrite all go back through `_ground`.
  Tests: test_the_script_stage_names_a_writing_model_and_checking_code, ..._when_the_budget_skips_the_reframe, ..._when_only_the_open_fails_its_check, and the new ..._when_a_later_open_fails_its_check.
- Banned words; no claim that the open, sign-off or local segment is checked: proven by test_no_page_overclaims_the_script.
- Existing tests unchanged: yes (the diff to tests/ only adds).
- scripts/test.sh passes: yes, full run bplfs100x, last line `== all checks passed`.

Tests added:
- tests/test_public_site_claims.py: test_the_script_stage_is_true_of_the_sign_off_when_a_later_open_fails_its_check, run for [reframe, judge rewrite]. Its premise covers two paths: a usable reframe whose open hands off to a dropped section, and a kept judge rewrite whose open fails its check. On both, code airs the template open and the model's sign-off ("Until tomorrow.", not FALLBACK_SIGNOFF). The test then asserts that the stage ties the fixed sign-off only to the case where the model cannot reword the open and sign-off.

Failures: none.

Beyond the brief (both low, carried from round 2):
- The check reads one item's headline, summary and names, so "gathered from that story's sources" is plural where the code reads one item. It does not overstate how strict the check is.
- "A story that fails is dropped": a rewrite that fails keeps the version that already passed. "Never voiced unchecked" covers this.

Notes: EI-5 is untouched (template text only). The full suite takes more than 600 s on this machine. The full run took 23 minutes of pytest.
