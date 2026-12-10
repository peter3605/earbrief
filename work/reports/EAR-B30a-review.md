# EAR-B30a review report

Verdict: PASS
Summary: Round 1 (fix round after the round-0 PASS with two should-fixes). Both are done.
`episodes.py` is back to HEAD, so `SegmentView` has no `why` and `listen_events.ingest` no longer
runs `segment_why`. `get_episode` now calls `segment_why` after `episode_segments`, as
`player_context` does. The README API row is corrected. The change is small and clean.

Round 0 findings:
- [Should fix] episodes.py `episode_segments` coupling to `segment_why`: fixed. episodes.py is not
  in `git status`. web/api.py:669 calls `segment_why` inside the same `NotFound` try, and :687 maps
  `whys.get(s.segment_id)` only when `segment_id` is set. `_why_out` is a plain mapper.
  test_why.py:611 asserts that ingest issues no `story_items`/`candidate_outcomes` statement.
  The tester's control (test_why_probes.py:170) proves the same watcher does see them when
  `segment_why` runs, so the test can fail.
- [Should fix] README.md:1220: fixed. It now reads "`segment_id`, `rating`, `source` and `why` are
  null for the open and sign-off", and it lists the `why` shape.
- [Note] round 0's notes (`publisher_aliases` loaded eagerly, the unreachable "0 sources",
  `VISIBLE_RAW_ITEM` living in script.py) are unchanged. They still need no action.

EI-4 on the moved API path: holds. `listener` comes from the credential dependency (`Listener`),
not the request. `published_episode(conn, eid, listener)` runs first and raises `NotFound`, and so
404, for another listener's episode before `segment_why` is reached. `segment_why` is scoped on its
own too: `_SEGMENTS` filters `e.listener_id = :listener` and `_MEMBERS` uses the shared
visibility clause with the same listener. test_why.py:443 (another listener's episode is a 404 in
the API) still passes per the test report.

New findings:
- [Note] docs/specs/api.md:119: the parenthetical "(EAR-B30a adds a `why` object per story
  segment ...)" sits under `episode_segments`/`SegmentView`. After the move, `why` is on the API's
  `SegmentOut` and not on `SegmentView`. Spec text is orchestrator-owned. See below.
- [Note] the implementer's BLOCKED cause (test_listen_events_probes' module list) came from
  EAR-B29 and was fixed in the committed 838206c. The tester's run includes that file and ends
  `== all checks passed`. Nothing is left over for this story.

Invariants checked: EI-1 (no ranking change in this round), EI-3/EI-9 (no provider path), EI-4
(API and web paths scoped and 404, as above), EI-5 (no public page), EI-6/EI-8/EI-10/EI-11 (not
touched by this round; round-0 conclusions stand): all hold.
For the orchestrator: change the docs/specs/api.md:119 parenthetical so it says that `why` is added
to the API's `SegmentOut` by `get_episode` (docs/specs/segment-why.md), not to `SegmentView`. That
way B30b and later readers do not put it back into `episode_segments`.
