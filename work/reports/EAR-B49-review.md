# EAR-B49 review report

Verdict: PASS
Summary: The shell, theme and app-wide player are the right change and match the design closely. The
open, reuse, switch, reload and sign-out paths hold up on reading, and sample code is Debug only.
Two contained view fixes are worth making, now or at the start of EAR-B50. I read the code and some
of the pictures; I did not run a suite (the tester reports 276 iOS tests passed).

Findings:
- [Should fix] ios/Earbrief/Views/HomeView.swift:58: `bottomBar` is a property of `HomeView`, so
  reading `currentChapter` (from the observed `position`) makes `HomeView.body` depend on playback
  time. Each time update re-evaluates it and builds two throwaway `EpisodesModel`s (lines 29-30),
  even with the cover up. Fix: move it into its own `View` struct taking `services` and a
  `Binding<AppTab>`, and read the player only in that struct's body.
- [Should fix] ios/Earbrief/Views/OnboardingView.swift:37, 74, 107, 130 and SignInView.swift:45:
  these forms use `.themedScreen()` without `.themedRows()`, unlike the other screens. Their rows
  should keep the system colour: white on a white page in light, neutral grey on indigo in dark
  (inferred from the code; no picture covers them). Fix: wrap each form's sections in
  `Group { ... }.themedRows()`, as SettingsView does, and look at both in light and dark.
- [Note] ios/Earbrief/Player/PlayerModel.swift:160: an interruption during a reload cancels the
  autoplay but never sets `pausedBySystem`, so playback does not resume after a call; press play.
- [Note] ios/Earbrief/Player/PlayerModel.swift:148: a reload replaces `detail` but keeps the tracker
  built on the first reply's chapters. Fine while a published episode does not change.
- [Note] ios/Earbrief/Views/PlayerView.swift: the failed-stream sentence shows only in the cover, low
  in the list; the mini player just shows Play. For EAR-B51.
- [Note] docs/checklists/after-merge.md:162: the recovery check presses play in the app. Pressing
  play on the lock screen after a failure is tested only with fakes; add it to the phone check.
- [Note] Stale tab names: "Topics tab" in ios/Earbrief/Views/TopicList.swift:3 and
  Models/TopicsModel.swift:1; "Episodes tab" in docs/specs/listen-events.md:132.

Invariants checked: EI-4 (sign-out closes the player, clears queue and downloads), EI-8 (nothing
logged; samples use no Keychain or network), EI-11 all hold
For the orchestrator: pictures not looked at: most of Pro Max, and most of the empty state.
