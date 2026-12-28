# Earbrief loop plan: safe mornings and the redesign (runs 13 to 15)

Written 2026-12-24 for Peter. Part 1 is a one-time setup by a plain Claude Code session. Parts 2 to 4 are what the loop builds from. If the board and this file differ later, the board wins.

## Part 1: setup (plain session in `~/Repos/earbrief-loop`, not the orchestrator)

Peter asked for these steps, including the merge in step 2 and the commit and push in step 6. Build nothing. If any check fails, stop and tell him.

1. **Check.** You are on `loop/public`, the tree is clean, and no loop session is running. Run `git fetch origin`. Report the state of the open `loop/public` pull request and its checks, once, without watching them.
2. **Bring in main.** Merge `origin/main` into `loop/public`. If there is a conflict you cannot settle from the two commits' own words, abort and tell Peter. Decision number 0025 was used on both sides: renumber the loop's `setup-uv` decision to the next free number and fix the links to it.
3. **Add the design.** Copy the `.dc.html` files, `README.md` and `screens/` from this kit to `docs/design/redesign/`, flat, and this file to `docs/design/redesign/loop-plan.md`. Commit no zip and no `.DS_Store`.
4. **Create the stories.** Create one Launch Control story for each entry in Part 3, in the format of the existing EAR stories, under the Earbrief project. Use the next free EAR ids and Seq numbers, in the order given. Set the dependencies, tick "Agent can do this", and set Gating to Self-serve. Check first that none of them exists already.
5. **Write the plan.** In `work/PLAN.md` add phases I, J and K (runs 13, 14 and 15) with a table each, and a dated paragraph for each run that holds the approvals and rules from Part 2 and the stop from Part 4. Phases J and K start as `not started: waits for Peter`. Snapshot the stories into `work/stories.md`. Put a short "Now" in `work/STATE.md`.
6. **Commit and push** to `loop/public`: `Loop: plan runs 13 to 15, safe mornings and the redesign`. Merge nothing to `main`.
7. **Report** the story ids, any choice you made, and the command that starts run 13.

## Part 2: approvals and rules

**Peter approves these by running this plan. The loop does not reopen them.**

- Self-host Schibsted Grotesk (SIL Open Font License) as woff2 in `web/static`, and bundle it in the iOS app, with its licence file. If downloading it is refused, log it under Needs Peter and carry on with the system font behind the same token, so the font can drop in later.
- Replace decision 0009 with a new decision for the redesign. Still no CSS framework, no JavaScript build step and no third-party requests at run time.
- Change tests that pin old page wording, layout or colours to pin the new ones. Tests of isolation, credentials, claims, contrast, page weight and structure keep their strength.
- Rename pages and redirect the old addresses, as the stories say.

**Rules for every page and screen**

- The `.dc.html` files and `screens/*.png` are references. Match their layout, colour, type and wording. Do not copy their code.
- They show light mode at one size. Derive dark mode from the same tokens. Web pages must work at 375 and 1280 pixels wide.
- Keyboard use, visible focus, reduced motion, 44-pixel targets and no sideways scroll.
- Every form still works without JavaScript.
- **Looking is part of done.** Tests cannot judge this work. For each page story, after the tester passes, the orchestrator renders the pages with `scripts/render-pages.py` and takes screenshots at 375 and 1280, light and dark. Use a local browser or headless Chrome's `--screenshot`, with no new dependency. For iOS use `xcrun simctl io booted screenshot`. Compare each with its file in `screens/`, list the differences in the review report, and send visible ones back as a fix round. Save the final shots in `docs/screens/<story id>/`. If no screenshot can be taken, do not mark the story done.
- The text on public pages must be true of the code. "Checked" is claimed for news stories only.
- Listeners never see the words "feed", "RSS" or "rule". Say "podcast app" and "your mix".

## Part 3: stories

### Phase I, run 13: safe mornings, then the first page

**I1. One listener's crash never costs another their episode** (S)
Done when: in the morning run, an unexpected exception while building one listener rolls back that listener, writes a `pipeline_runs` row with outcome `error` and the tokens and characters already spent, logs the exception type only, and every other listener still builds; this holds when the primary fails too; if the primary fails before the shared stories exist, the next listener builds them as today; exit status and the first-failure line are unchanged; tests cover listener 2 of 4 raising `RuntimeError` at `LISTENER_CONCURRENCY` 1 and 2, and the primary raising.
Notes: `_Morning.run_one` in `run.py` re-raises when `self.plan is None`, which cancels the others in `run_concurrently`. ffmpeg failures in publish are plain `RuntimeError`. The hourly tick already contains this for everyone but the primary. Decide what a lost database connection does, and record it. `jobs._account_for_failed_run` is the pattern for spend.

**I2. Share the spend cap fairly** (S, after I1)
Done when: after the primary, listeners build in order of who has gone longest without a published episode, then a stable rotation keyed on the date; the same date always gives the same order; reruns stay idempotent; a test with a cap that fits half the listeners shows everyone gets an episode within two days.
Notes: today the order is listener id, so the newest always lose. Touches EI-6 and EI-11.

**I3. Prune the voice cache, and clear it on account deletion** (S)
Done when: files in `AUDIO_DIR/cache` unused for 7 days are removed by the existing best-effort cleanup; a file needed by a `scripted` or `rendered` episode is never removed; deleting an account removes its voiced segments from the cache unless another listener's segment uses the same key; a second run removes nothing; the privacy page's wording matches; tests cover each.
Notes: `docs/specs/audio-cleanup.md` lists this as not covered. The web container mounts audio read-only, so deletion goes through `audio_deletions`. Cache keys come from text, voice, settings and model, and must be worked out before the segments are deleted.

**I4. New look: tokens, type and shared parts** (M)
Done when: `base.html` and `earbrief.css` carry the redesign's colours, type scale, buttons, fields, switches and header and footer in light and dark; there is one colour per section with a neutral fallback; every text and background pair passes the contrast test, section colours included; every existing page still renders and is readable; the new decision and `docs/specs/web-layout.md` are written.

**I5. Give each story a section** (S)
Done when: a story segment's section is worked out by code from `config/sections.yaml`, in the web player context and as an optional `section` in `/api/v1` episode detail; the `/api/v1/episodes` list has each story's section and length as an optional field; an episode without one gives null; another listener's data never appears; `docs/api/openapi.json` is regenerated and the iOS tests still pass.
Notes: use the item the listener actually heard (`segments.item_id`), as `why.py` does.

**I6. Rebuild the home page** (M, after I4 and I5)
Done when: `/` matches `Main.dc.html`; the sample's running order is the hero with row heights set by story length, and drives the real `<audio>`; the waitlist form and the sign-in-off state both work; the page reads no database, makes no outside request and stays inside the page-weight test; every claim has its claims test.
Notes: `sample/episode.json` has no sections. Add them by hand to the file and to `sample.py`'s format. The sample itself still needs replacing by Peter: two of its six stories are Formula 1, which nobody can pick.

### Phase J, run 14: the rest of the web, and the plan for shared stories

**J1. Sign-up in two steps** (M)
Done when: step 1 is topics and free text, as in `Topics.dc.html`, with the episode preview filling as topics are picked; step 2 is choosing a podcast app, with the private link's warning; the time zone is detected and can be changed; both steps work without JavaScript; the first-episode progress still shows; the iOS onboarding calls still work.
Notes: OPML import moves to Your mix. Keep the server functions that the API shares.

**J2. Today** (M, after J1)
Done when: `/account` matches `Today.dc.html`: one large player, a scrubber divided by story, one More like this / Less like this pair for the story playing, and sources inside the open story; ratings use the existing route and values; an episode with no sections, no reasons, or none published yet each reads well; dates are written as days, never ISO.

**J3. Your mix** (M, after J2)
Done when: `/account/mix` holds topics, the listener's own words with switches, OPML import and the time zone; `/account/topics` and `/account/rules` redirect to it; every form keeps its credential and origin checks.
Notes: the design draws this screen only for iPhone (`AppMix`). Adapt it to the web.

**J4. The remaining pages** (M, after J3)
Done when: waitlist, sign-in and its notices, how it works, privacy, terms, feedback, `/listen`, podcast app, and delete account all use the new system, with their meaning unchanged; admin pages stay readable; axe-core reports nothing on any page in light or dark.
Notes: stop the last word of the home page intro wrapping onto its own line at 1280 (Peter, 2026-12-25).

**J5. Plan shared stories (document only)** (S)
Done when: `docs/specs/shared-segments.md` and a decision record, marked proposed, cover: shared story text and audio and their keys; the personal open, sign-off and order; what happens to style notes, comparing selection only, two or three set versions, and full personal writing for the primary; isolation of forwarded newsletters and `primary_only` sources (EI-4); grounding, the judge, caps and deletion; cost and run time at 10, 50, 100 and 500 listeners with every estimate labelled; a rollout behind a setting that is off by default; and the questions only Peter can answer. No code and no paid calls. `docs/DESIGN.md` is not edited.

### Phase K, run 15: the iPhone app

Read `docs/specs/ios-app.md`, `docs/specs/listen-events.md` and decisions 0017, 0018 and 0020. Keep the API client, auth, download store, listen queue and tracker. iOS 17, no packages. Every story checks VoiceOver labels, the largest accessibility text size, dark mode, and a small and a large iPhone.

**K1. Theme, three tabs and a player that keeps playing** (M)
Done when: one theme file holds colours, type that follows Dynamic Type, spacing and section colours; the tabs are Today, Earlier and Your mix; one player lives above the tabs, playback carries on when the player closes or the tab changes, and a mini player sits above the tab bar; listening events stay correct, with the spec and tests updated for when a session now ends.
Notes: today `HomeView` calls `services.closeCurrent()` when the player is popped.

**K2. Today and Earlier** (M, after K1)
Done when: they match `AppToday`, `AppMaking`, `AppOffline`, `AppMissed` and `AppEarlier`; the older-episode panel shows only when one is downloaded; replies without sections still load.

**K3. Now playing, and sources and why** (M, after K1)
Done when: they match `AppPlaying` and `AppWhy`; the scrubber is divided by story; there is one rating pair; lock-screen controls and downloads still work.

**K4. Your mix and Settings** (M, after K1)
Done when: they match `AppMix` and `AppSettings`; topics save as they change and a failed save says so and restores the choice; sign out, delete account and Apple linking still work.

**K5. Sign-in and sign-up** (S, after K4)
Done when: they match `AppSignIn`, `AppPickTopics` and `AppPickApp`; Apple's own button is used; "I have a link" opens the paste field; an account with no invite gets a clear screen.

## Part 4: the stops

- **Run 13 builds Phase I only, then stops.** Peter looks at the home page before the look spreads.
- **Run 14 builds Phase J only, then stops.**
- **Run 15 builds Phase K only.** It can follow run 14 without waiting for a merge, because it all lives on `loop/public`.
- Each run's summary says where to cut the merge. I1 to I3 change the morning run, so suggest merging them as a piece of their own, after 07:00 ET, and list what the next morning's log should show.
