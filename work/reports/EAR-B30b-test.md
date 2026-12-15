# EAR-B30b test report

Status: PASS
Suite: scripts/test.sh shards 1-5 all passed, 0 skipped, 0 failed (2/5: 503, 3/5: 588, 4/5: 795, 5/5: 409 passed); scripts/ios-test.sh 239 tests passed, 0 failed
- --shard 1/5: `== all checks passed`
- --shard 2/5: `== all checks passed`
- --shard 3/5: `== all checks passed`
- --shard 4/5: `== all checks passed` (tests/test_waitlist.py ran in this shard and passed)
- --shard 5/5: `== all checks passed`
- scripts/ios-test.sh: `== ios checks passed`

Done when:
- Segment decodes with full why, null and missing key: proven by WhyTests.testDecodesFullWhy, testNullAndMissingWhyAreNil; plus TesterB30bTests.testEpisodeReplyDecodesThroughTheClientDecoder (a whole episode reply through APIClient.decoder, extra keys ignored)
- WhyContent cases: two links (WhyTests.testTwoOutletsGiveTwoLinks); javascript:/null URL (testUnsafeAndNullURLsGiveNoLink, TesterB30bTests.testOnlyHttpAndHttpsWithAHostBecomeLinks); counts 0/1/3 (testSourcesLine); not-recorded with the exploration reason (testNotRecorded, TesterB30bTests.testNotRecordedComesWithTheExplorationReasonAndNoOtherText); reasons in order (testReasonsPassThroughInOrder)
- Only story chapters offer the button: proven by WhyTests.testOnlyStoryChaptersOfferTheButton (open, two stories, close, out of range), and TesterB30bTests.testHasWhyIsPureAndFalseBeforeLoad (a story chapter with no why gets no button; index -1 too)
- No network call and no player state change: proven by TesterB30bTests.testHasWhyIsPureAndFalseBeforeLoad (no episode or rate API calls, no player calls, no listen events, position and play state unchanged). The view part was checked by reading the code: PlayerView sets only `@State whySegment`, and SegmentWhyView takes a title and a WhyContent with no model or API. Views are not unit-tested, as the spec says
- README "The iOS app (EAR-B27)": done (read the diff)
- after-merge checklist: done, all four device checks from the spec are there (read the diff)
- ios-test.sh and shards 1-5: all green, last lines above

Tests added:
- ios/EarbriefTests/TesterB30bTests.swift: a whole episode reply through the client decoder (null, missing and full why, unknown key); SegmentWhy/WhyOutlet keys match WhyOut/OutletOut/SegmentOut in docs/api/openapi.json; the link filter on uppercase schemes, javascript://, data:, ftp:, mailto:, file:, empty and junk; outlet names kept, in order, when there is no link; not-recorded with the exploration reason and a 0 count; counts -1 and 2; hasWhy is pure and false before load; distinct sheet ids for stories with the same title

Failures: none

Beyond the brief:
- Low: a `why` object with a field missing or of the wrong type throws, and the whole episode then fails to decode. The spec asks only for null or missing `why` to decode leniently, and the server schema makes every field required, so this is not a bug against the brief.

Notes:
- The implementer's ffmpeg error did not happen again. In this run ffmpeg and ffprobe were found in /opt/homebrew/bin, and tests/test_waitlist.py passed in shard 4. The cause was the environment of the implementer's earlier run, not the code.
- Docker was up for every shard.
- I ran shard 2/5 twice by mistake. Both runs were green.
- The working tree also has changes to docs/specs/segment-why.md and docs/decisions/0020 that are not in the implementer's list. Those are orchestrator files.
