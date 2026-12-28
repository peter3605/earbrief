# 0030: The redesign's look

Date: 2026-12-24. Story: EAR-B41. Replaces the look in decision 0009. Peter approved the font, the
replacement and changing look-pinning tests by running `docs/design/redesign/loop-plan.md` (Part 2).
Contract: `docs/specs/web-layout.md`. Reference: `docs/design/redesign/`.

## Decision

- **The look comes from `docs/design/redesign/README.md`.** Ink, signal yellow, white, and one colour
  per section. The running order of the episode is the interface, so section colour carries meaning
  and is used for stories only, never as decoration on a control.
- **One self-hosted font.** Schibsted Grotesk (SIL Open Font License), as variable woff2 files in
  `web/static/fonts/` with its licence. Nothing is requested from another site at run time. It sits
  behind `--font`, with the system stack after it and `font-display: swap`, so a page reads at once
  and still works if the font never arrives.
- **Tokens name a role, not a colour.** The old names stay (`--bg`, `--text`, `--accent`...), so every
  existing page takes the new look without a template change. New names cover the primary button, the
  hero, the band, the closing block, the player, the switch and the sections.
- **Dark mode is derived, not inverted.** The page is a deeper ink, surfaces are ink, and the primary
  button turns signal yellow, because an ink button would vanish. The home hero turns ink in dark
  mode: a full screen of yellow at 05:00 is hostile. Section colours are the same in both themes,
  always with ink text on them, so a colour means the same thing everywhere.
- **Politics, local news and "no section" share the neutral colour,** as the reference says. Any
  section the stylesheet does not know falls back to it, so a new section can never render unreadable.
- **A switch is a real control.** Either a checkbox or a submit button with `role="switch"`, drawn by
  CSS alone. It works in a form without JavaScript, and its state shows by position as well as colour.
- **A component sheet is rendered, not served.** `scripts/render-pages.py` also writes
  `components.html`, so the parts can be looked at before a page uses them. It is not a route.

Unchanged from 0009: one base template, one hand-written stylesheet, no CSS framework, no JavaScript
build, no HTMX, `no-referrer` everywhere, `noindex` by default.

## Rejected

- **Google Fonts' hosted stylesheet:** a third-party request on every page, some with a private URL.
- **Darkened section colours in dark mode:** twelve colours to learn instead of six, and light text on
  mid-tones fails contrast for two of them.
