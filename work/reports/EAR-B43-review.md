# EAR-B43 review report

Verdict: PASS (round 2; both should-fix items resolved, see the end)
Summary: `/` is the spec's five blocks with the sample's running order as the hero, driving one `<audio>`. The route is unchanged and still
reads only the sample loaded at startup and config. Bad sample data falls back cleanly. All four fix-round items are in. No blocker, two should-fix.
My run: `scripts/test.sh` on test_home_page, test_public_site_claims, test_public_site: 106 passed, `== all checks passed`. I did not drive a browser.

Findings:
- [Should fix, FIXED in round 2] tests/test_public_site_claims.py (`test_premise_a_rating_changes_the_next_episode`): it searched source text
  and would have passed with `profile.update(...)` deleted from `run.profile_update_best_effort`.
- [Should fix, FIXED in round 2] src/earbrief/web/templates/index.html, the audio `error` listener: it never cleared the row mark.
- [Note] tests/test_public_site_claims.py:499: the typed-wish premise starts from an already parsed rule; parsing is covered in test_preferences.py.
- [Note] tests/test_home_page.py: the script and tall-window tests match text only. Behaviour rests on the implementer's and tester's Chrome runs.
- [Note] src/earbrief/web/sample.py:12: the docstring still says the page lists the chapters "under the player"; they are now the story rows.

Visible differences from screens/Main.png (index, 1280 light; positions estimated from the scaled pictures):
- Required by the spec: h1 "A few minutes ... each morning" (not "Six minutes ... every morning"); an "Already invited? Sign in" line under the
  form; an "Examples. Flipping one here changes nothing." line, which makes the switch card taller.
- Lengths are in the page's proportional figures, so 1:14 is narrower than 1:00; the reference uses fixed-width figures (reported by the implementer).
- The hero's h1 starts about 40px higher and its player about 20px higher; the hero is about 30px shorter in all.
- "Tell it what to change, / in your own words" breaks after the comma; the reference breaks after "in".
- Footer links are separated by middle dots; the reference has spaces only. The dots are in the shared footer from before this story.
- The large ink area above "Plays in Apple Podcasts" comes from the 3400px-tall capture window: the spare height goes to the closing block, as
  fix 3 asked. The 1280 pictures therefore cannot show that block's normal height.
- No reference picture exists for 375, dark or sign-in off. Those are consistent: one column at 375, nav on one line, no form or sign-in link when
  off; with it off the closing heading fits one line at 1280. Round 2 added pictures of a row being heard.

Invariants checked: EI-1, EI-2 (no rule or threshold touched; claims scoped to news stories), EI-3, EI-4, EI-5, EI-8, EI-9, EI-10 (no migration),
EI-11 (sample and sections failures give no sample or neutral rows): all hold
For the orchestrator: docs/checklists/after-merge.md has no EAR-B43 entry yet (real phone, Lighthouse, shared-link picture); the brief leaves it to
you. The headline and forwarded-newsletter questions are already in work/BLOCKED.md.
## Round 2 (delta only: fix round 2)
My run: `scripts/test.sh` on test_home_page, test_public_site_claims, test_public_site, test_profile: 130 passed, `== all checks passed`.
- Rating claim: resolved. The test calls the real function, expects updates for listeners [1, 2], and reuses test_profile's run-order test.
- Audio error: resolved. `mark()` also requires `!audio.error`, and the error listener calls it before disabling the rows. Read from the code; I
  drove no browser. The tester's Chrome run says my case did not reproduce there (Chrome pauses itself); a simulated error shows the fix works.
- Nothing new broke that I found; run.py and test_profile.py are unchanged. I looked at two of the four new pictures (1280 dark, 375 light): fine.
- [Note] index.html:135: "leaves paused false" is the HTML spec's reading, not what Chrome did. Harmless; no action.
