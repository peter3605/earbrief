# 0041: The iPhone's Your mix and Settings where the drawing is silent

Date: 2026-12-30. Story: EAR-B52. Extends 0035, 0037, 0038. Contract: `docs/specs/ios-app.md`, "Your mix and Settings".

## Decision

- **Topics save on each tap, one request at a time, the last choice winning.** `PUT /topics` replaces the whole list, so two saves out together could land in the wrong order
  and undo a choice. A failure goes back to what the server last confirmed, not to the state before the last tap.
- **Two small API routes, for the time zone and the podcast import.** Settings draws both rows and the API had no way to do either after sign-up. They call the services the web page calls.
  Additive: an older app does not notice, and a newer app on an older server shows an error sentence.
- **The API's rule text becomes `Rule.plain()`.** The web made this change in B46; without it the app would show "Score topic "ai" times 0.5".
- **"In your own words" is one flat list of settings,** as drawn, not grouped by what was typed as on the web. Only words that gave no setting are quoted back.
- **"Podcast app" shows no value.** The drawing says "This app", but nobody records which app a listener uses, so it could be false.
- **"Changes start with your next episode."** not "tomorrow's episode" (decision 0036).
- **"Privacy and terms" is a menu** with the two pages, so the row stays as drawn without a screen for two links.

## Rejected

- *Save after a pause in tapping:* leaving the app inside the pause would lose the choice.
- *Leaving out the time zone and import rows:* the drawing has them and the services exist.

## Changes (2026-12-30, fix round 3)

- **The zone list is filtered to the server's rule,** because the phone also lists names such as `GMT` that the server refuses.
- **"Change your mix" on the making screen** is ink in light mode and pale in dark mode, so it stands apart from the tab bar (Peter).
- **Known small differences from the drawings, kept:** an empty field's Add is pale with an outline (it is disabled); a row for words that changed nothing; row names and button text 17, drawn 18;
  the subtitle 17, drawn 16; the tab icon has three sliders, drawn two; the shared danger red, hairline and heading weight of the theme (0038) instead of the drawing's own; 20 points above "Sign out", drawn 24.
