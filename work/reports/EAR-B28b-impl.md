# EAR-B28b implementation report (fix round 3)

Status: DONE
Summary: `ListenTracker` now follows the gap rule in docs/specs/listen-events.md. A position at or after a
chapter's `end_s` and before the next `start_s` belongs to the next chapter for `played`, `seeked` and
`resumed`, so a gap gives one `complete` and one `start`. `paused` and `closed` emit for the open chapter
and are not affected.

Files changed:
- ios/Earbrief/Player/ListenTracker.swift (changed): new private `owner(at:)` used by `resumed`, `played` and `seeked`.

Done when:
- testAGapBetweenChaptersCompletesTheChapterOnce passes: full scripts/ios-test.sh passed.
- No other test changed: `chapter(at:)` is unchanged (PlayerModel display uses it, and
  ListenTrackerTests.testAGapBelongsToTheChapterBeforeAndTheEndToTheLast asserts its old behaviour).

Tests:
- scripts/ios-test.sh, last line: `== ios checks passed`
- scripts/test.sh --shard 1/5, last line: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none
Questions for the orchestrator: the spec's "every input" wording and the display-only `chapter(at:)` differ
(a gap shows the previous chapter in the UI). Left as is so no test changes.
