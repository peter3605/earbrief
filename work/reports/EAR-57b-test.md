# EAR-57b test report

Status: PASS
Suite: scripts/test.sh with no arguments (second full run), 2048 passed, 0 skipped, 0 failed (27 deselected by the script); email Worker skipped 0; last line `== all checks passed`
Targeted: scripts/test.sh tests/test_web_layout.py, 38 passed, 0 skipped, 0 failed; last line `== all checks passed`

Done when:
- 3:1 for every data-mark token, light and dark, against --bg and --surface: proven by test_metrics_chart_marks_reach_3_to_1. It would fail on the old values: light #f47230 2.76, #0aac23 2.90, #f18a59 2.36, #c8c8c8 1.60, dark --none #4a4a4a 1.92. With the new values the lowest is 3.49 (light --none against --surface).
- "Fails if a data-mark token is added without a check": the implementer's test checks every light token except --grid. I added tests for the cases it misses: a token that is not 6-digit hex, a token set only in dark, and a mark rule that draws with a token outside the checked set.
- Every svg role="img" has a non-empty name and all ids are unique: proven by test_metrics_svgs_have_names_and_ids_are_unique, which needs at least 8 charts to render from the seeded page. It would fail without the aria-labels.
- No empty <th> on /admin, with a waitlist row: proven by test_admin_waitlist_table_has_no_empty_header. "Waiting list" is the table region's aria-label and only renders when there are entries, so the test proves a row exists. The header uses the existing .visually-hidden class.
- Existing layout and contrast tests unchanged: the diff adds tests and changes none of the old ones. They pass in the targeted run.
- scripts/test.sh passes: the full run with no arguments passed, with the tester's tests included.

Tests added:
- tests/test_web_layout.py: test_metrics_tokens_all_parse_and_dark_adds_none_unchecked, test_metrics_chart_mark_rules_use_checked_tokens (every fill and stroke in the svg.chart rules is a checked token, apart from grid, rule and muted), test_metrics_chart_names_are_unique_and_hold_no_data_numbers.

Failures: none in the targeted run.

Beyond the brief:
- Minor: light --serious (#d0642c, late) is now closer to --critical (#dc3c3d, missed) in the same publishing chart. The text legend and the table still tell them apart.
- Nit: the publishing chart's name says "last 30 days". This is the page's fixed window, not data, so my no-numbers test allows exactly "30 days".
- Nit: g.mark:hover .bar uses opacity .75, which drops the bar under 3:1 while hovered.
Notes: the first full run was stopped at a handback; the second run (22 min) is the one quoted above. EI-5: the admin 404 tests are unchanged.
