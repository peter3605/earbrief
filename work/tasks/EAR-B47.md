# EAR-B47: Move the remaining pages to the new look

## Read first
- `docs/specs/remaining-pages.md` (the contract), `docs/specs/web-layout.md`
- `docs/decisions/0030-redesign.md`, `0033-stylesheet-per-area.md`
- `docs/design/redesign/screens/AppSignIn.png`, `AppPickApp.png` (look, do not copy code); `docs/screens/EAR-B43`, `EAR-B44`,
  `EAR-B45` and `EAR-B46` for the pages already built
- `docs/conventions.md`, `docs/invariants.md` (EI-1, EI-4, EI-5, EI-10)

## Build
Everything in the spec: the short-task layout and its pages, the reading pages, podcast app, delete account, `/feedback`,
a light pass on `/setup` and admin, the home page intro, and the renderer. Reuse shared parts before
adding rules; remove templates and rules nothing uses any more.

## Tests
- Each page: h1, form action, field names, credentials and status codes unchanged; errors and results keep their roles.
- The word test in the spec, over every listener page and state.
- Privacy and terms: compare the page's text with the old text after the one term is replaced; nothing else differs.
- `/feedback`: ratings post 1 and -1, the pair has text names and `aria-pressed`, the token stays in every form.
- The private link appears only in the reply to the POST, as now.
- Tests that pin old wording or layout may change to pin the new. Tests of isolation, credentials, claims, contrast, page weight and
  structure keep their strength; list every changed expectation in the report.

## Out of scope
New routes or fields; changing what any legal sentence means; admin features; the iOS app; emails.

## Done when
- [ ] Every page in the spec uses the new system, meaning unchanged, and works without JavaScript.
- [ ] Admin pages are readable in light and dark.
- [ ] No listener page says "feed", "RSS" or "rule" (except `/how-it-works`).
- [ ] axe-core reports nothing on any rendered page, 375 and 1280, light and dark. The orchestrator runs axe after you; do not install or download it.
- [ ] The home intro's last word is not alone on its line at 1024, 1280 and 1440.
- [ ] No sideways scroll at 320, 375 and 1280; targets are 44px; focus shows on every background, in dark mode too.

## Test commands
`caffeinate -i scripts/test.sh <one to three files>`, foreground, 600000 ms timeout, one at a time, never in the background: the files covering web layout,
public site and claims, waitlist, sign-in, feedback, account pages, account deletion, onboarding, home page and metrics. New test files get a time in
`tests/durations.json`, then `test_shards.py`. No paid calls.

## Report
`work/reports/EAR-B47-impl.md`, under 40 lines, quoting the last line of each run. Say what you looked at in Chrome.

## Changes
- **Fix round 1** (test report). (1) `RULE_SENTENCE` in `src/earbrief/why.py` becomes "It matches something you asked
  for." (`docs/specs/segment-why.md` and decision 0020 are updated); rename nothing else in the API. (2)
  `scripts/render-pages.py` seeds one story whose recorded `detail.rules` > 0, so the word test sees the sentence on
  `/account` and `/listen`. (3) GET `/feedback` passes the injectable `now` to `feedback_context`.
