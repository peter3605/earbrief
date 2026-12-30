# EAR-B52 implementation report
Status: DONE (amended done-when, fix round 2)
Summary: two API routes, plain() in GET /rules, topic autosave, and the Your mix and Settings screens with their samples.
Files changed:
- src/earbrief/web/api.py, preferences.py, docs/api/openapi.json (changed): PUT /me/time-zone, POST /me/shows, plain()
- tests/test_api_b52.py (new); tests/test_api.py, test_api_listener.py, test_api_onboarding.py (changed)
- ios/Earbrief Models/{Announce,OPMLFile,SettingsModels}.swift, Views/{MixParts,SettingsScreens}.swift (new); Views/RulesView.swift (deleted)
- ios/Earbrief API/, App/, Auth/, Models/, Views/, Sample/ (changed): routes, autosave, screens, samples
- ios/EarbriefTests/MixTests.swift (new), HomeTests, SampleTests, ThemeTests, TesterB27bTests, TestSupport (changed)
- scripts/ios-screens.sh, ios/README.md, README.md, docs/screens/EAR-B52/ (65 pictures)
Done when:
- Autosave, late load, last topic, sign-out, load apart: TopicAutosaveTests; words: WordsTests, HomeTests
- Time zone, import, 404 keeps the session, request bodies: SettingsModelTests, tests/test_api_b52.py; wording: MixWordingTests
- Sign out, delete, Apple link: existing tests pass; pictures exist for every pair
- Python and iOS checks: below. VoiceOver, 44 pt and no private data in logs: by code, not tested on a device
Tests: scripts/test.sh (not rerun in round 2, no Python changed; round 0, API, account, mix, import, onboarding files), 813 passed, 0 failed; last line "== all checks passed"
scripts/ios-test.sh (fix round 2): 427 passed, 0 skipped, 1 failed, only TesterB49Tests.testTheRealEngineHonoursASeekMadeRightAfterLoading
(the Mac cannot play sound, work/BLOCKED.md); last line "== ios checks failed at: xcodebuild test"
Migrations: none
Paid calls: none
Tests whose expected result changed:
- test_api_listener adding-a-rule: describe() to plain(); SampleTests unknown names: new scenarios (unsaved, linked) and screens
- HomeTests topics save (no "Saved." message), add replies and feed-off: new wording; TesterB27bTests: save() and notRead
Deviations from the brief: own back button (edge swipe and VoiceOver escape restored); failed save is scenario "unsaved", screen "mix".
Questions for the orchestrator: none
## Fix round 1
Placeholders in `faint`; legible disabled buttons (both contrast-tested); samples match plain(); saved time zone first;
Apple button white in dark; `ready` not linked, new `linked` scenario; changed pictures retaken.
## Fix round 2
1. Shared `BoxedField` (MixParts.swift) for both fields: a `TextEditor`, since SwiftUI keeps a `TextField` 22 high in any
   frame. It is 44 or more; a tap on the rest of the box focuses it; Return ends a search. MixTests `BoxedFieldTests`
   hit-tests 13 above and below centre of both. Time zone retaken and compared (sub-pixel only);
   mix light compared by eye, on an earlier form of the field. Committed pictures kept. Over-10-minute runs: one finished itself, two stopped by id.
2. Add clears the field only if it still holds what was sent: `testWordsTypedWhileAddWorksAreKept`.
3. Topic saves and imports landing after the login ended are dropped unannounced (`ImportModel` takes `isLive`):
   `testRepliesAfterTheLoginEndedSayNothing`.
