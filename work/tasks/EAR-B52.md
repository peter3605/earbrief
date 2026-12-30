# EAR-B52: iPhone: Your mix and Settings

Story: https://app.notion.com/p/440074d920fe817c8a7ae77284822030
Depends on: EAR-B49 (done, 913c315)

## Goal
The Your mix tab and Settings match the drawings. Topics save as they are tapped, a failed save says so and puts the choice back, and sign out, delete account and Apple linking still work.

## Context to read
- `docs/specs/ios-app.md`, "Your mix and Settings (EAR-B52)": the contract. Also "The redesign's shell", "Sign-in (B27a)" and "Home" under B27b.
- `docs/decisions/0041-iphone-your-mix-and-settings.md`; also 0035, 0037, 0038.
- `docs/specs/api.md`: the rows for `/rules`, `/me/time-zone`, `/me/shows`. `docs/specs/your-mix.md` "Importing shows after sign-up"; `docs/specs/delivery-words.md`.
- `docs/design/redesign/screens/AppMix.png`, `AppSettings.png` and the `.dc.html` of the same names for sizes. Match, do not copy code.
- App: `ios/Earbrief/Views/{YourMixView,TopicList,RulesView,SettingsView,HomeView,TodayView,EpisodesView,Theme,OnboardingView}.swift`, `Models/{TopicsModel,RulesModel,FeedLinkModel,SubscribeLinks,OnboardingModel}.swift`,
  `Auth/AuthModel.swift`, `API/`, `Sample/`, `ios/README.md`. Server: `src/earbrief/web/api.py`; `web/app.py` `account_mix_shows` and `account_time_zone_save`; `preferences.Rule.plain`.

## What to build
1. **Server.** The two routes, and `plain()` in `GET /rules`. Regenerate `docs/api/openapi.json`. No migration. `POST /me/shows` holds no transaction during the model call; reuse the web route's test approach for that.
2. **Client.** `setTimeZone` and `importShows` in `EarbriefAPI`, the client, the fakes and the schema test.
3. **`TopicsModel`** autosave as the spec says, apart from sign-up's explicit save. Test it with a fake whose replies you release by hand.
4. **The two screens and the pushed ones** as the spec says. Chip layout, row and switch styles are shared views; colours only in Theme.swift. Put the file checks of `OnboardingModel` where both can use them.
5. **Tidy.** Comments that say "Topics tab" or "until EAR-B52 draws it". The old `TopicsView` and `RulesView` go. Sign-up must look and work as before.
6. **Sample screens.** `settings`, `time-zone`, `another-app` (before a link is made), `import` and `apple`, plus one scenario or screen that shows a failed topic save. Sample rules include a switched-off one and an unparsed one. No real address or link in sample data.
7. Pictures in `docs/screens/EAR-B52/` with `scripts/ios-screens.sh`, one or two pairs a call: `ready:mix`, the failed save, and each new screen. Look at each beside its drawing, in light, dark and the largest text, and fix what differs before you report.

Tests that pin old wording, the Save button, the old lists or `describe()` in the API may change to the new behaviour; name each in the report. No other test is weakened or removed.

## Out of scope
Sign-in and sign-up screens (B53), clearing or deleting a thing said, remembering a podcast app, the web pages, the worker, EAR-B50b, new packages.

## Done when
- [ ] Topics: one tap one save; taps during a save send only the last choice afterwards; a failure restores the confirmed choice and says so; the last topic cannot go off; a late load never overwrites a tap; nothing is sent after sign-out. By tests.
- [ ] Words: each reply's sentence, a failed Add keeping the text, a failed switch going back, an unparsed one, a sign-up one with none, and nothing said, by tests.
- [ ] Topics failing to load leaves the words usable and the other way round, by tests.
- [ ] Time zone: saved for this listener only, a bad name writes nothing, no bearer is 401; the app updates the row on success and keeps the old value on failure, by tests.
- [ ] Import: every reply in the spec, the limit kept on a refusal, no transaction open during the model call, not started is 404, by tests; the app's sentences by tests.
- [ ] `GET /rules` gives `plain()` text; `docs/api/openapi.json` is current; the app's schema test covers the new routes.
- [ ] Sign out, delete account (typed "delete", busy, admin) and Apple linking (success, conflict, cancel) pass their existing tests, and a message from one screen does not show on the next.
- [ ] A 404 from a new route does not sign the listener out, by a test.
- [ ] No text on these screens says "feed", "RSS", "rule", "preferences", or a delivery time of the app's own, by a test over the strings where practical.
- [ ] No log line has the private link, typed words, OPML or show titles.
- [ ] VoiceOver labels, traits, values and announcements as the spec says; targets at least 44 points; everything reachable at the largest text on the SE.
- [ ] Pictures exist for every pair in item 7.
- [ ] `ios/README.md` updated for the new sample names.
- [ ] `scripts/ios-test.sh` ends with `== ios checks passed`; `scripts/test.sh` on the API, account, mix and onboarding tests ends with `== all checks passed`.

## After merge (Peter)
A real import, a real Apple link, sign out and delete on a phone: `docs/checklists/after-merge.md`.

## Paid calls
none

## Invariants
- EI-4: both new routes act only on the bearer's own listener. A reply that lands after the login ended changes nothing.
- EI-8: no logging of the private link, words, OPML or titles.
- EI-11: with no model client the import answers `unavailable`; with the feed off "Podcast app" says so and nothing else breaks.

## Changes

### Fix round 1 of 2 (2026-12-30, from the orchestrator's look at the pictures)
The failing audio test is settled: the Mac itself cannot play sound (`work/BLOCKED.md`, first entry). Do not change, skip or investigate it, and do not restart
anything. For this task the iPhone item of "Done when" now reads: the full `scripts/ios-test.sh` run has no failure except
`TesterB49Tests.testTheRealEngineHonoursASeekMadeRightAfterLoading`. Reports name that failure and quote the real last line; they do not say the suite passed.

Fix, comparing with `docs/design/redesign/screens/` again:
1. Placeholder text in fields ("Less celebrity news", "Search") is much paler than the drawing's grey. Use a text role that reads at 4.5:1 or better on the
   field, in light and dark.
2. The disabled "Add" is nearly unreadable, worst in dark (muddy brown). Give disabled buttons a legible look in both modes; keep the disabled trait.
3. Sample words must be sentences `Rule.plain()` can produce: for example "More harbours", "No celebrity news". Check every sample rule against `Rule.plain()`.
4. The time-zone list opens at Africa/Abidjan with the chosen zone out of sight. Show the chosen zone first, above the full list, still marked selected
   (or scroll to it); searching still finds everything.
5. Apple's button in Settings is black on navy in dark. Use Apple's white style in dark, black in light.
6. No picture shows the not-linked Apple row the drawing has. Make the `ready` sample not linked, as drawn, and keep a linked sample (scenario or screen) with
   its own 17e light and dark pictures.

Retake only the pictures these change, look at them, and test what can be tested (3, 4 and 6, and contrast for 1 and 2 where the theme tests already do it).

### Fix round 2 of 2 (2026-12-30, from `work/reports/EAR-B52-test.md`)
The last round: keep to these, and change nothing else.
1. Both text fields ("Say what you want to change" and "Search time zones") take a tap anywhere in their drawn box, 44 points high or more, and move the focus there. The tester's
   `testTheTextFieldsAreBigEnoughToTouch` must pass unchanged, and add a check that would catch the search field too (a hit test 13 points below its centre, for example). Put the field in one
   shared view, because EAR-B53 needs the same.
2. Words typed while Add is working are not lost when it succeeds: clear the field only if it still holds what was sent.
3. A topic save or an import that lands after the login ended is not announced (EI-4).
The look must not change; retake a picture only if it does.

### Fix round 3 (2026-12-30, allowed by Peter: `work/BLOCKED.md`)
From `work/reports/EAR-B52-review.md`. Keep to these five points.
1. **Late replies (the blocker).** `RulesModel` and `TimeZoneModel` take `isLive` as `ImportModel` does, from `auth.liveLogin()`, captured once when the model is made. After each await, on
   success and on failure, a model that is not live returns with no message, announcement, draft change, switch change, reload or refresh (`save` returns false). That includes `RulesModel.load()` and
   the reload after an Add. Extend `testRepliesAfterTheLoginEndedSayNothing` (or add siblings) to Add, the switch, the load and the zone save, each on success and on failure, with the login ending while the request is out.
2. **A saved zone shows even if reading `me` fails.** The PUT's reply carries `time_zone` and `delivery`: put them into the signed-in `Me` (and its saved copy) for the login that asked, and no other. No refresh is needed then. Test it with
   `me()` failing.
3. **Only zones the server takes.** The list is `UTC` plus the phone's names that match the server's rule (`src/earbrief/listeners.py`, `_AREA_CITY` and `_zone_names`: whole-name match, not `Etc/` or `US/`), plus the saved one. Test: `GMT` absent, `UTC` and
   `America/New_York` present, a saved odd one kept.
4. **Email spacing.** Settings row values use a role with ordinary (not tabular) digits, 16 semibold as drawn. Retake `ready:settings`.
5. **Peter's request: the "Change your mix" row on Making** (`TodayView.swift`). In dark mode it is the tab bar's colour. Fill it with `Theme.text` and write on it with `Theme.background`: light mode stays exactly as it is (ink with white), and in dark
   mode the row turns pale with dark words. Name the pair in Theme.swift, add its contrast to the theme tests, and a test that in dark mode the fill differs from the player and tab bar colours. Retake the Making pictures into `docs/screens/EAR-B52/`
   (find the pair in `docs/screens/EAR-B50/`), and look at them.

If the sound test now passes on this Mac, say so; if not, the amended "Done when" of round 1 still holds.

**After the round 3 test:** its one failure was a picture (`ready-settings-se-light.png` caught a spinner during a cold start). The orchestrator retook all nine `ready:settings` pictures with
`SHOT_SECONDS=8` and looked at the SE light and Pro Max largest ones: right. No code changed after the tester's run. Sign-up's unfiltered zone list goes to EAR-B53.
