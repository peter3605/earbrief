# EAR-B44-ci: Bring the stylesheet back under its budget

Fix round for a red CI run on `1c641b9` (EAR-B44). It is done in the tree that already holds EAR-B45 and
is committed with it, because EAR-B45 adds to the same file.

## Read first
- `docs/decisions/0033-stylesheet-per-area.md` (the decision; follow it exactly)
- `docs/specs/web-layout.md`, "Files" and "`base.html`"
- `docs/conventions.md`, `docs/invariants.md`

## The failure
`tests/test_public_site.py::test_the_stylesheet_and_fonts_stay_small_and_on_this_site`: the stylesheet was 34,808 bytes,
the limit is 32 * 1024. It is 39.7 KB now.

## Build
1. Split `src/earbrief/web/static/earbrief.css` as the decision says. Move rules as they are, comments included. Do not
   rewrite, tighten or drop any.
2. Give `base.html` a `styles` block after the shared link; each page links only the area files it uses. Check every
   template and every route that renders one (partials such as the player appear on `/account`, `/listen/...` and
   the episode page; the home page may use player or onboarding classes).
3. Keep the result of the cascade the same. Rules at the end of today's file (`[hidden]`, motion, public site)
   now come before the area files: check each still wins where it did.
4. Tests:
   - the existing test keeps its assertions, now for **every** `.css` file under `static/`; fonts referenced only by
     `earbrief.css`; no `:root` or colour outside it except the metrics chart tokens;
   - a new test renders every page the accessibility test in `tests/test_web_layout.py` renders and asserts the
     stylesheets it links exist and total under 32 * 1024 bytes, `earbrief.css` first;
   - a test that every class a page uses which any stylesheet defines is defined in a stylesheet that page links, so
     a missing link fails;
   - tests that read `earbrief.css` for contrast, tokens or rules read all the files where they need to. None gets weaker.
5. `scripts/render-pages.py` must still produce pages that open with their styles.

## Out of scope
Any change to how a page looks; EAR-B45's content; the 32 KB number.

## Done when
- [ ] The failing test passes with its limit unchanged, and the per-page and missing-link tests pass.
- [ ] A rendering of every page from before and after your change looks the same: compare computed styles or
      screenshots in Chrome at 375 and 1280, light and dark, for home, both sign-up steps, `/account`, `/listen`,
      the episode page, `/admin` and `/admin/metrics`. Say how you compared.

## Test commands
`caffeinate -i scripts/test.sh <one to three files>`, foreground, 600000 ms timeout, one run at a time: `test_public_site.py`,
`test_web_layout.py`, `test_web_layout_probes.py`, then the home, onboarding, today page, player and metrics test files.
Then `test_shards.py` if you add a test file. No paid calls.

## Report
`work/reports/EAR-B44-ci-impl.md`, under 40 lines, quoting the last line of each run.
