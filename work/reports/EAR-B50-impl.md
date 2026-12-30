# EAR-B50 implementation report
Status: DONE
Summary: API gains `missed` and `topics[].section`. iPhone has the new Today (episode, making, missed, offline) and Earlier screens, plus a saved copy for offline launch and playback.
`scripts/test.sh` (8 Python files below) ends `== all checks passed`; `scripts/ios-test.sh` ends `== ios checks passed` (313 passed, 0 failed).
Files changed (whole task): src/earbrief/{delivery.py,web/api.py}, docs/api/openapi.json, tests/{test_api_b50,test_api_listener,test_story_sections}.py,
ios/Earbrief/** (new SavedEpisodes, TodayState, MakingModel, EpisodeParts), ios/EarbriefTests/{TodayTests,TestSupport,SampleTests}.swift, scripts/ios-screens.sh, READMEs, docs/screens/EAR-B50/.
Done when:
- missed and section: tests/test_api_b50.py. Schema and decoding: OpenAPISchemaTests, TodayDecodingTests
- Today's state, words, card: TodayStateTests (incl. testThenMissedThenTheNewestThenMaking, testTheCardNeedsBothTheFileAndTheDetails)
- Offline playback, saved file, launch: SavedEpisodesTests
- Reload triggers, block taps, making, Earlier: TodayModelTests; week groups and no delivery words: TodayStateTests
- VoiceOver, 44pt, Reduce Motion, announcement: testWhatVoiceOverReads and code only; hidden strips, headings and targets have no unit test (check by hand)
- Largest text and pictures: docs/screens/EAR-B50/ (looked at 17e light and dark, SE largest, Pro Max light). Largest pictures show the top only; every state is in a scroll view, scrolling itself not exercised
- READMEs and both check scripts: done
Tests: scripts/test.sh tests/{test_api_b50,test_api,test_api_listener,test_api_listener_isolation,test_story_sections,test_delivery_tick,test_api_onboarding,test_shell_scripts}.py, 293 passed, 0 skipped, 0 failed; last line `== all checks passed`. ios-test: 313 passed; last line `== ios checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: test_api_listener.py: topic dict gains `section`, empty list gains `"missed": None` (also test_story_sections.py and the newest-first list test); SampleTests: unknown-scenario message lists the new scenarios
Deviations from the brief: docs/specs/api.md says `topics[].section` comes from `sections.load().tag(key)`, but `tag()` looks up source topics, so every catalog key gives null. Used the catalog's `section` field in config/topics.yaml with sections.yaml labels.
Smaller choices: offline text names a day only when that episode is not on the phone, else "Connect to the internet to get your episode."; screen headings stop growing at accessibility2.
Refused (round 0): one Bash read of a saved tool output under ~/.claude/projects (Read deny rule); not retried another way.
Questions for the orchestrator: please correct the `tag(key)` line in docs/specs/api.md.
## Fix round 1
`scripts/ios-test.sh`: 331 passed, `== ios checks passed`. Fixed: replies and downloads outliving a login, extra events after a failed stream, `startStory`, a launch with no token, heading line spacing (`HeadingText`). `TesterB50Tests.swift` unchanged.
## Fix round 2, then the reduced scope (split)
Status: DONE. `scripts/ios-test.sh` full, foreground, last line `== ios checks passed`. `scripts/test.sh` not rerun: no Python or script changed.
Kept from round 2: `SavedEpisodes` never writes over an unreadable file; only `errSecItemNotFound` or a non-token is "missing"; recovery without a tap; a late answer to an old login's send leaves the next queue.
Removed (EAR-B50b, stash 7254ff3): the queue's re-read and merge of an unreadable file (it reads once again, so `EarbriefApp` no longer sets `onStart`); "Sign in again", `signInAgain()`, `offersSignInAgain`.
Left over: `AuthModel.onStart` has no user in the app now; kept because the staying recovery test counts checks with it.
TodayTests removed: testAnUnreadableQueueIsNotWrittenOverAndIsAddedTo, testSignInAgainIsOfferedAfterARetryAndEndsTheOldLoginFully.
TesterB50Tests removed: testEventsAroundAnUnreadableFileAreEachSentOnce, testAFileReadDuringASendLosesAndDoublesNothing, testWhatWasRecordedMeanwhileIsWrittenOnceTheFileIsRead, testSignInAgainWorksWheneverItIsShown, helper waitingEvent.
TesterB50Tests edited (saved-copy half kept):
- testFilesUnreadableBeforeTheFirstUnlockAreNotWrittenOver: queue file, events, queue re-creation and assertion dropped.
- testTheNextLoginGetsNothingFromFilesThatWereNeverRead: queue lines and `onStart` dropped; `offersSignInAgain` asserts dropped; the login now ends with `signOut()` in place of `signInAgain()`.
`ios/README.md` updated. Pictures not retaken: none of them shows the removed button.
Paid calls: none. Migrations: none. Refused: nothing.
