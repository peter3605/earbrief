# EAR-B47 look check (orchestrator, 2026-12-26)

Rendered with `scripts/render-pages.py`; photographed in headless Chrome at 375 and 1280, light and dark, and at 320, 1024 and
1440 for the main pages. axe-core 4.10.3 on every rendered page, 375 and 1280, light and dark: 164 runs, 0 problems.

## To fix before testing
1. `/feedback`, 1280: the h1 leaves "2026" alone on its line. Balance it (`text-wrap: balance` on the page h1).
2. `/feedback`: "Tell it what to change..." sits 8px above the panel. Give it the space the panel has below it. The link that reads
   "source" should read "Source", like the other labels on the card.
3. Topic cards in two columns: when a card is shorter than its neighbour, its description drops to the bottom
   ("Washington, DC news" on `/waitlist`, 1280). Keep the title and description together at the top. Shared with sign-up step 1.
4. Account deleted, "Check your email", waitlist thank-you: "Back" is centred under left-aligned text. Align it left there. Keep
   it centred under the full-width button on `/signin`.
5. Short hints leave one word on the last line ("it." under "Another app", 1280): `text-wrap: pretty` on `.field__hint` and
   `.muted` paragraphs, or on `p` in general.

## Accepted differences from the design
- `/signin`: no "Sign in with Apple", "I have a link" or "Six minutes" line (app only, or not true of the site). h1 is
  "Sign in", as the header already shows the name. Strips are shorter on a phone so the form is in view.
- At 1280 the strips stand beside the form; the design draws only the phone.
- "Get a new link" stays a danger button, as before: it ends the old link.
- Admin, metrics, setup and `/how-it-works` have no picture; checked for reading in both modes only.

## After the fixes
All five were fixed and seen again. **Missed here, found in review:** `/privacy` and `/terms` still had the narrow default
column. Fixed in round 2; both now match `/how-it-works` at 375 and 1280, light and dark. axe re-run on 16 changed
listener pages (64 runs) and again on these two after round 2: 0 problems.
