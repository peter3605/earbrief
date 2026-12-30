# 0040: The iPhone's player where the drawing is silent

Date: 2026-12-29. Story: EAR-B51. Extends 0038. Contract: `docs/specs/ios-app.md`, "Now playing, and sources and why".

## Decision

- **The scrubber is both a row of story buttons and a bar to drag.** The drawing has buttons only. Without the drag, the player would lose the seek
  to any position it has today.
- **The chapter list goes.** The scrubber jumps and the pair rates, so a list would be the second rating control the story rules out. An
  earlier story is rated by going back to it.
- **The download control is a quiet row under the transport.** The drawing has none, and downloads must keep working.
- **Greeting and sign-off belong to the nearest story,** as on the web. Traffic and weather shows its own title with the pair disabled: it is not a story and was not checked.
- **A chosen rating cannot be cleared.** The drawing clears it on a second tap; the API only takes 1 and -1. Clearing would need a server change and a rule for what learning does with it.
- **The checked sentence says "the reporting it came from", not "these sources".** Grounding compares a segment with one report, the story's
  representative item, not with every outlet listed. The drawing's words would claim more than the code does.

## Rejected

- *A second, thin progress bar for seeking:* two bars that mean nearly the same.
- *Download in the top row:* it pushes the day heading off centre and leaves no room for progress or an error.
