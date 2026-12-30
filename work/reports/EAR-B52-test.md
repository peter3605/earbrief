# EAR-B52 test report
Status: PASS after fix round 2 (see the last section; the text below is the earlier round, which was FAIL)
Suite: `scripts/test.sh` on the API, account, mix, import, onboarding, OPML, time zone and preferences tests: 948 passed, 0 skipped, 0 failed; last line `== all checks passed`.
Full `scripts/ios-test.sh` after my last edit: 423 passed, 0 skipped, 2 failed; last line `== ios checks failed at: xcodebuild test`. The two: the known audio test `TesterB49Tests.testTheRealEngineHonoursASeekMadeRightAfterLoading`, and my new `testTheTextFieldsAreBigEnoughToTouch`. Without my new tests the audio test is the only failure.
Done when:
- Topics: proven by `TopicAutosaveTests`, `TesterB52ModelTests`
- Words: proven by `WordsTests` and the existing rules tests
- Topics and words fail apart: proven by `testTopicsAndWordsFailApart`
- Time zone: proven by `test_api_b52.py`, `test_api_b52_probes.py`, `testSavingATimeZoneReadsMeAgain`, `testAFailedTimeZoneKeepsTheOldOne`
- Import: proven by `test_api_b52.py` (replies, limit, transaction, 404), `testEveryImportReplyHasItsSentence`
- Plain rules, openapi, schema: proven by `test_rules_are_listed_in_plain_words`, the committed-schema test in `test_api.py`, `testTheNewRoutesSendAndReadTheSchemasNames`
- Sign out, delete, Apple: existing tests pass; stale messages proven by `testAnOldMessageIsGoneWhenSettingsOrAppleOpens`. The typed "delete" check is in `SettingsView`; I found no test of it and only read it.
- 404 keeps the login: proven by `testA404FromANewRouteDoesNotSignTheListenerOut`
- Wording: proven by `testNoTextSaysFeedRuleOrPreferences`
- No logging: proven by `test_no_show_title_or_file_is_logged`, `TesterB52LoggingTests`
- VoiceOver, 44 points, largest text: NOT MET for the text fields, below. Chips, Add, Settings and settings rows are at least 44; the listed controls can be reached at the largest text on the SE. "Saved." announcements are tested in the models, not heard with VoiceOver.
- Pictures: all 65 exist. I viewed a sample (not all) beside the drawings; the six fix-round changes show.
- `ios/README.md`: read, has the new names. Suites: as above.
Tests added:
- `tests/test_api_b52_probes.py`: two listeners kept apart (EI-4), odd zone names, revoked bearer, import limit scope
- `ios/EarbriefTests/TesterB52Tests.swift`: VoiceOver labels, traits, values; targets; largest text; stale messages; replies after sign-out; no logging
Failures: both text fields took a touch only 21 to 22 points high in a box drawn 52 high. Fixed in round 2.
Beyond the brief (from reading, not tested; all low): a topic save or import that succeeds after sign-out may still be announced; if reading `me` again fails after a zone save, the old zone shows; words typed while Add is working are lost on success; an Apple message may be announced twice.
Notes: the harness moved the iOS run to the background after 180 s; it finished by itself and I read its result.
## Round 2 (retest after fix round 2)
Status: PASS
Suite: full `scripts/ios-test.sh`, 431 passed, 0 skipped, 1 failed: only `TesterB49Tests.testTheRealEngineHonoursASeekMadeRightAfterLoading`, as the brief allows. Last line `== ios checks failed at: xcodebuild test`.
`scripts/test.sh` not rerun: by modification time no Python or openapi file changed after 03:06, before the 948-pass report (05:05).
1. Touch: `testTheTextFieldsAreBigEnoughToTouch` passes unchanged; `BoxedFieldTests` hit-tests 13 points above and below centre, both modes.
2. Words typed during Add: proven by `testWordsTypedWhileAddWorksAreKept`. 3. Replies after the login ended: proven by `testRepliesAfterTheLoginEndedSayNothing`.
Tests added (`TesterB52Tests.swift`, 4, all pass): one VoiceOver stop with label and value, no placeholder or sizing copy; height fits long, multi-line and unbroken text at normal and largest size; stops at 2000 keeping the start; default keyboard, Return ends a search and starts a line in the words, nothing lost.
Pictures: all 9 `ready:mix` retaken. I viewed 17e light, SE dark and Pro Max largest; 17e light matches the old picture and, for the field, AppMix.png by eye. `ready:time-zone`: only the three 17e ones retaken (light and dark byte-identical to before, largest looks right).
NOT retaken: time-zone on SE and Pro Max. Two runs passed 600 s and were stopped by id, one during the SE step and one during the 17e step. Those six pictures predate the field's final form.
Beyond the brief (low): VoiceOver does not hear the placeholder even when the field is empty (the label covers it); at the largest text the placeholder is one line, so "Less celebrity news" is probably cut short (from reading; that field is below the fold in the pictures).
Notes: no real finger tap or spoken VoiceOver was tried. The typed "delete" check is still only read, not tested.
