# EAR-57: Build the web app's shared layout and design system

Story: https://www.notion.so/429074d920fe81679154cd59b2ec3225
Depends on: EAR-46 (done)

## Goal
Every page the web app serves uses one base template and one stylesheet. Today each page carries
its own inline CSS and the browser's default controls. After this story every page has the same
header, type, colours in light and dark, forms, buttons and status messages. Each page reads well
on a phone and passes structural accessibility checks. EAR-58 to EAR-61 build their pages on this.

## Context to read
- `docs/specs/web-layout.md`: **the contract**. Build exactly this, and report any part you cannot.
- `docs/decisions/0009-web-design-system.md`: why there is no framework, no web fonts and no HTMX
  yet, why the base template sets `noindex` and `no-referrer`, and why axe runs outside the suite.
- `docs/conventions.md`, "Layout": templates and static files.
- `src/earbrief/web/templates/`: every template. `index.html` has the palette to start from.
  `_account_base.html` is the shell being replaced. `metrics.html` and `player.html` have the most
  page-specific CSS and script.
- `src/earbrief/web/app.py`: the routes that render each template and their guards, and the
  `/static` mount (`samples.STATIC_DIR`).
- The existing web tests (`tests/test_web*.py`, `tests/test_accounts.py`, `tests/test_waitlist.py`,
  `tests/test_setup*.py`, `tests/test_metrics*.py`, `tests/test_feedback*.py` and whichever exist).
  They show how each page is reached with valid credentials. They must keep passing. Where a test
  asserts exact markup that the layout changes, such as a class or a wrapper element, update the
  assertion to the new markup without weakening what it checks, and list each one in your report.
- `README.md`, "The web service: feed, audio and admin".

## What to build
Everything in `docs/specs/web-layout.md`:
- `base.html` and `earbrief.css`;
- every template moved onto `base.html`, and `_account_base.html` removed;
- the plain-language changes on `/setup`;
- the two accessibility tests (structure, and contrast);
- `scripts/render-pages.py`;
- the README.

**Who may see what does not change.** Public: `/`, `/privacy`, `/terms`, `/signin*` and
`/waitlist` (when on). Session: `/account`. Feed token: `/feedback` and `/listen/{name}`. Admin
token: `/admin`, `/admin/metrics` and `/setup`. A wrong or missing credential gets 404, as today.
`/static/earbrief.css` is public and contains nothing about any listener.

## Out of scope
- New pages, new routes, onboarding (EAR-58), real account pages (EAR-60), and rebuilding the
  index (EAR-61). Index content and script stay as they are; only its CSS moves.
- Changing page text, except the `/setup` plain-language change, and labels added for
  accessibility.
- HTMX, any JavaScript library, web fonts, CSS frameworks, or a Python or JS dependency (Playwright
  and axe included).
- The RSS feed, audio, chapters and `/email-in`, which are not HTML pages.

## Done when
- [ ] `base.html` and `/static/earbrief.css` exist as specified. `GET /static/earbrief.css`
  returns 200 with a `text/css` type. Checked by a test.
- [ ] Every page in the spec's table:
  - extends `base.html` and links the stylesheet;
  - has no `<style>` element, and no `style=` attribute except the data-computed ones listed in
    your report;
  - has `lang="en"`, the viewport meta, `no-referrer`, and exactly one `<h1>`.
  Checked by the structure test, which renders each page with valid credentials.
- [ ] On every page, each form control has a label (`for`, wrapping, or `aria-label`). Each button
  and link has text or an `aria-label`, and each image has `alt`. Checked by the structure test.
- [ ] `noindex` is on every page except `/`, `/privacy` and `/terms`, which keep their current
  indexability. Checked by the structure test.
- [ ] Every colour pair listed under "Contrast" in the spec meets its WCAG ratio in light and in
  dark. Checked by the contrast test, which parses `earbrief.css`.
- [ ] `/setup` no longer shows `Beta(` outside the "Model detail" `<details>`, and shows plain words
  for each arm. Checked by a test.
- [ ] **Access and escaping:**
  - Every private page still answers 404 for a wrong and a missing credential, through the existing
    tests unchanged.
  - A feed- or user-supplied value with `<script>` (an episode title, a rule's text, a waitlist
    email on /admin) still reaches each page escaped. Use existing tests or add one per page that
    shows such text.
- [ ] Nothing in the stylesheet is wider than 343px except inside `.table-wrap` (`overflow-x:
  auto`), and every table on admin, metrics and setup is wrapped. Checked by the structure test
  (tables wrapped) and by reading the CSS in review.
- [ ] `scripts/render-pages.py <dir>` writes one HTML file per page plus `static/earbrief.css`. It
  seeds fake data inside a transaction that it rolls back, and leaves the loop database as it
  found it. Run it once and list the files it wrote in your report.
- [ ] README updated: a short "Pages and the stylesheet" note under the web service section (the
  base template, the stylesheet, the accessibility tests and the render script), with the test
  command that covers it.
- [ ] `scripts/test.sh` passes, and the report quotes its last line.

## After merge (Peter)
Added to `docs/checklists/after-merge.md`: open `/`, `/feedback` and `/listen/...` from a phone in
light and dark mode on production, check that nothing scrolls sideways, and check that the audio
player still plays.

The PR screenshots and the axe run are the orchestrator's job before commit, from
`scripts/render-pages.py`.

## Paid calls
none

## Invariants
- **EI-4:** no route's guard changes, and private pages keep their 404 for wrong and missing
  credentials.
- **EI-5:** the public pages and the stylesheet read no listener data.
- **EI-8:** private URLs carry tokens, so every page gets `no-referrer`. The render script writes
  fake data only and logs no token.
- **EI-11:** no setting is added. Pages keep their content and behaviour.

## Changes

- After review round 1 (2026-12-02), fix round 1 does exactly these (see
  `work/reports/EAR-57-review.md`):
  1. `summary` in `earbrief.css`: drop `display: flex; align-items: center` so the disclosure
     triangle shows; keep the 44px target with padding and `min-height: 44px`.
  2. `body` gets `overflow-wrap: anywhere;` so long URLs, emails and interests never make a page
     scroll sideways at 375px.
  3. `tests/test_web_layout.py`: each control must have its own label (as the probes file checks);
     remove the `or any(page.wrapped)` shortcut and the dead code (`wrapped_in_label`, the empty
     `img` branch, the dead `rule` loop). This tightens new tests only. The README's test command
     also runs `tests/test_web_layout_probes.py`.
  4. Small, in passing: fix the comment in `_public.html` to give the real reason (the wordmark
     links home on public pages; `no-referrer` is what protects tokens); document or remove
     `RENDER_ANY_DB` in `scripts/render-pages.py`, add `hide_parameters=True` to its engine, drop
     the unused `audio_dir` argument; remove the unused `.status` rule.
- Not in this task: the metrics chart fills under 3:1 in light mode (unchanged from the old page,
  each has a text legend). Logged as a follow-up for Peter.
- After review round 2 (2026-12-02, PASS with one should-fix), fix round 2 does only this: put back
  `.status { font-weight: 600; }` in `earbrief.css`. Round 1 removed it, but `admin.html` still
  uses `class="status"` for the episode status. Also add `table { overflow-wrap: normal; }`, so
  table cells scroll inside `.table-wrap` instead of breaking dates and numbers mid-word.
- Before commit (2026-12-03): the orchestrator's screenshots and axe run are in
  `docs/screens/EAR-57/`. No page scrolls sideways at 375px. axe found one new serious problem:
  `.table-wrap` is not keyboard-focusable. Fix rounds were spent, so it is carried into EAR-58's
  brief. The problems that were there before are logged for Peter.
