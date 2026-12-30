# 0042: iPhone sign-in and sign-up

Date: 2026-12-30. Story: EAR-B53. Contract: `docs/specs/ios-app.md`, "Sign-in and sign-up". Follows 0031 (the web's two steps).

## Decision

- **The tagline is the web's:** "A few minutes of news, made for you each morning." The drawing says "Six minutes ... every morning"; Peter chose the web's words
  on 2026-12-25 and kept them on 2026-12-28.
- **Two steps, as drawn.** Step 1 saves the topics. Step 2's button sends the words and the time zone and starts the episode. Unlike the web the zone stays on step 2, because here
  nothing is started before that button.
- **One text box,** sent as `want`, as on the web (0031). The podcast import is not in sign-up: the drawings have no place for it and Settings has it (B52).
- **"In this app" ends at Today,** which already draws the making screen (B50). The old first-episode screen goes.
- **Another app gets one more screen,** not drawn: the private link comes back once, only after the button, and opening another app can fail. The app never leaves Earbrief by itself: a
  button opens the podcast app. "Another app" copies the link, because its row says so.
- **No invite is a screen, not a line of red text.** It offers the two ways on: the email sign-in and the waitlist. It mentions "Hide My Email", which makes an invited
  person look uninvited. Only Apple's sign-in shows it; the email route keeps saying the same thing to everyone, so it never tells who has an invite.
- **"Sign out" on step 1,** not drawn: without it someone in the wrong account is stuck.
- **The sign-in screen looks the same in light and dark:** signal and ink, as Now playing is always ink.

## Rejected

- **Opening the podcast app straight from "Make my episode":** if the app is missing nothing happens, and the link has been shown and lost.
- **Remembering the chosen app:** nothing on the server holds it (0041).
