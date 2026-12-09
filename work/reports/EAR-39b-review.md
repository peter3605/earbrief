# EAR-39b review report

Verdict: PASS
Summary: Removes the one weak test from `tests/test_candidates.py`, which Peter approved on
2026-12-01. The diff is a single hunk (@@ -230,17 +230,6) that deletes only that function and the
extra blank line, so two blank lines still separate the remaining tests. Nothing in `src/` or any
other test changes. A grep outside `work/` and `.git/` finds no remaining reference to the name.

Findings:
- [Note] tests/test_candidates.py:671: the replacement test still covers the case properly. It first
  shows the cap is really reached (`plain` has 3 Formula 1 picks). It then asserts that the displaced
  Formula 1 pick is `LeftOut(NOT_SELECTED)` and that the later story 30 is `NOT_SELECTED`. If
  exploration displacement wrongly caused a SOURCE_CAP, this test would fail. The deleted test
  could not fail, because only two Formula 1 stories were picked against a cap of three.
- [Note] The uncommitted edits to work/PLAN.md and work/STATE.md belong to the orchestrator and
  are not part of this review.

Invariants checked: EI-1, EI-2 (no rule or threshold changes; src/ untouched), EI-3, EI-9 (no
provider path), all hold. No other invariant is touched.
For the orchestrator: none
