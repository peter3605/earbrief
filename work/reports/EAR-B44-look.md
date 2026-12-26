# EAR-B44: what the screenshots show

By the orchestrator. 375 and 1280, light and dark, six renders; no sideways scroll anywhere.
Compared with `docs/design/redesign/screens/Topics.png` and `AppPickApp.png`.

To fix:
1. Step 1's `h1` is much smaller than the picture and than step 2's. Give it step 2's size.
2. The tick boxes are the browser's own; in dark mode the empty ones are grey squares that look disabled. Draw them
   as the picture does: a round dark disc with a tick when on. When off, a plain ring in the card's outline
   colour. It stays a real checkbox, with visible focus and forced-colors support.
3. At 375 some cards leave a gap between the name and its text. No gap there: the card is as tall as its text.
4. One topic picked makes one 256px block in the preview. Cap each block near 6rem (the picture's height).
5. Step 1: the time zone label wraps at half width. Let it use the full column.
6. "Local to Washington, DC" touches its cards. Same gap as between a label and its field, at least.
7. Step 2: the Copy button touches "Done", and "Done" touches the line under it. Give both the page's normal gap.
8. Step 2 shows "America/New_York". Show the place as the picture does ("New York": the last part of the key,
   underscores as spaces). The select keeps its keys.
9. "It's usually" has a straight apostrophe beside "You’re". Use the curly one in the listener-facing job messages.

Accepted differences: "Step 1 of 2" sits above the heading (the phone design's place); no "In this app" row (the web has
no app yet); topics come from the real catalog; time zone is on step 1; the preview counts topics, not minutes.
