# EAR-48 review report

Verdict: PASS
Summary: Third round. docs/source-terms.md and tests/test_source_terms.py match the stash
(a46e4df) plus the brief's four 2026-12-02 changes. Nothing else changed: no new research, no new
candidates, and no quote changed. The table is honest about what was read and what was not.

## Round 3

Earlier findings, all fixed:
- [Blocker, round 2] ESPN NBA aggregator candidates: Hoops Rumors and HoopsHype are gone. The row
  reads `Replace with: no candidate yet.` and keeps the NY Post NBA remark (source-terms.md:30),
  as Peter's answer allows.
- [Should fix] MLB Trade Rumors (:31) and Science Daily (:26) are dropped. The header line
  (:14-15) says candidates are publishers' own feeds, never aggregators or press-release re-runs.
- [Should fix] Method (:59-74) now says the nine quotes were checked word for word. Cloudflare
  is under "no usable feed terms". The "fix round" line is folded into the NPR item, and both NPR
  rows and Method say "five attempts".
- [Note] The replace/ask-permission rule is in the header (:17-18).
- [Note] The test module docstring now lists every check.

Findings:
- [Note] tests/test_source_terms.py:40-58: change 4 asked `test_values_quotes_and_replacements`
  to accept only `Replace with: no candidate yet.` as the alternative. That test still accepts
  any non-empty text. The other tests close the gap: a replace row with no host fails
  test_replace_rows_name_an_outlet_not_already_allowlisted (:118), and a host placed after
  "no candidate yet." fails test_no_candidate_yet_rows_name_no_host_after_it (:263). The tester
  reported this too. No action needed.
- [Note] tests/test_source_terms.py:215: `test_no_candidate_yet_is_exact_and_only_for_espn_nba`
  checks only "only ESPN NBA", not "exact". The name says more than the test checks.
- [Note] tests/test_source_terms.py:224-236, :215: `_KNOWN_CANDIDATES` and the ESPN NBA check
  freeze today's table on purpose. EAR-49 or EAR-51 must update these tests when they edit the
  table, and the new briefs should say so.

Suite: I did not rerun it. The tester ran `scripts/test.sh` to completion twice on this tree:
"1321 passed", final line "== all checks passed".

Invariants checked: EI-1 and EI-2 hold: no code, config, threshold or trust score changed.
EI-3 and EI-9 hold: no provider calls, and the tests read only checked-in files. EI-8 holds: no
secrets in the doc, tests or reports. EI-4, EI-5, EI-10 and EI-11 are not touched (no routes,
queries, migrations or settings).
For the orchestrator: as in round 2, about a third of the terms pages could not be read here. NPR
(the key `replace` case), BBC, Guardian, NY Post, WAMU, MLB, Condé Nast, Vox and Dow Jones went
unread, so Peter should read them by hand before EAR-49. Nothing is needed after merge.
