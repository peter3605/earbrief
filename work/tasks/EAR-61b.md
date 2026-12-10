# EAR-61b: Make the public site's wording on trust and sources true on every path

Story: https://www.notion.so/42c074d920fe816fa5f3e420c8f20fa5
Depends on: EAR-61 (done)

## Goal
`/` and `/how-it-works` say exactly what checks the script and what does not. Grounding is claimed
for the news stories only. The traffic and weather segment is described as written by code from live
NWS and DC road-closure data. Each claim is held by a test, so the pages cannot drift from the code.

## Context to read
- `docs/specs/public-site.md`, section "Trust and sources wording (EAR-61b)": **the contract**. It
  lists the code facts, the wording each page needs, what is banned and the tests to add. Its
  "Rules for every public page" section applies too.
- `work/reports/EAR-61-test.md` and `work/reports/EAR-61-review.md`: what was found untrue or
  awkward last time.
- `docs/decisions/0014-public-site.md`: claims rest only on what is built.
- `src/earbrief/web/templates/index.html` ("Why you can trust it") and
  `src/earbrief/web/templates/how_it_works.html` (the diagram `<desc>`, the figcaption and the
  stages list): the text to change.
- `src/earbrief/script.py` (`_ground` and every caller: main call, retry, backfill, reframe, judge
  rewrite), `src/earbrief/local.py`, `src/earbrief/opening.py`: the code the claims must match.
- `tests/test_public_site_claims.py`: the pattern for claims tests and their premise tests.

## What to build
- Template text only, on the two public pages, as the spec section sets out:
  - `/` gets the "Checked against its sources" point, limited to news stories. Do not mention the
    local segment on `/`.
  - `/how-it-works`:
    - The allowlisted-sources stage, and the diagram `<desc>`, name the NWS forecast and the DC
      road-closure map alongside the feeds.
    - The "Script, then check it" stage says which model calls write and which code checks.
    - A Traffic and weather description is added.
- New tests in `tests/test_public_site_claims.py`, each with a premise test that ties the claim to
  code, as listed in the spec.
- Keep the pages database-free and the copy plain. Keep the existing page structure and styles.
- Do not say who gets the traffic and weather segment. DESIGN is unsettled on that; it is a "Needs
  Peter" entry.

## Out of scope
- Any change to `script.py`, `local.py`, `opening.py`, the pipeline or the prompts. If a claim the
  spec asks for turns out untrue of the code, stop and report it; do not change the code to fit.
- Grounding the local segment's numbers.
- Changing who receives the local segment.
- Changing or deleting any existing assertion in `tests/test_public_site_claims.py`. Only add tests.
  The test `test_no_page_says_every_name_and_number_is_checked_while_the_local_segment_is_on` must
  still pass unchanged.
- The sample audio, Open Graph and layout.

## Done when
- [ ] `/` says that the names and numbers in each news story are checked against that story's
      sources before voicing, and that a failing story is dropped. A test checks this, with a
      premise test that `script` drops a segment `_ground` fails.
- [ ] `/how-it-works` describes the traffic and weather segment as written by code, not a model,
      from that morning's NWS forecast and DC road-closure data. A test checks this, with a premise
      test that `local.py` makes no model call and uses those URLs.
- [ ] `/how-it-works` names the NWS and DC GIS fetches alongside the allowlisted feeds, in the stage
      text and the diagram `<desc>`. Checked by a test.
- [ ] The "Script, then check it" stage names both a model that writes and code that checks. Its
      words are true on the retry, backfill and reframe paths, the judge-rewrite path and a spent
      budget (judge unscored, reframe skipped). Checked by a test.
- [ ] Neither page uses "grounded", "one call", "every episode" or "every segment" about the
      script. Neither page says the open, the sign-off or the traffic and weather segment is checked
      against sources. Checked by a test.
- [ ] Every existing test in `tests/test_public_site_claims.py` passes unchanged.
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
None. The existing EAR-61 after-merge items still apply.

## Paid calls
None. No prompt changes.

## Invariants
- EI-5: the public pages still read no listener data and stay database-free.
- EI-2: the page describes EI-2 as it actually holds. Grounding applies to news stories; no code
  path voices an unchecked story.
- EI-11: no new settings.

## Changes
- 2026-12-04, after the first test report: the spec section was wrong in two places and is fixed.
  The script stage now says code uses a fixed open and sign-off when the open fails its check or the
  reframe cannot run. The checking claim now says code checks against the headlines, summaries and
  names gathered from a story's sources, not "source articles"; this applies to both pages. Also
  "two fixed sources of live data", and the judge "scores when it can". The tester's two new tests
  stand and must pass. Only the page text changes.
- 2026-12-05, after the second test report: the spec merged two fallbacks. Code uses a fixed open
  when the open fails its check, and uses a fixed open and sign-off only when the line-up changes
  and the reframe cannot run. The spec's script-stage wording is corrected; only page text changes.
  The tester's new test `test_the_script_stage_is_true_of_the_sign_off_when_only_the_open_fails_its_check`
  stands. This is the last fix round.
