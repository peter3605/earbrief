# EAR-B27b review report (round 2, after fix round 1)

Verdict: PASS
Summary: All three items in the brief's "## Changes" are done, and they match spec B27b. Both round-1 should-fixes are fixed: the refresh failure is now shown on the screen, and the toggle revert finds the rule again before changing it. Polling now retries after a transport error, as the orchestrator decided. The diff is small and stays inside the models. Views only bind.

Earlier findings:
- Should fix 1 (refresh sentence swallowed): fixed. `AuthModel.refresh()` (AuthModel.swift:105-118) is `@discardableResult` and returns `String?`: the sentence on failure, nil on success, nil on 404 (signed out). OnboardingModel.swift:84 (409 `already_started`) and :102 (`finish`) set `message` from what it returns. A success clears a stale sentence. FirstEpisodeView shows `model.message` (OnboardingView.swift:123), and the About step shows `shownMessage`.
- Should fix 2 (toggle revert by position): fixed. RulesModel.swift:35-39 looks the rule up again by `preferenceID` and then `index` after the await, and reverts only if it finds it. It cannot index out of range, because `setActive` runs synchronously on the main actor straight after the lookup. The tester's three tests fail against the old code: wrong group flipped, dropped group, shorter group (trap).
- For the orchestrator (polling on transport): done, see below.

Concurrency check:
- Toggle: the whole model is `@MainActor`. The only suspension point is `setRule`, and the lookup, the revert and the message all run after it without another await, so no reload can interleave. If a reload during the call inserted the same rule with its server value, reverting to `before` matches the server, because the PATCH failed.
- Polling (FirstEpisodeModel.swift:30-47): on a transport error it records the sentence, then sleeps and checks the 15-minute limit. On any other error it returns. A later success clears `error`. The limit is checked after every sleep on both paths, so transport errors that never stop still end at 15 minutes (tester: 91 calls, t=910 s). Cancellation still ends the run through the throwing `sleep` and the `Task.isCancelled` checks.

Findings:
- [Note] ios/EarbriefTests/HomeTests.swift:83 `testFailedToggleRevertsTheRightRuleAfterAReload`: it cannot tell the fixed code from the old code, because the reloaded value equals `before`. The tester's TesterB27bRound1Tests cover the fix. Optional: make the reloaded rule `false` so that this test discriminates too.
- [Note] RulesModel.swift:25: a quick double tap on one rule starts two PATCHes, each with its own `before`. If the first fails after the second has started, the revert can leave the toggle out of step with the server until the next load. This is rare, harmless and outside this round's scope.
- [Note] OnboardingTests.swift:109: the `finish()` half of the implementer's test is weak, as the tester says. The tester's real-AuthModel tests cover it.
- [Note] From round 0, still accepted: `prefix(2000)` counts grapheme clusters, SubscribeLinks splits at the last `://`, and "Next" still goes ahead after a rejected OPML file. Two unused helpers remain: `TopicsModel.setMessage` and `FeedLinkModel.dismissLink`.

Invariants checked: EI-4 (bearer only; ids come from the server's own list), EI-8 (no print, Logger, os_log or NSLog in ios/; sentences come from `AuthModel.sentence`, with no tokens or emails), EI-11 (unchanged). All hold. EI-1/2/3/5/9/10 are not touched.
For the orchestrator: none.
