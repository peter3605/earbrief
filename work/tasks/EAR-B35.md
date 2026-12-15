# EAR-B35: Publishing chart: amber for 'late' and an outline instead of fading on hover

Story: https://www.notion.so/42e074d920fe816f824bd77a67e9fc03
Depends on: EAR-57b (done)

## Goal
On `/admin/metrics`, the publishing chart's "late" cells become an amber that passes 3:1 and is
easy to tell from "missed" red. Hovering a chart mark draws an outline instead of fading it, since the
fade took a bar below 3:1. Peter chose both on 2026-12-06 (story notes).

## Context to read
- `docs/decisions/0009-web-design-system.md`: tokens and the contrast rule (WCAG AA, 3:1 for
  non-text marks).
- `work/tasks/EAR-57b.md` and `work/reports/EAR-57b-*.md`: how chart contrast was fixed and tested.
- `src/earbrief/web/static/earbrief.css` ~lines 315-360: the `.page--metrics` tokens (`--serious`
  is "late", `--critical` is "missed"), and `svg.chart g.mark:hover .bar { opacity: .75; }`.
- `src/earbrief/web/templates/metrics.html` ~line 120-140: the publishing chart and its legend
  (`swatch--serious`).
- `tests/test_web_layout.py`: `ratio`, `test_contrast_pairs_meet_wcag` and the chart-mark test near
  line 312 are the pattern to extend.

## What to build
1. **Amber "late".** Set `--serious` in `.page--metrics` to `#b06f00` for light and dark mode alike.
   It passes about 3.9:1 or better against `--bg` and `--surface` in both modes. The legend swatch
   follows the token. Keep the token name, and change no other token.
2. **Outline on hover.** Remove every opacity change on chart hover. Hovering a chart mark (`g.mark`,
   covering both the plain bars and the publishing chart's status cells, whichever selectors they
   use) instead draws an outline: a stroke in a colour that passes 3:1 against `--bg` and
   `--surface` in both modes (for example `var(--text)`), about 1.5px wide. The fill colour does not
   change. If the same hover rule should also apply on `:focus-visible`, where a mark is focusable,
   add it; do not make marks focusable in this task.
3. **Tests** in `tests/test_web_layout.py`, reading the real stylesheet as the existing tests do:
   - `--serious` reaches at least 3:1 against `--bg` and `--surface`, in light and dark mode.
   - "Clearly apart from missed": `--serious` vs `--critical` has an OKLab distance of at least
     0.12 and an OKLab hue-angle gap of at least 30°, in each mode where either is defined. The
     helper is a small pure function in the test file, no new dependency. For reference: the old
     `#d0642c` scores 0.080 and 20° (fails), `#b06f00` scores 0.138 and 44° (passes).
   - No `svg.chart` rule with `:hover` (or `:focus`) sets `opacity`, and a `:hover` rule on chart
     marks sets a `stroke` whose colour passes 3:1 against `--bg` and `--surface` in both modes.

## Out of scope
Any other chart colour, page, or token; the chart's markup beyond what the hover rule needs;
an axe runner or any new dependency.

## Done when
- [ ] `--serious` is `#b06f00` and passes 3:1 against `--bg` and `--surface` in light and dark
      mode, checked by the new or extended contrast test.
- [ ] `--serious` and `--critical` differ by an OKLab distance of at least 0.12 and a hue gap of at
      least 30°, checked by a new test that fails on the old `#d0642c`.
- [ ] Chart hover changes no opacity and draws an outline that passes 3:1, checked by a new
      stylesheet test.
- [ ] Existing layout and contrast tests pass unchanged.
- [ ] `scripts/test.sh tests/test_web_layout.py tests/test_metrics*.py tests/test_web*.py` passes
      (the narrowed run, rule 14); CI on the pushed commit is the full run.

## After merge (Peter)
Re-run axe on `/admin/metrics` in light and dark mode (as in `docs/screens/EAR-57/README.md`) and
confirm it stays clean; added to `docs/checklists/after-merge.md`.

## Paid calls
none

## Invariants
none (a stylesheet change on an admin page; no access, data or pipeline change).
