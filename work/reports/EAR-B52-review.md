# EAR-B52 review report (after fix round 3; replaces the round 2 review)

Verdict: PASS
Summary: Round 3 fixes the blocker and all three should-fix findings, adds Peter's Making row, and touches little else. I compared the tree with the round 2 stash (aa8b21f): no server, API client or sample code changed.
I ran no tests. Results are the tester's: iOS 444 passed, 0 failed, `== ios checks passed`, sound test included; Python 820 passed, `== all checks passed`. The rest is from reading the code and viewing 8 pictures.

Findings that MUST BLOCK the commit: none

Earlier findings:
- Blocker, late replies: FIXED. `RulesModel` and `TimeZoneModel` take `auth.liveLogin()`, captured when the model is made (`HomeView.swift:107`, `SettingsScreens.swift:58`), and check it after every await that is followed by a change, on success and failure, including the load and the reload after an Add. The tests hold the request open while the login ends, for each case; the tester's go through `MixModels` with a real sign-out and a new sign-in.
- Zone saved but `me` not read: FIXED. The reply goes into `Me` and its saved copy (`AuthModel.timeZoneSaved`), only after the login check; no second request.
- Zones the server refuses: FIXED for Settings. The filter matches `listeners.py` `_zone_names`; `UTC` is added and a saved odd zone kept.
- Email spacing: FIXED in the app (new `value` role, 16/600) and in the `ready:settings` pictures.
- Picture differences: the main ones are now in decision 0041.

Round 3, point 5 (Making row): right. Dark is pale with dark words, clear of the tab bar; light uses the same two colours as before. Contrast and difference are tested.
The retaken `ready-settings-se-light.png` shows Settings, not a spinner, so the tester's one failure is settled.

Findings that CAN FOLLOW LATER:
- [Should fix] `docs/screens/EAR-B52/linked-settings-17e-light.png` (viewed) still shows the old "example . com" spacing; the dark one was not retaken either. Round 3 asked only for `ready:settings`. Fix: retake `linked:settings`, light and dark; no code change.
- [Should fix] `ios/Earbrief/Models/OnboardingModel.swift:43`: sign-up's zone list is unfiltered, so it can still offer `GMT`. Out of scope here. EAR-B53's spec draft already covers it (`work/b53-spec-draft.md:44`); test there that `GMT` is absent.
- [Note] A `me` read already out when a zone is saved can land afterwards and show the old zone until the next read. Rare; the server has the right one.
- [Note] `SettingsView.swift:21` and `SettingsScreens.swift:180` both announce `auth.message`, so an Apple error may be spoken twice.
- [Note] `AuthModel.swift:39`: nothing in the app outside the class reads `login`; it could be `private`.
- [Note] The typed "delete" check has no test. Six time-zone pictures (SE, Pro Max) predate the final field. No real tap or spoken VoiceOver was tried.
- [Note] At the largest text on the SE the Making row is below the fold, so no picture shows it there; the Pro Max one is right.

Invariants checked: EI-1 to EI-11 against the diff, all hold; the brief's late-reply line under EI-4 now holds too
For the orchestrator: none. Sign-up's zone list is already covered by EAR-B53 (`work/b53-spec-draft.md:44`, "The list is B52's filtered one").
