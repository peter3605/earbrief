# EAR-B50 review report

Verdict: PASS
Summary: The server side is additive, scoped by listener, and cannot fail the list. The app keeps its saved copy without signed links, and late replies are
guarded by login. Clear pure rules, tests that would fail if the rules were wrong. One should-fix; the rest are notes. No suite was run by me; this rests on the tester's runs.

Findings:
- [Should fix] ios/Earbrief/Models/TodayState.swift:44: a miss from an earlier day is still shown as today's. `missed` is saved with the list and kept in memory, so the
  morning after a miss Today opens on "No episode today / Monday's episode couldn't be made" until the load answers, which can be long on a slow network. The code follows the
  spec's order, which does not cover this. Fix: `if let missed, missed >= today { ... }` (ISO dates compare as text); an older miss falls through to the newest episode. Add a case to
  `testThenMissedThenTheNewestThenMaking` (TodayTests.swift:134) with `missed` a day before `today`, and say so in rule 2 of docs/specs/ios-app.md (orchestrator).
- [Note] ios/Earbrief/Views/TodayView.swift:33: `.missed(_, ...)` drops the state's own date and reads `model.missed ?? today` again. Binding the date is simpler; do it with the fix above.
- [Note] ios/Earbrief/Views/TodayView.swift:31: a new `MakingModel` is built each time `body` runs and `@State` keeps only the first. Cheap and harmless, but the pattern item 5 took out of `HomeView`.
- [Note] ios/Earbrief/Auth/AuthModel.swift:152: `tokenUnreadable` thrown by `me()` (readable at the check, not at the request) shows the retry but does not set
  `isTokenUnreadable`, so the check does not run again by itself as the spec says. Very unlikely. EAR-B50b can add a catch that sets the flag as `.locked` does.
- [Note] ios/Earbrief/Models/MakingModel.swift:36: if a list load that began before publication is still running, `load()` waits for that one and Today stays on the making screen
  until the next trigger (front, pull, network). Narrow.
- [Note] ios/Earbrief/Sample/SampleData.swift:51 and SampleAPI.swift:82: the sample sentences are not the server's ("arrives by 6am Eastern" promises a time that
  docs/specs/delivery-words.md rules out). Debug only, but the pictures show it. Use `schedule`'s and `jobs.message`'s real words at the next retake; they are longer.
- [Note] The tester's low notes on `TokenStore.save()` and a late 401 with an unreadable token stand; fit for EAR-B50b.

Pictures (all five screens in light and dark on SE and Pro Max, and in light on 17e, beside the designs, by eye):
- Layout, colours, block heights, card, strips and tab bar match. SE fits without cutting anything off; Pro Max only gets taller blocks and more space.
- Intended: "No episode today" for "No episode this morning"; the time sentence replaced by the server's, as its own paragraph; sample titles, days and
  sections, including the neutral grey block for a story with no section; fewer Earlier rows.
- Not in the design: on Making in dark, the ink "Change your mix" row and the tab bar are the same colour and read as one area. Only light is drawn, so this is Peter's
  taste, not a fault.
- Largest text: two looked at (17e ready, SE offline); both wrap and scroll.

Invariants checked: EI-4, EI-8, EI-11 (named by the brief), and EI-1, EI-2, EI-3, EI-9, EI-10 (no rule, provider call or migration in the change): all hold.
For the orchestrator: the spec's rule 2 needs the earlier-day case above. docs/checklists/after-merge.md has no line yet for VoiceOver's announcement or Reduce
Motion; both are checked by reading only, so add them. `AuthModel.onStart` has no caller in the app until EAR-B50b, as you said.
