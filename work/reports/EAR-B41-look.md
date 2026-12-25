# EAR-B41: screenshot check (orchestrator), round 1

Pages from `scripts/render-pages.py`, headless Chrome, 375 and 1280, light and dark, compared with
`docs/design/redesign/screens/`. Colours, type, header, buttons, fields and switches match.

Fix (CSS only unless said):

1. **Section colour lost** (the tester's bug). `.section` with `.card` or `.panel` shows the card's
   own background; in dark mode its text cannot be seen at all.
2. **Player and account at 375: headlines wrap one letter per line** and the time sits under the
   thumbs. The row (`.page--player .chapters li`; the account page has the same row) puts the
   headline, thumbs and "Sources and why" on one line. The flaw is older than this story; the larger
   buttons made it worse. On narrow windows give the headline the full row and put the thumbs and
   the disclosure on the line below. An opened disclosure must also have room. Keep 1280 as it is.
   Add a test that would fail on the old CSS.
3. **Footer does not line up with the header at 1280** (links start at 32px, the wordmark at 64px).
   Use the header's inner width and padding.
4. **Placeholder text in dark mode is too faint** (`you@example.test` is browser grey on navy). Use
   `--muted` at full opacity in both modes and add the pair to the contrast test.
5. **Tabular figures spread out full stops**: `waiting . two@example . test` in the admin table,
   `1 .` in numbered lists. Apply them only to numeric cells and times, never to whole tables, lists
   or the body.
6. **"Sign out" sits 2px right of and 1px above the other nav items.** Align it.
7. `components.html` only: wrapped buttons touch the row above, and panel touches card. Give the
   demo rows a gap, using existing layout classes if there are any.

Not for this story: `earbrief` in lower case in old headings (page stories), nav wrapping to two
lines at 375, `On`/`Turn off` buttons that should be switches (page stories).

## Round 2 (after fix round 1)

Items 1 to 7 are fixed in the new screenshots. One left, found by the tester: `/admin` at 375
scrolls sideways by 9px, because a `.visually-hidden` heading escapes `.table-wrap`. The redesign
rules say no sideways scroll, so fix it: `position: relative` on `.table-wrap`, with a test.
Wide punctuation in times and numeric cells stays: `Main.png` shows times that way.
