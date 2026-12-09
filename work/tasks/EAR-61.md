# EAR-61: Rebuild the public site: product page, new sample episode, and a separate 'how it's built' page

Story: https://www.notion.so/429074d920fe819c90c7ed0563b57d15
Depends on: EAR-43, EAR-55, EAR-57 (all done)

## Goal
`/` pitches Earbrief to a listener (what it is, a sample, why it can be trusted, a waitlist form and
a sign-in link), and the engineering write-up moves, updated, to `/how-it-works`. Shared links
preview with Open Graph tags and an image.

## Context to read
- `docs/specs/public-site.md`: **the contract**. Build exactly this, and report any part you cannot.
- `docs/decisions/0014-public-site.md`: why the split, why claims must map to code, why no
  Lighthouse in the repo and no sample change.
- `docs/DESIGN.md` §1–2 (goals G3/G4, the allowlist, "No laundering"), the grounding validation
  and judge section, and the multi-listener sections (§18): the facts the pitch and the
  how-it-works page must match.
- `docs/specs/web-layout.md` (structure test, `INDEXABLE`, public header), `docs/specs/waitlist.md`,
  `docs/specs/legal-pages.md` (how the legal pages prove they read no DB).
- `src/earbrief/web/app.py`: `GET /` (~1052), `/waitlist` (~1248), `/signin` (~1112),
  `WebConfig.signin_on`, `public_base_url`.
- Templates `index.html`, `_public.html`, `_footer.html`, `base.html`, `waitlist.html`;
  `src/earbrief/web/sample.py`.
- The episode's show notes builder and the AI disclosure from EAR-62 (to confirm the claims about
  source links and "AI-generated").
- Tests: `tests/test_web.py` (~495–537 and ~707–737), `tests/test_waitlist.py` (~268–272),
  `tests/test_legal_pages.py` (~160–184), `tests/test_web_layout.py` (`INDEXABLE`, structure),
  `tests/test_web_layout_probes.py` (`EXPECTED_STATUS`), `scripts/render-pages.py`.
- `README.md` ~947–970 (the public page), ~788–799 (indexable pages).

## What to build
Everything in the spec:
- `/` rebuilt as the product page: hero with the inline waitlist form and sign-in line (sign-in on)
  or a "not open yet" line (sign-in off), the sample, "Why you can trust it", "How it is made for
  you", and a prominent link to `/how-it-works`. The "one-listener project" footer line goes.
- `GET /how-it-works` with today's architecture diagram and stages, updated to be accurate for
  the multi-listener system.
- Public header nav (How it works; Sign in when sign-in is on), footer gains "How it works".
- Open Graph and Twitter tags on both pages; URL tags only when `PUBLIC_BASE_URL` is set.
- `static/og/earbrief-og.svg` and the 1200×630 PNG made from it with a tool already on the machine
  (no new dependency; command in the report and the SVG's top comment).
- Tests, `render-pages.py` and `EXPECTED_STATUS` gain `how_it_works`, README.

**Who may see what:** both pages are public, read no database and no listener data (EI-5). No new
setting. Sign-in off or `PUBLIC_BASE_URL` unset: the form, sign-in link and OG URL tags are simply
absent; the pages still render (EI-11).

**Existing tests:** the assertions on `/` about the architecture SVG, `#architecture-heading`,
`#how-heading` and the "thumbs are the signal" wording **move** to `/how-it-works` with the same
content checks. List each moved assertion under "Tests whose expected result changed" with the
reason. Do not delete or loosen any other test.

**The claims:** in the report, list every claim the two pages make about how Earbrief works, each
with the file or DESIGN section that makes it true. Leave out any claim that is not true today and
say so.

## Out of scope
- Changing the sample audio or `sample.py` (Peter records the new sample after merge).
- `/waitlist`'s own page, limits or behaviour; `/signin`; the legal pages' text.
- Lighthouse, axe or any new tooling or dependency in the repo.
- Any database read on a public page; analytics; external fonts or scripts.

## Done when
- [ ] `/` has the hero, the inline waitlist form and sign-in link with sign-in on, neither (and the
  "not open yet" line) with sign-in off, the sample player, the trust points and a link to
  `/how-it-works`; no "one-listener project" and no architecture SVG. Checked by tests.
- [ ] Posting the inline form's fields to `/waitlist` behaves as the waitlist page's form. Checked by
  a test.
- [ ] `/how-it-works` is 200, indexable, has the diagram and stages (moved assertions) and links
  back to `/`. Checked by tests.
- [ ] Both pages render with every DB dependency refusing and contain no secret or listener data.
  Checked by tests.
- [ ] OG tags present with absolute URLs when `PUBLIC_BASE_URL` is set; the four URL tags absent
  when unset. Checked by tests.
- [ ] The OG PNG exists, is 1200×630 and under 200 KB. Checked by a test.
- [ ] Both pages under 40 KB of HTML, the audio `preload="none"`, no external request, every
  `<img>` sized and with alt. Checked by tests.
- [ ] Both pages pass the EAR-57 structure, contrast and width tests.
- [ ] Every claim mapped to code or DESIGN in the report.
- [ ] README updated: the public pages, `/how-it-works`, the OG image and how to remake it.
- [ ] `scripts/test.sh` passes, and the report quotes its last line.

## After merge (Peter)
Added to `docs/checklists/after-merge.md`: record and hand-pick a new sample episode after EAR-43
(varied topics, no listicles, no two stories from one source) and install it with `sample.py`;
Lighthouse mobile ≥ 90 for performance and accessibility on `/` and `/how-it-works` in production;
paste a production link into a messaging app and check the preview.

## Paid calls
none.

## Invariants
- **EI-5:** public pages read no listener data and no database.
- **EI-8:** nothing new is logged.
- **EI-11:** sign-in off and `PUBLIC_BASE_URL` unset leave the pages working without the form,
  sign-in link or OG URL tags.

## Changes

- After the tester's FAIL (2026-12-03, `work/reports/EAR-61-test.md`): the spec's claims rule now
  says claims must be true of production **with its default settings**. Fix round 1 does exactly
  these:
  1. The "first episode within minutes" sentence is shown only when `config.first_episode_jobs` is
     on; otherwise the page says the first episode arrives the next morning, as the subscribe page
     does.
  2. Remove the global spend cap claims (both sentences); keep the per-episode cap only if it is on
     by default.
  3. Remove the fallback model provider sentence.
  4. Check "Newsletters arrive by email from allowlisted senders" against the README and the box
     compose file: keep it only if email ingest runs with the deployed defaults; otherwise remove it.
  5. Re-check every other sentence on both pages against the same rule, and update the claims
     table in the report with a "default settings" column. Leave out any other claim that fails it.
  6. The tester's `tests/test_public_site_claims.py` must pass unchanged, except where item 1's
     conditional rendering needs a test for the "on" case as well (add it; do not loosen the "off"
     case).
- After review round 1 (2026-12-03, CHANGES; see `work/reports/EAR-61-review.md`), the spec's
  claims rule also covers absolute words ("at least", "every", "always", "never") on every code path.
  Fix round 2 does exactly these:
  1. `how_it_works.html` ~136: replace "Each episode covers at least three topics." with wording
     true on a thin day (e.g. "It aims for at least three topics; a thin day runs with the topics it
     has."), or remove it. Re-check every other absolute claim on both pages the same way; add the
     sentence and any other changed one to the claims table.
  2. `how_it_works.html` ~113: make "in turn" accurate (the box builds up to two listeners at once),
     or drop the phrase.
  3. `tests/test_public_site.py`, the first-episode on/off test: keep the `refusing_client`
     generator and close it after the requests (`try/finally`), or make it a context manager; same
     assertions.
  4. The README (~961) and the `app.py` module docstring list `FIRST_EPISODE_JOBS` among what the
     public pages read (config only).
  5. In the report, correct the fix-round-1 note: `DAILY_SPEND_CAP_CENTS` is not set in the box
     compose; the code default (`guards.DEFAULT_SPEND_CAP_CENTS`, 33) applies.
  No other test's expected result changes.
- **Split after the fix rounds ran out (2026-12-03, step 9).** Tester round 3 FAILed only on page
  wording about grounding and sources (`work/reports/EAR-61-test.md`, "Round 3"). The traffic and
  weather segment, which is on by default, and the model-written open and sign-off are not grounded.
  Everything else in this task passed the tester in every round. The accurate trust and sources
  wording becomes **EAR-61b** (blocked, for Peter to groom). EAR-61's reduced scope is the same pages
  with the untrue sentences **removed, not reworded**. This split edit does exactly these, and nothing
  else:
  1. `index.html`: drop the clause "every name and number checked against its sources" from the meta
     `description` (end the sentence at "outlets you can trust."), and remove the whole "Checked
     before it is published." trust point.
  2. `how_it_works.html` ~19: remove the clause "whose every name and number is checked against its
     sources" from the opening paragraph, keeping the rest of the sentence grammatical.
  3. `how_it_works.html` ~125: remove "and nothing is fetched beyond what the feed itself carries".
  4. `how_it_works.html` ~137–139 ("Script, then check it."): remove the "Every name and number ..."
     sentence and "a segment that fails twice is dropped". The stage keeps only its sentences that
     are true on every path (the one model call, and the backfill sentence if it stands alone).
  5. No new claim, sentence or test. `tests/test_public_site_claims.py` must pass unchanged,
     including `test_no_page_says_every_name_and_number_is_checked_while_the_local_segment_is_on`.
     No other test's expected result changes. If a test asserts on removed text, stop and report it;
     do not edit the test.
  The trust section on `/` keeps its other points (allowlist, no laundering, show-notes links, AI
  disclosure). Spec's "Why you can trust it" grounding bullet is deferred to EAR-61b.
- **Split edit, second part (2026-12-03, review round 2; see `work/reports/EAR-61-review.md` "Round 2").**
  The reviewer found three more claims of the same kind that the split moves to EAR-61b. Remove them,
  deleting words only, and nothing else:
  1. `how_it_works.html` ~137: delete "One model call writes the episode." and the word "second" in
     the judge sentence, so the stage reads "A smaller model then scores the draft on voice,
     transitions and repetition."
  2. `how_it_works.html` ~137–138: delete ", and a weak draft gets one rewrite" (or the equivalent
     clause), ending the judge sentence at "repetition."
  3. `how_it_works.html` ~6: delete "a grounded script, " from the meta/og description; ~57: the
     diagram label "grounded segments" becomes "segments".
  Same rules as the first split edit: no new words, no test edits, stop and report if a test asserts
  on removed text.
