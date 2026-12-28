# EAR-B43: Rebuild the home page

Story: https://app.notion.com/p/440074d920fe81ea95cccee5dcf2f893
Depends on: EAR-B41 (tokens and parts), EAR-B42 (`SectionTag`)

## Goal
`/` matches the redesign: the sample episode's running order is the hero and plays the real audio.

## Context to read
- `docs/specs/home-page.md`: the contract. `docs/design/redesign/Main.dc.html` and
  `docs/design/redesign/screens/Main.png` (look at the picture): the reference. Do not copy its code.
- `docs/specs/web-layout.md`: tokens and components. `docs/specs/public-site.md`: rules for public
  pages, Open Graph, page weight, and the facts under "Trust and sources wording".
- `src/earbrief/web/templates/{index,_public,_footer,base,_og}.html`, `web/static/earbrief.css`,
  `web/sample.py`, `web/static/sample/episode.json`, `web/static/og/earbrief-og.svg`,
  `src/earbrief/sections.py`, `web/app.py` (`home`, `share_context`), `scripts/render-pages.py`.
- `tests/test_public_site.py`, `test_public_site_claims.py`, `test_web_layout*.py`,
  `web_layout_support.py`, and the tests of `sample.py`.

## What to build
- Everything in `docs/specs/home-page.md`.
- **Route:** `GET /`. Anyone may see it; there is no credential. It reads no database, no session and
  no listener data (EI-5), makes no request outside this site, and keeps its cache header.
- Remove CSS only the old home page used, after checking no other template uses it.
- **Tests that pin the old page.** Peter approved changing tests of wording and layout. Tests of
  isolation, credentials, claims, contrast, page weight and structure keep their strength: each claims
  test must check the new sentence as strictly as it did the old. List every changed assertion in the
  report with its old and new text. Delete no test; if one has nothing left to check, stop and say so.
- **New claims tests**, each tied to code or a shipped file, not only to the page's text: hand-picked
  outlets; names and numbers checked and a failing story dropped; repeats count once; original
  articles linked from an episode; a typed wish becomes a setting that can be switched off; a rating
  changes the next episode; written and read by AI; free. Reuse existing premise tests.
- `scripts/render-pages.py`: write a second home page with sign-in off (`index_off`), and copy the
  sample files and fonts it needs, so that both can be photographed and the audio played.
- README where it describes the sample or the home page.

If the new code fails: the feed and the morning run do not touch it. A bad `episode.json` field or
`sections.yaml` gives neutral rows, not a 500.

## Out of scope
- Other pages' layouts, the waitlist page, the sample audio, `how_it_works.html` beyond the shared
  footer, iOS, any new dependency.

## Done when
- [ ] `/` has the five blocks in the spec with its wording; one `h1`; no `style=` or `<style>`.
- [ ] Six rows for the shipped sample, in playing order, with section label, short title, length and
      a height class that follows the length; the total reads "6 minutes 22 seconds".
- [ ] Rows and the play button drive the one `<audio>`; `preload="none"`; without script the native
      controls show and nothing on the page does nothing when pressed. Tests cover the markup;
      say in the report how you exercised the script in a browser.
- [ ] Sign-in on: posting the form's fields works as on the waitlist page. Off: no form, no
      `/waitlist`, no `/signin`, and the "not open" line.
- [ ] No database, no outside request, under the 40 KB test, contrast tests pass in both themes,
      including the row being heard.
- [ ] Every claim has a test that would fail if the code stopped doing it.
- [ ] A sample with no sections, an unknown section, no sample, and a placeholder each render.
- [ ] The OG image is remade in the new look and its test passes.
- [ ] No sideways scroll at 375; 44px targets; visible focus on every block's colour; reduced motion.
- [ ] The narrowed suite passes: the files above, `test_sections.py`, `test_story_sections*.py`, the
      waitlist and legal-page tests.

## Running the checks
`caffeinate -i scripts/test.sh <one to three files>`, foreground, timeout 600000 ms, one run at a
time. `FRESH_DB=1` in front clears rows left by a killed run. Add each new test file's measured time
to `tests/durations.json`, then run `tests/test_shards.py`. For looking at the page: render with
`scripts/render-pages.py` and use headless Chrome; stop any server you start.

## After merge
In `docs/checklists/after-merge.md` (the orchestrator adds them): play the sample on a real phone;
Lighthouse on production; the shared-link picture.

## Paid calls
None.

## Invariants
- EI-5: `/` holds no listener data and reads none. EI-11: bad sample data never breaks the page.
- EI-1 to EI-3: the page claims checks for news stories only.

## Changes
Fix round 1 (from `work/reports/EAR-B43-test.md` and the screenshots):
1. A non-finite `duration_s` or `start_s` in `episode.json` must not break the page: `sample.load()`
   treats it like any other unreadable file. The tester's four cases must pass unchanged.
2. A chapter whose `title` is null or not text must not print "None": treat the file as unreadable,
   or leave the row out; test it.
3. In a window taller than the page (1280 by 3000) a blank gap opens between the closing block and the
   footer. The closing block and footer must stay joined at any window height: let the closing block
   take the spare height, or let the footer follow it with the closing colour below. Fix it for `/`
   only, in CSS, and check at 1280 by 3000 and 375 by 5000, light and dark.
4. The "outlets we chose by hand" claims test silently skips sources with no URL. Make it say so: the
   only such source is the email one, and its items reach only the listener who forwarded them (lean on
   the existing visibility code or its tests). Wording on the page stays.

Fix round 2 (from `work/reports/EAR-B43-review.md`, its two "should fix" items):
1. The rating claim's test must fail if `run.profile_update_best_effort` stops updating each listener's
   profile. Do it as the review describes: call the real function and record the updates.
2. When the audio errors part way, no row stays marked as heard (`aria-pressed="false"` on all).
   Reproduce and check it in headless Chrome.
3. Save a photograph of the page with the second row being heard, 1280 and 375, light and dark, as
   `docs/screens/EAR-B43/playing-<width>-<theme>.png`.
