# EAR-B27b: iOS app part 2: onboarding, topics, rules, episode list, feed link

Story: https://www.notion.so/429074d920fe811dbe41e1b9887522c1 (EAR-B27, part 2 of 2)
Depends on: EAR-B27a (done, 31cece1)

## Goal
A listener who signs in to the app can finish onboarding as on the web (topics, own words with an
optional OPML file and a time zone, subscribe or listen here, first-episode state), and afterwards
see their episodes and edit topics and rules. With this the app does everything EAR-B27 asks for
except signing and TestFlight, which are Peter's.

## Context to read
- `docs/specs/ios-app.md`, "B27b: onboarding, topics, rules, episode list, feed link": **the
  contract**, including "Carried from B27a's review". The earlier sections describe what exists.
- `ios/`: the B27a code. Follow its patterns: `EarbriefAPI`, the fake in
  `ios/EarbriefTests/TestSupport.swift`, `AuthModel`, the error-sentence table, `RootView`.
- `docs/api/openapi.json` and `docs/specs/api.md` ("Routes, B26b", "Onboarding service and routes,
  B26c"): every reply and error code the screens handle.
- `src/earbrief/onboarding.py` `app_links` and `tests/test_onboarding.py`
  `test_app_links_use_the_specified_formats`: the link formats and vectors to copy.
- `src/earbrief/jobs.py` `MESSAGES`, `LIVE_STATES`: the first-episode states.
- The `build-governor:heavy-build` skill.

## What to build
- `OnboardingModel`, `FirstEpisodeModel`, `EpisodesModel`, `TopicsModel`, `RulesModel`, a
  feed-link part of settings, `SubscribeLinks`, and their views, as the spec says. `RootView` shows
  onboarding in place of B27a's placeholder, and the home `TabView` gains Episodes, Topics and
  Rules.
- `AuthModel.refresh()` (re-reads `me()`; add it if B27a has no equivalent) so finishing
  onboarding, or a 409 `already_started`, moves to home.
- The Apple-cancel fix from the spec.
- `ios/README.md` and the README's iOS subsection: one line each on what the app now does.

## Out of scope
- New API client methods or any server change. If a screen seems to need one, stop and report.
- Opening an episode, playing audio, listening events (B28); sources and reasons (B30).
- A registered URL scheme or universal links. Signing, TestFlight, icons.
- Any Swift package or other dependency.

## Done when
- [ ] `OnboardingModel` is tested against the fake API:
      - it starts at `.topics` with the server's `chosen` ticks, and "Next" with none ticked is
        not possible;
      - `PUT /topics` success goes to `.about`; 422 `no_topics` shows its sentence;
      - `onboardingAbout` is sent the typed text, the OPML text and the picked zone; 201 goes to
        `.subscribe` keeping `feed_url`, including null;
      - each about error in the spec gets its sentence, 409 `topics_needed` returns to `.topics`,
        and 409 `already_started` calls `refresh()`;
      - a non-UTF-8 OPML file and one over 1,000,000 bytes are rejected without a call.
- [ ] `SubscribeLinks.make` gives exactly the Python vectors for the same feed URL. Tested.
- [ ] `FirstEpisodeModel` is tested with an injected sleep and clock:
      - `queued`/`running` polls every 10 s, and stops when the state changes;
      - polling stops after 15 minutes and when the screen goes away (cancel);
      - `none`, `published` and `later` make one call only;
      - the message shown is the server's.
- [ ] `EpisodesModel`, `TopicsModel` and `RulesModel` are tested:
      - the empty episode list's sentence;
      - topics save and the `no_topics` sentence;
      - each `POST /rules` status and error sentence, and a reload after an add;
      - a rule toggle that fails reverts and shows the sentence.
- [ ] The feed link in Settings is tested: confirm, then the URL and links; 404 gives the feed-off
      sentence.
- [ ] `AppleSignIn.isCancel` is tested with `.canceled` and `.failed`, and a cancel shows no error.
- [ ] `RootView` routing for `started == false` now shows onboarding, and `started == true` shows
      the four tabs (tested through the model state it switches on, not UI tests).
- [ ] EI-8: no print, os_log, Logger, NSLog, debugPrint or dump in `ios/`; the feed URL is never
      logged. Checked by a grep in the test report.
- [ ] `scripts/ios-test.sh` ends `== ios checks passed`; `scripts/test.sh` ends
      `== all checks passed`; `git status` shows no generated files.
- [ ] README and `ios/README.md` updated.

## After merge (Peter)
Already in `docs/checklists/after-merge.md` under "EAR-B27: the iOS app": run on the phone,
TestFlight, and the subscribe links on a device.

## Paid calls
None. The about step calls a model on the server; the iOS tests use the fake API.

## Invariants
- EI-4: the app only reads and changes its own listener's data, through its own bearer token.
- EI-8: the feed URL is shown once and never logged; no typed text or OPML in any log.
- EI-11: a null `feed_url` (feed off) still finishes onboarding and points to the Episodes tab.

## Changes
- 2026-12-05, fix round 1 after review (PASS with should-fixes), spec updated to match:
  - `AuthModel.refresh()` returns its failure sentence, and the onboarding screens that call it
    (409 `already_started`, "Go to my episodes") show it. Tested with a refresh that fails.
  - A failed rule toggle finds the rule again by `preference_id` and `index` before reverting, so
    a reload during the call cannot revert the wrong rule or index out of range. Tested with a
    reload that inserts a group at index 0 while the PATCH is pending.
  - First-episode polling keeps going after a `transport` error (next tick, within 15 minutes) and
    stops on any other error. Tested.
