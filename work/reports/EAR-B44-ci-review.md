# EAR-B44-ci review report

Verdict: PASS
Summary: The stylesheet is split as decision 0033 says, with the 32 KB limit unchanged and now held per file and per
page. The new tests catch a missing link, an unused link and an orphan sheet. I read the files and reports and did not
run the suite; the "looks the same" evidence is the implementer's and tester's Chrome comparisons.

Findings:
- [Note] tests/test_onboarding_probes.py:307 (the tester's low finding): no change required. It reads only earbrief.css,
  but the case it could miss is already covered: `test_a_section_is_neutral_unless_its_name_is_known`
  (tests/test_web_layout.py:581) collects every `.section--*` name from all stylesheets and requires exactly the known
  five. A `.section--politics` or `.section--local` rule in onboarding.css fails there. If a known section's rule left
  earbrief.css, line 307 itself would fail. So the suite is not weaker. Using `all_css()` from web_layout_support there
  would be tidier if the file is next edited.
- [Note] docs/conventions.md:13, the tester's other low finding, is already fixed in the tree.
- [Note] The order change is safe where I looked: `[hidden]` keeps `!important`, so the area files' `display` rules
  cannot show a hidden control, and the reduced-motion rules are `!important` too. `.scrub button` now beats
  `button[aria-pressed]`, but scrubber buttons are never pressed.

Sizes measured: earbrief 19,879; home 6,835; player 6,600; onboarding 5,172; metrics 2,514. The largest page (home) is
26,714 bytes, leaving about 6 KB under the limit. No area file has `:root`, `@import` or `url(`; the colour test reads
every sheet and excepts only the metrics tokens.

Invariants checked: EI-5 (static files, no listener data), EI-10 (no migration), EI-11 (feed and morning run untouched)
all hold
For the orchestrator: none
