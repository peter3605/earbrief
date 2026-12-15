# EAR-B35 test report

Status: PASS
Suite: scripts/test.sh tests/test_web_layout.py tests/test_metrics*.py tests/test_web*.py, 154 passed, 0 skipped, 0 failed. Last line: `== all checks passed`

Done when:
- `--serious` is #b06f00 and passes 3:1 on bg/surface, light and dark: proven by test_serious_is_amber_and_passes_3_to_1 (also by the existing test_metrics_chart_marks_reach_3_to_1). Measured about 4.1:1 against both bg and surface in both modes.
- OKLab distance >= 0.12 and hue gap >= 30 deg vs `--critical`: proven by test_serious_is_clearly_apart_from_critical. The helper gives 0.080/20.0 deg for old #d0642c and 0.138/44.4 deg for #b06f00, which matches the brief.
- Hover changes no opacity and draws an outline that passes 3:1: proven by test_chart_hover_draws_an_outline_and_changes_no_opacity, and by the tester-added test_chart_hover_outline_covers_every_mark_shape and test_chart_hover_keeps_the_fill.
- Existing layout and contrast tests pass unchanged: proven. `git diff` on tests/ only adds lines.
- Narrowed run passes: proven, see Suite.

Mutation checks (run from a scratch script that points CSS_PATH at a copy; no repo code changed):
- Old stylesheet from HEAD (`--serious: #d0642c`, `g.mark:hover .bar { opacity: .75; }`): all five EAR-B35 tests fail.
- Hover rule narrowed to `.bar` only: the implementer's tests still pass. Only test_chart_hover_outline_covers_every_mark_shape fails. This is why I added it.
- Hover rule that also sets `fill`: only test_chart_hover_keeps_the_fill fails.

Hover coverage: the rule is `svg.chart g.mark:hover :is(.bar, .on-time, .late, .missed, .not-yet) { stroke: var(--muted); stroke-width: 1.5px; }`. It covers the bar paths and all four publishing cell classes. These are the classes the template derives from metrics.py's "on time", "late", "missed" and "not yet", with spaces turned into hyphens. The `.hit` rect is transparent and sits under the shape, so the outline shows.

Tests added:
- tests/test_web_layout.py, test_chart_hover_outline_covers_every_mark_shape: the hover stroke rule's targets include all four publishing statuses, plus every non-hit shape class rendered inside `g.mark` on the seeded metrics page.
- tests/test_web_layout.py, test_chart_hover_keeps_the_fill: no chart :hover/:focus rule sets fill, opacity, fill-opacity, filter or visibility, and the stroke width is between 1 and 2px.

Failures: none

Beyond the brief:
- The outline colour is `var(--muted)`, not the brief's example `var(--text)`. The implementer reported this. It passes about 7.5:1 on bg and surface, and it keeps the existing token-allowlist test unchanged. The brief allows it ("for example"), so it is not a defect. Severity: none.
- No `:focus-visible` rule was added. Marks are not focusable, and the brief says not to make them focusable, so this is fine. Severity: none.

Notes: ruff flagged two style issues in my first draft of the added tests. I fixed them in the test file before the final run.
