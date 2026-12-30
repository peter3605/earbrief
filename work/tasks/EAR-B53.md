# EAR-B53: iPhone: sign-in and sign-up

Story: https://app.notion.com/p/440074d920fe8140aba5f08a011c143f
Depends on: EAR-B52 (done)

## Goal
Sign-in and the two sign-up steps match the drawings, Apple's own button is used, "I have a link" opens the paste field, and an account with no invite gets a clear screen.

## Context to read
- `docs/specs/ios-app.md`, "Sign-in and sign-up (EAR-B53)": the contract. Also "Sign-in (B27a)", "Onboarding" under B27b, "The redesign's shell", "Your mix and Settings".
- `docs/decisions/0042-iphone-sign-in-and-sign-up.md`; also 0017, 0018, 0020, 0031, 0041. `docs/specs/api.md`: `onboarding/about`, `onboarding/first-episode`, `/topics`, the sign-in routes.
- `docs/design/redesign/screens/AppSignIn.png`, `AppPickTopics.png`, `AppPickApp.png` and the `.dc.html` of the same names for sizes. Match, do not copy code.
- App: `ios/Earbrief/Views/{SignInView,OnboardingView,TopicList,MixParts,SettingsScreens,Theme}.swift`, `App/RootView.swift`, `Auth/{AuthModel,AppleSignIn}.swift`,
  `Models/{OnboardingModel,TopicsModel,SubscribeLinks,MakingModel,FirstEpisodeModel,SettingsModels}.swift`, `Sample/`, `ios/README.md`.

## What to build
1. **Sign-in** and the **no-invite** screen, with the state for them in `AuthModel`, and the no-listener screen.
2. **`OnboardingModel`**: steps topics, app, connect; the replies and going back as the spec says. The OPML part and the about step leave it (keep the file checks B52 shares).
3. **Step 1, step 2 and the connect screen.** Reuse B52's zone list (choosing only, no save), rows, buttons and chips where they fit. The zone list is B52's filtered one (`OnboardingModel.zones` is unfiltered today; use the shared list instead). Fields use the shared `BoxedField` (`MixParts.swift`).
   Any `Form` or `List` left in these screens takes `.themedRows()`. Delete `FirstEpisodeView`, and any of `OPMLFile`, `TopicList` or `FirstEpisodeModel` nothing else uses.
4. **Sample screens:** `sign-in`, `sign-in-link` (paste field open), `no-invite`, `pick-topics`, `pick-app`, `connect` (Overcast), and `no-listener`. Made-up addresses and links only.
5. **Pictures** in `docs/screens/EAR-B53/` with `scripts/ios-screens.sh`, one pair a call and `SHOT_SECONDS=8` (a cold start can catch a spinner): `ready:` each screen above. Look at each beside its drawing in light, dark and the largest text, on the SE too, and
   fix what differs before you report.

Tests that pin the old steps, the old wording or the first-episode screen may change to the new behaviour; name each in the report. No other test is weakened or removed.

## Out of scope
Universal links, the web pages, the server, EAR-B50b, Today's making screen, remembering a podcast app, new packages.

## Done when
- [ ] The three screens match their drawings, apart from what decision 0042 names; pictures exist for every sample screen, on three phones, in light, dark and the largest text.
- [ ] Apple's own button (`SignInWithAppleButton`) is used, and its nonce flow is unchanged and still tested.
- [ ] "I have a link" opens the paste field and moves focus to it; asking for a link opens it too, with the sentence; tests on the model or a pure state.
- [ ] `not_invited` from Apple shows the no-invite screen, with ways to the email field and the waitlist; an email with no invite shows nothing different from one with an invite; a signed-in account with no listener gets its own clear screen. Tested.
- [ ] Step 1's button reads as the spec says for 0, 1 and several topics, is disabled at 0, and saves once; topics come from the API in its order. Tested.
- [ ] Step 2 sends `want`, an empty `dont_want`, no `opml` and the chosen zone, once however often it is tapped; every reply in the spec is tested, a late reply after the login ended included. `GMT` is not in sign-up's zone list. Tested.
- [ ] In this app goes to Today; each other choice reaches the connect screen with its own link; "Another app" copies it; a null `feed_url` says so. Tested.
- [ ] VoiceOver labels, selected traits, announcements; targets at least 44 points; everything reachable at the largest text on the SE, with the keyboard up too.
- [ ] No delivery time, "feed", "RSS" or "rule" in any text. The private link is never logged or kept after the screen (EI-8).
- [ ] `ios/README.md` updated. The full `scripts/ios-test.sh` run ends `== ios checks passed`. Quote the real last line.

## After merge (Peter)
Apple's sheet, an emailed link, an uninvited Apple ID and each podcast app on a real phone: `docs/checklists/after-merge.md`.

## Paid calls
none

## Invariants
- EI-4: a reply that lands after the login ended changes nothing and shows no link.
- EI-8: the emailed link, the private link, the typed words and the email address are never logged.
- EI-11: with the feed off, sign-up still finishes and the app still plays.
