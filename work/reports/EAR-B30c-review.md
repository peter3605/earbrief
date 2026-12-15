# EAR-B30c review report

Verdict: PASS
Summary: A three-way branch in `_player.html` now prints "Backed by N independent sources" (N >= 2),
"Backed by 1 source" (1) and no `<p>` at all for 0, which matches the clarified spec "Web" bullet and
the iOS `sourcesLine` in "B30b: iOS" word for word. Nothing else in the block changed. The change is
small and right, and a parametrized test pins all three cases.

Findings:
- [Note] tests/test_why.py:519-525: changed assertion, not narrowed. The old check was
  `"Backed by " in page and " independent source" in page`, which accepted any count, 0 included.
  The new one takes each chapter's real count from `segment_why` and requires the exact spec line,
  ending in `<`, plus `n >= 1`. That is stricter.
- [Note] tests/test_why_probes.py:116: changed assertion, not narrowed. It is still an exact match
  ending in `<`, and only the wording moved to the spec, as the brief says. The other assertions
  (letter source and URL absent, primary page 404) are untouched. With the source lines above,
  `their_why.independent_sources == 1` makes this a real check of the 1 case on the guest page.
- [Note] tests/test_why.py:487-510: the new test's `UPDATE candidate_outcomes` has no WHERE. It runs
  inside the rolled-back `conn` fixture, and `page.count(...) == 2` shows the update reaches both
  chapters, so the 0 case is not passing vacuously. The tester also confirmed that the old template
  fails the 1 and 0 cases.
- [Note] src/earbrief/web/templates/_player.html:37-41: `independent_sources` is a non-optional `int`
  (why.py:54, default 0), so the branches cover every value. Autoescape is still on, there is no
  `|safe`, no script, and the classes are unchanged.
- [Note] README.md:958: the edited line runs past the paragraph's wrap width. This is cosmetic, and
  the conventions do not cover it.
- [Note] `/account` is not tested directly for the new wording. It renders the same `_player.html`
  include, and the existing test that the block appears on `/account` still passes.

Invariants checked: EI-4 holds. There is no change to routes, queries or `feedback_guard`, so the
404 tests for a wrong token, a missing token and another listener's episode run unchanged, and the
guest page still hides the other listener's newsletter. EI-5 and EI-8 are untouched: no new data is
read and nothing is logged. EI-1, EI-2, EI-3, EI-9, EI-10 and EI-11 are not touched: there are no
scoring, provider, migration or setting changes.
For the orchestrator: none. The orchestrator's edits to `docs/specs/segment-why.md` and
`work/PLAN.md` are files it owns and are consistent with the brief.
