# EAR-B35 review report

Verdict: PASS
Summary: `--serious` is now `#b06f00` in both modes. The one chart hover rule draws a 1.5px
`var(--muted)` outline on every mark shape, with no opacity change. The CSS change is two lines,
scoped to `.page--metrics` and `svg.chart`, which only `metrics.html` uses. Five new tests read the
real stylesheet, and the tester showed by mutation that the old stylesheet fails all five. Existing
tests were added to only, never edited.

Findings:
- [Note] src/earbrief/web/static/earbrief.css:341: using `var(--muted)` for the outline, not the
  brief's example `var(--text)`, is the right call. The brief says "for example", and `--muted` is
  about 7:1 against `--bg` and `--surface` in both modes, well above the 3:1 it needs.
  `var(--text)` would have meant adding `text` to the exempt set in
  `test_metrics_chart_mark_rules_use_checked_tokens`. That loosens an existing test, which is a
  "Needs Peter" item. The one cost: that test's comment says `muted` is exempt as "axis labels",
  and it now also covers the hover outline. The new
  `test_chart_hover_draws_an_outline_and_changes_no_opacity` checks the outline's contrast
  separately, so nothing goes unchecked.
- [Note] src/earbrief/web/static/earbrief.css:341: the `:is(.bar, .on-time, .late, .missed, .not-yet)` list
  must be kept in step with `metrics.py`'s publishing statuses and the macro's `cls` (always
  `bar` today). If a new status is added, `test_chart_hover_outline_covers_every_mark_shape` only
  catches it when the seeded page renders it, because `PUBLISHING_STATUSES` is hard-coded. That
  is acceptable for now.
- [Note] No `:focus-visible` variant was added. Marks are not focusable, so the brief allows this.
- [Note] The outline is checked against the page background only, not against the bar fill next
  to it. That is what the brief asks, and the hover state is an extra cue (every number is also in
  the tables). The axe run in after-merge.md will show whether it reads well.

Scope: all three items are built, and nothing out of scope was touched. No other token changed, and
the markup is unchanged. after-merge.md has the axe re-run. The `PLAN.md` status edit is the
orchestrator's own. The implementer reported the one deviation (`--muted`).
Decision 0009 and conventions: no new dependency or build step, and contrast is kept by a test. The
OKLab helper is a small pure function in the test file, as the brief asked.

Invariants checked: EI-5 (public pages: the rules only match `svg.chart`, used only on admin
metrics), EI-8 and EI-11 (no settings, logs or data) all hold. No access, data, provider or
migration path is touched.
For the orchestrator: none
