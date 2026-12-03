# EAR-57 screenshots and axe run

Taken 2026-12-03 by the orchestrator. The pages are from `scripts/render-pages.py`, with fake data
only, served locally and shown in Chrome inside an iframe 375px or 1280px wide. Light and dark come
from injecting the stylesheet's own light or dark tokens.

Files:
- `index-375-light.jpg`
- `feedback-375-light.jpg`, `feedback-375-dark.jpg`
- `player-375-dark.jpg`
- `setup-375-dark.jpg`
- `admin-1280-dark.jpg`
- `metrics-1280-light.jpg`

**Sideways scrolling at 375px:** none of the 16 rendered pages scrolls sideways
(`scrollWidth <= clientWidth`).

**axe-core** (wcag2a, wcag2aa, best-practice; injected into the local browser session only):
- No violations on 14 of the 16 pages: every page except admin and metrics.
- `scrollable-region-focusable` (serious) on admin and metrics, where a table overflows at 375px:
  `.table-wrap` cannot be scrolled from the keyboard. This came with EAR-57's wrapper. The fix (`tabindex="0"`,
  `role="region"` and an `aria-label` on each `.table-wrap`) is carried into EAR-58's brief.
- `svg-img-alt` (serious, 8 charts on metrics): the chart `<svg role="img">` has no accessible
  name. This was there before EAR-57, along with the light-mode chart fills under 3:1. Both are
  logged for Peter as one follow-up.
- `empty-table-header` (minor, admin waitlist table): the action column's `<th>` is empty. This
  was also there before EAR-57.
