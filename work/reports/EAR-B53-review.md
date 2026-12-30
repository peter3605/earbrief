# EAR-B53 review report

Verdict: PASS
Summary: Sign-in, no-invite, no-listener, the two sign-up steps and the connect screen follow the spec and decision 0042. The state is in
`AuthModel` and `OnboardingModel`, the views are thin, and B52's parts are reused. No blocker; two small things to tidy.
I read the code, the tests and 12 of the 63 pictures, three of them beside their drawings. I did not rerun `scripts/ios-test.sh`: the 470 passes are the tester's.

Findings:
- [Should fix] ios/Earbrief/Sample/SampleApp.swift:97: `showSignedOut` calls `auth.start()` while `RootView`'s own `.task` (RootView.swift:53) does too. The later one ends
  in `endSession()`, which clears `isPasting` and `notInvited`, so `sign-in-link` and `no-invite` can show plain sign-in (the tester saw it for `sign-in-link`).
  Fix: let one place run the launch check for these samples. For example, skip `RootView`'s when the state is no longer `.checking`, and have the sample await its own
  `start()` before the root view appears; then let the tester's `pasting()` helper use the sample.
- [Should fix] ios/Earbrief/Models/OnboardingModel.swift:11: "The last three words of each are also `SubscribeLinks`' names" is not true, and `appURL` (line 180) depends on the
  real rule. Fix: "Apple Podcasts, Overcast and Pocket Casts are spelled as in `SubscribeLinks`, which `appURL` looks them up by."
- [Note] ios/Earbrief/Views/SignInView.swift:154: with the keyboard up, "Sign in" is behind it until a drag or Return (picture `ready-sign-in-link-17e-light`). The brief asks for
  reachable, and the tester drove it, so it passes; no repo test covers it.
- [Note] ios/Earbrief/Auth/AuthModel.swift:90: `endSession()` does not clear `message`, so a sentence from a failed refresh can still be on sign-in if the server then ends the
  session. Older than this task.
- [Note] ios/EarbriefTests/SignInTests.swift:74: the pasted link is refused by the app, so the `invalid_link` reply set up there is never used. The tester's
  `testALinkTheServerRefusesIsSaidOnceAndDiffersFromABadPaste` covers it.
- [Note] ios/Earbrief/Views/SignInView.swift:51: sign-in forces light. Nothing checks that a phone in dark mode goes back to dark on the next screen after a real sign-in;
  worth a look during Peter's phone check.

Invariants checked:
- EI-4 holds: `isLive()` is checked after each sign-up reply before any step, link, message or copy; the late-reply test covers success and four failures.
- EI-8 holds: no log call in the app (grep); the link is held only in `OnboardingModel`, apart from the clipboard copy the spec asks for; sample links and addresses are made up.
- EI-11 holds: a null `feed_url` reaches the connect screen with its own words and "Go to my episode".
- EI-3, EI-10: no server code, migration, provider call or package in the change.
- Not touched: EI-1, EI-2, EI-5, EI-6, EI-7, EI-9.

Tests changed or removed: the ones that pinned the old steps are named in the implementer's report. The removed OPML test's cases are kept in `MixTests.testAFileTheAppRefusesIsNotSent` and `TesterB27bTests`.

For the orchestrator: `docs/checklists/after-merge.md` says "Apple Podcasts, Overcast or Pocket Casts", but the brief asks for each podcast app on a real phone. Consider
"each of", and add "Another app" (paste the copied link) and the dark-mode check above.
