# EAR-B30b review report

Verdict: PASS
Summary: The app's player now gives each story chapter an `info.circle` button that opens a
sources-and-why sheet. The sheet is built from the `why` already in the episode reply, and its
text comes from a pure, well-tested `WhyContent`. The change is small and stays inside the brief:
the row tap and the thumbs are untouched, there is no new dependency or setting, and nothing is
logged. It follows the "B30b: iOS" spec point by point.

Findings:
- [Note] ios/Earbrief/Views/SegmentWhyView.swift:17: if `reasons` is empty and `recorded` is
  true, the sheet shows an empty "Why it was picked" header. The server can send that: every term
  at or under 0.02, no exploration and no rules. The web block shows no list in that case. This
  matches the spec as written; a later polish could hide an empty section.
- [Note] ios/Earbrief/API/Models.swift:143: a `why` object with a missing or mistyped field throws,
  and then the whole episode fails to decode. The spec asks for leniency only for a null or missing
  `why`, and every field in the openapi schema is required, so this is not a defect today (the
  tester raised it too).
- [Note] ios/EarbriefTests/WhyTests.swift:87: it uses `PlayerModelTests()` as a helper without
  `tearDown()`, so each run leaves an empty temp directory behind. The tester's version calls
  `defer { helper.tearDown() }`. This is harmless.
- [Note] ios/Earbrief/Views/PlayerView.swift:30: showing the sheet only sets `@State whySegment`.
  No `PlayerModel` method is called. A sheet does not pop the navigation stack, so the B28b close
  lifecycle (listen-events "Player and now-playing") is not triggered. Playback continuing is still
  checked on a device after merge, as it should be.
- [Note] README.md:1315: the added sentence is one long unwrapped line, while the paragraph around
  it wraps at about 100 columns. This is cosmetic.

Invariants checked: EI-4 (the app shows only the listener's own episode reply, which B30a scoped
by listener), EI-8 (no logging of URLs, reasons or tokens; links only for http and https with a
host), EI-11 (no setting; a nil `why` leaves the row exactly as before), EI-5 (not touched).
All hold.

For the orchestrator: the iOS and web wording differ for counts 0 and 1. The B30b spec says
"Backed by 1 source" and no line for 0, and iOS does that. The web template
(`src/earbrief/web/templates/_player.html:37`) prints "Backed by 1 independent source" and
"Backed by 0 independent sources". That contradicts the spec's own "Web" section ("use '1 source'
for one"), so B30a drifted from the spec, not B30b. Consider a small follow-up to bring the web
template in line with the spec, including leaving out the line at 0.
