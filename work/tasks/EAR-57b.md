# EAR-57b: Fix the admin pages' accessibility: chart contrast, chart names, the empty table header

Story: https://www.notion.so/42c074d920fe81bab530c134d4bbf19f
Depends on: EAR-57 (done)

## Goal
Three accessibility problems on admin pages get fixed. The axe run in `docs/screens/EAR-57/README.md`
found them, and EAR-57 left them as they were. After this task they are fixed and held by tests.

## Context to read
- `docs/screens/EAR-57/README.md`: the axe findings (`svg-img-alt`, `empty-table-header`, light
  chart fills under 3:1).
- `docs/decisions/0009-web-design-system.md`: the design system's tokens and contrast rules.
- `src/earbrief/web/static/earbrief.css`, the "Metrics (admin charts)" section: the
  `.page--metrics` chart tokens (`--series-1`, `--series-2`, `--good`, `--serious`, `--critical`,
  `--none`), for light and for dark.
- `src/earbrief/web/templates/metrics.html`: the chart macros, which emit `<svg class="chart" ...
  role="img">`. Each one has a text legend and a table of the same numbers.
- `src/earbrief/web/templates/admin.html` ~line 37: the waitlist table's empty last `<th>`.
- `tests/test_web_layout.py`: `token_blocks`, `ratio` and `test_contrast_pairs_meet_wcag` are the
  pattern to follow. `test_no_scoped_block_overrides_a_contrast_checked_token` reads page-scoped
  blocks.

## What to build
1. **Chart contrast.** Every chart mark colour on `/admin/metrics` must reach at least 3:1 (WCAG
   1.4.11, non-text contrast) against the background the chart is drawn on (`--bg`, and `--surface`
   if a chart can sit on it). This must hold in light and dark mode:
   - every fill and stroke token for data marks in `.page--metrics`;
   - `--none` (the "not yet" bar) too, because it marks data.
   Change only token values; keep each hue recognisable. `--grid` is decoration and is exempt.
   Dark mode must not drop below 3:1 either.
2. **Chart names.** Every `<svg role="img">` on the metrics page gets an accessible name that says
   what the chart shows, through `aria-labelledby` (pointing at the chart's heading or a caption id)
   or `aria-label`. The ids must be unique on the page, including when a macro runs more than once.
   Do not put numbers in the name; the table beside each chart carries them.
3. **Table header.** The `/admin` waitlist table's action column gets a header with text (for
   example "Action"), visually hidden with the stylesheet's existing visually-hidden class if there
   is one. Otherwise add one small utility class.

## Out of scope
- Any other page, chart layout, chart data or colours outside `.page--metrics`.
- The `/how-it-works` diagram's `role="img"` (it already has a title and desc).
- New dependencies, such as an axe runner in the suite. The orchestrator re-runs axe in a browser
  after review.

## Done when
- [ ] Every data-mark colour token in `.page--metrics` reaches 3:1 against `--bg` (and against
      `--surface` if a chart sits on it), in light and dark mode. This is checked by a new test
      that parses the light and dark `.page--metrics` blocks with the existing helpers, and that
      fails if a data-mark token is added without a check.
- [ ] Every `<svg role="img">` in the rendered `/admin/metrics` (admin credentials, seeded data so
      every chart renders) has a non-empty accessible name: an `aria-label`, or an
      `aria-labelledby` whose ids all exist on the page. All ids on the page are unique. Checked by
      a TestClient test.
- [ ] The rendered `/admin` waitlist table, with at least one waitlist row, has no `<th>` without
      text. Checked by a TestClient test.
- [ ] Existing layout and contrast tests pass unchanged.
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
None.

## Paid calls
None.

## Invariants
- EI-5: none of this touches public pages. Admin pages stay behind admin auth; a missing or wrong
  credential still gets 404, as today.
