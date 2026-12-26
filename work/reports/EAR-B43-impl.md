# EAR-B43 implementation report
Status: DONE
Summary: `/` rebuilt to the five blocks, the sample's running order as the hero driving the one `<audio>`. Sections and short titles added to the sample data, OG image redrawn, `index_off` rendered.
Files changed:
- web/sample.py, sample/episode.json (changed): section, short_title, lengths, duration words; bad field is a neutral row; install says to add the two fields by hand
- templates/index.html (rewritten), _footer.html, _og.html, earbrief.css (old home-only rules removed), og svg/png (changed)
- scripts/render-pages.py, README.md, tests/durations.json (changed); tests/test_home_page.py (new)
Done when:
- five blocks, wording, one h1, no style; six rows, total, classes; audio/no-script; switches; sign-in off; broken samples; 1.3px/s: tests/test_home_page.py
- each claim: test_public_site_claims.py `test_premise_*` (outlets, grounding, repeats, article links, wish, rating, apps, free) plus the existing grounding-drop and AI premise tests
- form posting: test_waitlist.py inline home form; weight, no outside request: test_public_site.py; contrast (row heard is on-closing/closing), OG: existing tests
- script exercised in headless Chrome over DevTools (rendered pages served locally, ranged): row click before metadata, pause, resume, seek moves the mark, ended clears it, refused play() and missing file restore native controls; 375 and 1280, light and dark: no sideways scroll; focus ring on a control in each block (light); no-script screenshot. Only sub-44px hit is the email field's text label
- reduced motion: the existing global rule turns off the button and switch transitions; the home CSS adds none
Tests: scripts/test.sh in five narrowed runs, 441 passed, 0 skipped, 0 failed; each ended `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed:
- test_public_site: `<h1>earbrief</h1>` -> `<h1>A few minutes of news, made for you each morning</h1>`; og:site_name `earbrief` -> `Earbrief`
- test_web home: every `chapter.title` in page -> rows equal each story's short_title or title, in order
- test_public_site_claims scoping, `/` only: regexes `names? and numbers? in each news story|...`, `story's source articles|that story's sources`, `dropped` -> `every news story is checked before you hear it`, `names and numbers must match the source`, `code compares ... headlines and summaries it came from. a story that fails is dropped.` (/how-it-works unchanged)
- test_web_layout / _probes: `index_off` added to INDEXABLE, expected pages and EXPECTED_STATUS (200)
Deviations from the brief:
- sample.load() now returns None, with a warning, on unreadable JSON (was an exception): EI-11
- h1 says "A few minutes", as the spec does, not the reference's "Six minutes"
- rows' times are not tabular (tabular figures drew "1 : 00")
For the orchestrator to weigh (claims, all shipped as the spec words them):
- "headlines and summaries it came from" are the model-normalised ones; a typed wish is parsed by a model and can yield no setting; the three app links are unverified on a device (onboarding says so)
Questions for the orchestrator: none
## Fix round 1
1. NaN and infinite `duration_s` / `start_s` make the sample unreadable (`_finite` in web/sample.py); the tester's four cases pass unchanged.
2. A chapter title that is null or not text makes the file unreadable: test_a_title_that_is_not_text_makes_the_sample_unreadable.
3. `.page--home` is a flex column and `.home__closing` takes the spare height, contents at the bottom: test_the_closing_block_takes_a_tall_windows_spare_height. Headless Chrome at 1280x3000 and 375x5000 (in an iframe), light and dark: closing block and footer joined.
4. test_premise_only_outlets_chosen_by_hand_are_read now asserts the email source is the only one with no URL, that a newsletter-only story is not another listener's candidate (test_private_items), and that `email_in.store` gives the item to the primary. Page wording unchanged.
Tests: four narrowed runs, 95 + 97 + 160 + 101 = 453 passed (home/claims/sample; layout + public; web/legal/shards; waitlist/sections), 0 skipped, 0 failed; each ended `== all checks passed`
Migrations: none. Paid calls: none. Tests whose expected result changed: none (assertions only added).
## Fix round 2
1. Rating claim test calls the real `run.profile_update_best_effort` (fake engine, recorded `profile.update`, two listeners) and test_profile's daily-run order test; it failed `[] == [1, 2]` with the call removed (then restored).
2. `mark()` also asks `!audio.error`, and the error listener calls it (test_home_page). Headless Chrome, connection cut mid-play: all six `aria-pressed="false"`. The old script passed that too (Chrome pauses on the error), so it did not reproduce; with a simulated error leaving `paused` false, the old script kept row 2 marked and the new one clears it.
3. docs/screens/EAR-B43/playing-{1280,375}-{light,dark}.png, second row being heard, no sideways scroll.
Tests: two narrowed runs, 111 + 97 = 208 passed; last line of each `== all checks passed`. Migrations, paid calls: none. Tests whose expected result changed: none (rating test strengthened: source search replaced by real calls).
