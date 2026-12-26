# 0033: A shared stylesheet and one per large area

Status: accepted (2026-12-26, EAR-B44's CI fix). Amends "one stylesheet" in 0009 and 0030.

## Problem
The page budget allows 32 KB of CSS. With the redesign's sign-up pages the one file reached 34.8 KB and failed CI, and
the player takes it to 39.7 KB. Without its comments it is still 33 KB, no rule in it is unused, and two page
stories are to come. Every page was loading the home page's, the player's, sign-up's and the admin charts' rules.

## Decision
- `earbrief.css` keeps the font, tokens, base, layout and every component used by more than one area. Each large area
  has its own file, linked after it by its own pages only: `home.css`, `player.css`, `onboarding.css`, `metrics.css`,
  and later `mix.css` (EAR-B46) and `entry.css` (EAR-B47).
- Tokens stay in `earbrief.css` alone. An area file holds no `:root`, no `@import`, no `url(` and no colour (the
  metrics chart tokens excepted, as before).
- **The budget stays 32 KB and becomes per page:** the sum of every stylesheet a page links is under 32 KB, checked on
  every page. No single file may pass it either.
- Still plain files served from `/static`, with no framework, build step or third party.

## Alternatives
- **Raise the limit.** Weakens the test and lets every page carry every other page's rules.
- **Strip comments or minify when serving.** Still over, and it adds a build step.
- **Rewrite rules more tightly.** Saves too little, and B46 and B47 would spend it.

## Consequences
A page loads what it uses, about 20 to 27 KB. A shared rule must not be copied into an area file: move it to
`earbrief.css`. First view of a second area makes one more small request.
