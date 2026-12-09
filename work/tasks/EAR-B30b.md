# EAR-B30b: Sources and why, part 2: the iOS view

Story: https://www.notion.so/429074d920fe81d29e21dc025c8bc398
Depends on: EAR-B30a (done), EAR-B28b (done)

## Goal
The server already sends each story segment's outlets, independent-source count, exploration flag
and plain-language reasons (`why` in `GET /api/v1/episodes/{id}`, B30a), and the web episode page
shows them. After this task the app's player shows the same thing for each story chapter, which
finishes story EAR-B30.

## Context to read
- `docs/specs/segment-why.md`, "B30b: iOS": the contract for this task. "JSON API" gives the
  shape of `why`, and "Web" gives the words to match.
- `docs/decisions/0020-why-this-story.md`, `## Changes`: why it is an info button, not a tap on
  the row.
- `docs/specs/listen-events.md`, "Player and now-playing": the chapter list, its thumbs and the
  player lifecycle you must not disturb.
- `ios/Earbrief/API/Models.swift` (`Segment`, `SegmentSource`), `ios/Earbrief/Views/PlayerView.swift`
  (`chapterRow`), `ios/Earbrief/Player/PlayerModel.swift` (`canRate(chapter:)` is the pattern for
  a pure per-chapter check), and the existing tests in `ios/EarbriefTests/`.
- `docs/api/openapi.json`: the `why` schema the client must match. The schema check in the iOS
  tests, if there is one for `Segment`, must still pass.
- `README.md`, "The iOS app (EAR-B27)": the section this task updates.

## What to build
Everything under "B30b: iOS" in the spec:
- the `SegmentWhy` and `WhyOutlet` models, with `Segment.why` decoded leniently;
- the pure `WhyContent`;
- a pure per-chapter check on `PlayerModel` (e.g. `hasWhy(chapter:)`);
- the info button on chapter rows that have a `why`;
- the `SegmentWhyView` sheet.

Put the new view in `ios/Earbrief/Views/`, and `WhyContent` next to it or in `ios/Earbrief/Models/`.
If XcodeGen picks up new files from folders (check `ios/project.yml`), no project change is needed.

No server change. No new dependency, no new setting.

## Out of scope
- Any change to the server, the API, the schema or the web page.
- Changing what tapping a chapter row does, or the thumbs.
- Reasons the app writes itself, scores, or any number other than the source count.
- A why view anywhere other than the player (not the Episodes list).

## Done when
- [ ] A segment decodes with a full `why`, with `"why": null`, and with no `why` key (the last two
  give nil). Checked by a Models test.
- [ ] `WhyContent` matches the spec's cases. Checked by tests:
  - two outlets give two links;
  - a `javascript:` URL and a null URL give no link;
  - a count of 0 gives no sources line, 1 gives "Backed by 1 source", and 3 gives "Backed by 3
    independent sources";
  - `recorded = false` gives the not-recorded sentence, after the exploration reason when there is
    one;
  - the reasons pass through unchanged and in order.
- [ ] Only chapters whose segment has a `why` offer the button (`hasWhy(chapter:)` or similar). A
  test covers an episode with an open, two story chapters and a close.
- [ ] Opening the sheet makes no network call and changes no player state. The pure check reads
  the loaded episode only, and no `PlayerModel` method is involved in showing the sheet.
- [ ] README "The iOS app (EAR-B27)" says where the sources-and-why sheet is.
- [ ] `docs/checklists/after-merge.md` gains the device checks listed at the end of the spec section.
- [ ] `scripts/ios-test.sh` ends `== ios checks passed`. `scripts/test.sh --shard 1/5` ... `5/5`
  each end `== all checks passed`. No Python change is expected; this checks that nothing else
  broke.

## After merge (Peter)
On a signed build:
- the sheet opens from the info button;
- outlet links open in Safari;
- VoiceOver reads "Sources and why: <title>";
- playback carries on while the sheet is open.

The implementer adds these to `docs/checklists/after-merge.md`.

## Paid calls
none

## Invariants
- EI-4: the app shows only what the server sent for this listener's own episode. B30a filtered it.
- EI-8: nothing logs an outlet URL, a reason, a token or an audio URL.
- EI-5, EI-11: not touched. There is no setting, and an episode with no `why` looks exactly as
  it does today.
