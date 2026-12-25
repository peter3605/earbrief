# EAR-B41 review report

Verdict: PASS
Summary: The spec's tokens, type and components are built as written, and nothing about routes or
access changed. No blockers. Two small visual regressions should go into the /admin fix round.
Checked: full diff, all 20 screenshots, 4 references; font sums match the impl report. My narrowed
run (both layout files, test_public_site): 94 passed, `== all checks passed`.

Findings:
- [Should fix] src/earbrief/web/static/earbrief.css, `.page--wide`: from 48rem the header and footer
  have 2rem side padding but the page keeps 1rem. At 1280 /admin content starts at 48px and the
  wordmark and footer links at 64px; before this change they shared one edge. Fix: in the existing
  `@media (min-width: 48rem)` block add `.page--wide { padding-left: 2rem; padding-right: 2rem; }`,
  and extend test_the_footer_uses_the_headers_inner_box to cover it.
- [Should fix] earbrief.css, `h2`: the count in "Sources (1)" on /admin is smudged, its brackets
  touching the digit. `.muted` inside an `h2` inherits weight 800 and the tracking computed at the
  heading's size. "Bandit arms (n)" on /admin/metrics has the same markup. Fix: add
  `:is(h1, h2, h3) :is(small, .muted) { font-weight: 600; letter-spacing: normal; }` and a test.
- [Note] earbrief.css, `.wordmark`: `a:hover` is more specific, so a linked wordmark turns
  `--accent` on hover and no longer underlines. The spec does not say which it should do.
- [Note] earbrief.css, `.notice a`: it outranks `.button--primary`, so a primary link button inside a
  notice would be ink on ink in light mode. No template does this today; page stories should know.
- [Note] /admin at 375 scrolls sideways by 9px: already going back, not counted here.

Visible differences from the references (none needs action in this story):
- Page layouts are the old ones: no yellow hero, section blocks, ink player, band or closing block.
  Expected: EAR-B43 and phase J.
- Footer: links are body size with "·" between them; Main.png has smaller links, spaced, no dots,
  with a rule above. The brief keeps the markup.
- Placeholder is darker than in Topics.png and AppMix.png, on purpose, for contrast.
- Player and account keep emoji thumbs and the browser's grey audio bar; Today.png has "More like
  this" / "Less like this" and its own player.
- Account nav wraps "Sign out" to a second line at 375; Today.png has three nav items, not five.
- At 375 the "Sources and why" label sits about 4px below the middle of the thumbs.
- /admin: the one-digit "Invite the next" field spans the page (`.field` stretches it, as before), and
  "Trust" and "Fails" headings are left-aligned over right-aligned numbers (old markup).
- Header, wordmark, current-page bar, headings, buttons, fields, switches, section colours and wide
  tabular times match.
- Not seen: the end of components.html (lists, thumbs, chapters). The 3700px captures cut it off.

Invariants checked: EI-4 (no guard or route changed), EI-5 (public pages read nothing new), EI-8
(`no-referrer` kept, fonts from this site only), EI-10 (no migration), EI-11 (no new setting); all hold.
Deploy: fonts are under `src/`, which the image copies and .dockerignore does not exclude; the MIME
type is registered before the static mount.
For the orchestrator: `.cluster` is a new shared class that is not in the spec's component list; add it
there. Recapture components.html at full height.
