# EAR-B41: New look: tokens, type and shared parts

Story: https://app.notion.com/p/440074d920fe81ee8680e5adeb190457
Depends on: none

## Goal
Every existing page takes the redesign's colours, type and shared parts, in light and dark, with no
page rebuilt yet. The home page is rebuilt on top of this in EAR-B43.

## Context to read
- `docs/specs/web-layout.md`: the contract. Build exactly its token table, type, components and
  contrast list. `docs/decisions/0030-redesign.md`: why.
- `docs/design/redesign/README.md`, and `screens/Main.png`, `Topics.png`, `Today.png`, `AppMix.png`
  (the switch). They are references: match them, do not copy the `.dc.html` code.
- `src/earbrief/web/static/earbrief.css`, `src/earbrief/web/templates/base.html`, `_public.html`,
  `_footer.html`, `_account_nav.html`, `_favicon.html`; `scripts/render-pages.py`.
- `tests/test_web_layout.py`, `tests/test_web_layout_probes.py`, `tests/test_public_site.py` (the
  page budget test), README "Pages and the stylesheet".

## What to build
- **The font.** Download Schibsted Grotesk as variable woff2, `latin` and `latin-ext` only, into
  `src/earbrief/web/static/fonts/`, unmodified, plus the licence as `OFL.txt`. Get the file URLs and
  `unicode-range` values from
  `https://fonts.googleapis.com/css2?family=Schibsted+Grotesk:wght@400..800&display=swap` (send a
  current browser's User-Agent) and the licence from
  `https://raw.githubusercontent.com/google/fonts/main/ofl/schibstedgrotesk/OFL.txt`. Use `curl` once
  each, into a new empty directory, and check the files start with `wOF2` before copying them in. If
  a download is refused, do not try another way: leave out the `@font-face` rules, keep `--font` as
  specified, and say so in the report. Put the source URLs and SHA-256 sums in the report.
- **`earbrief.css`**: the spec's tokens, type, layout and components. Page-specific rules for the
  index, player and metrics stay and take the new tokens; make them look right, but do not redesign
  those pages. Metrics chart tokens stay as they are (they already reach 3:1 on the new dark colours).
- **`base.html`**: `body_class`. **`_footer.html`** and **`_account_nav.html`**: markup only where the
  spec's header and footer need it. Same links, same words, same forms.
- **`_favicon.html`**: ink on signal yellow, same shape.
- **`/static/fonts/*.woff2` is served as `font/woff2`**, on any machine: Python's `mimetypes` may not
  know it in the slim image.
- **`scripts/render-pages.py`**: copy the fonts, and write `components.html` as the spec says. It is
  built by the script from the real base template; no route, and nothing under `web/templates/` that a
  route could serve.
- **Tests.** Extend the contrast test to the spec's whole list, with sections found by name. The
  page budget: each font file under 64 KB, at most two of them, the stylesheet under 32 KB, and no
  `url(` in the stylesheet that is not under `/static/`. The scoped-override probe covers every token
  the contrast test now checks. Look-pinning assertions may change to the new look; tests of isolation,
  credentials, claims, contrast, weight and structure must not get weaker.
- README: "Pages and the stylesheet" says there is one self-hosted font, and names the component sheet.

These pages are what they were: public pages need no credential, `/listen` and `/feedback` need the feed
token, account pages the session, admin pages the admin token, and a wrong or missing one still gets
404 or the sign-in page exactly as today. No route handler changes except how fonts are served.

## Out of scope
- Any page's wording, layout blocks, routes or names (EAR-B43 and phase J), the social card image,
  the iOS app, HTMX, a new dependency, any JavaScript.

## Done when
1. `earbrief.css` holds every token in the spec's table with those values, in light and dark. A test
   compares the section tokens and checks that no colour is written outside the token blocks.
2. The contrast test covers the spec's list, and fails if a new `--section-*` is unreadable.
3. `.section` with an unknown or missing name shows the neutral colour, and each known name has its own.
4. Buttons, fields, switch (checkbox and button forms), tag, panel, notices, header and footer are in
   `components.html`, which passes the structure checks every page passes.
5. Every page still renders, passes the existing structure tests, and has no text a listener would
   lose. No page has a `<style>` element or a `style=` attribute.
6. Fonts are served as `font/woff2` from this site; no page or stylesheet asks another site for anything.
7. Focus is visible on every kind of control, reduced motion is honoured, and targets are 44px.

## Running the checks
`caffeinate -i scripts/test.sh tests/test_web_layout.py tests/test_web_layout_probes.py`, then
`tests/test_public_site.py tests/test_public_site_claims.py tests/test_legal_pages.py`, then
`tests/test_web.py tests/test_account_pages.py tests/test_account_pages_probes.py`, each in the
foreground with a 600000 ms timeout. Run the full lint by letting `scripts/test.sh` do it. CI covers
the rest. Then run `scripts/render-pages.py` into the scratch directory as its docstring says, using
the loop's database the way `scripts/test.sh` sets it, and look at the output for broken markup. The
orchestrator takes the screenshots.

## After merge
Nothing for Peter beyond looking at the pages; the orchestrator adds that line.

## Paid calls
None.

## Invariants
EI-4 (nothing about access changes), EI-8 (`no-referrer` on every page; a third-party font request
would leak that a private page was opened), EI-11 (no new setting).
