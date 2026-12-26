# Spec: Today (EAR-B45)

`GET /account` for a started listener, and the player body it shares with `GET /listen/{id}`. Reference:
`docs/design/redesign/Today.dc.html` and `screens/Today.png`. Replaces "`GET /account`: today's
episode" and the nav line in `docs/specs/account-pages.md`, and the "Web" section of
`docs/specs/segment-why.md`. Access rules in those files are unchanged. Tokens and parts:
`docs/specs/web-layout.md`; sections: `docs/specs/story-sections.md`.

## Routes
- `GET /account`: as today. The no-listener page and the redirect for an unstarted user do not change.
- `GET /account/settings` (new, "Account"): same access as the other account pages (404 with no session,
  no listener or sign-in off; 303 to `/onboarding/topics` when unstarted). Holds "Signed in as {email}",
  a link to `/account/feed` ("Your podcast app"), Sign out, and "Delete account" when `can_delete`. These
  leave `/account`.
- `_account_nav`: **Today** (`/account`), **Your mix** (`/account/topics` until EAR-B46), **Account**
  (`/account/settings`, current on `/account/feed` and `/account/delete` too). Sign out leaves the nav.
  Until EAR-B46, `/account/topics` and `/account/rules` link to each other so neither is stranded.
- `/listen/{id}` keeps its guard, its token in every form and link, and takes the new player body. The rest
  of that page belongs to EAR-B47.

## The heading's day
`day_heading(episode_date, today)`: `today` is the date now in the listener's zone. From today back to six
days ago: "Thursday’s episode". Otherwise "Episode for December 3", with ", 2025" when the year differs. It
is the `h1` of both pages. No visible text on them holds an ISO date (a `datetime=` attribute may). The
podcast's own episode titles do not change.

## The player panel (`--closing` background, 20px corners)
- `h1`; then the **current story**: section tag (none when it has no section) and its title as `h2`,
  `clamp(2rem, 3.6vw, 2.875rem)`. Reserve its space, so a longer title does not push the controls about.
- **Current story** means the last story whose start is at or before the playing time; before the first
  story starts, the first. So the open belongs to the first story, the sign-off to the last, and the
  rating pair always has a story. A chapter that is not a story (traffic and weather) can be current too:
  its title shows, and the pair is disabled while it plays.
- **Scrubber:** one button per listed chapter, its width in proportion to its length, 44px high with a 16px
  bar, 3px gaps, `aria-label` "Skip to: <title>", in a group labelled "Skip to a story". The current one
  takes its section's colour, the others `--player-idle`. Widths come from classes or an SVG or from script,
  not `style=`. Under it: time elapsed and the total, in tabular figures.
- **Controls:** a 72px round `--signal` button (`aria-label` Play / Pause), "Next story" (disabled on the last), and speed, one
  button that steps 1×, 1.25×, 1.5×, 2× and says its value.
- **One rating pair:** "More like this" (1) and "Less like this" (-1), `aria-pressed` from the saved rating,
  pressed ones in `--signal`. It posts to `rate_url` with the existing fields. Pressing never stops playback.
  A `role="status"` line names the story saved ("Saved for <title>."), because playback may have moved on; the
  reply updates that story, not whichever is current by then. A failure says "Could not save that. Try again."
- State comes from the audio's own events, as on the home page (`timeupdate`, `play`, `pause`, `ended`,
  `error`). If `play()` is refused or the audio errors, the native controls come back. A seek works before the
  metadata has loaded.

## In this episode
- `h2` "In this episode", then an `<ol>` with one row per listed chapter (everything but the open and the
  sign-off), on `.section--<key>`, 4px gaps, 20px outer corners. Each row is a `<details>`: the `<summary>`
  holds the title and length (`m:ss`), at least 72px high; the current row's title is 800 weight and marked
  `aria-current="true"`.
- **Inside:** the reasons as short sentences in one paragraph; "The reasons weren't recorded for this
  episode." when not recorded; "Backed by N independent sources" / "Backed by 1 source" (none for 0);
  "Read the reporting:" with the outlets (`rel="noopener noreferrer"`; plain text without a URL). A chapter
  with nothing to show has a plain row, not an empty `<details>`.
- **With script:** pressing a row that is not playing plays it, opens it and closes the one the script opened;
  pressing the current row opens or closes it. When playback moves on by itself, the mark moves but no row
  opens or closes, so nothing shifts under a reader.
- After the list, a link to `feedback_url`: "Say more about this episode".
- On `/account` only: a `.panel`, "Listening somewhere else? Add Earbrief to your podcast app.", with
  "Choose an app" to `/account/feed`.

## Without script
The native `<audio controls>` shows. The panel's round button, scrubber, Next, speed and pair are `hidden` in
the HTML. Each story's `<details>` holds its own More/Less pair as a form, which script hides. The rows
open and close natively.

## When something is missing
- **No sections:** neutral colour, no tag. **No reasons:** the sentence above.
- **No timed chapters:** the panel shows the heading, play and speed. No scrubber, Next, pair or list; one line
  says "This episode has no story list."
- **No published episode:** `h1` "Your first episode", the first-episode message (`jobs.MESSAGES`) as
  `role="status"` in the panel, a "Check again" link to `/account` while it is queued or running, and the
  podcast-app block. No audio element, no list.

## Words
Listeners never see "feed", "RSS" or "rule". Titles, outlets and reasons reach the page only through
autoescaping, and reach the script through `data-` attributes or the DOM, never `innerHTML`.
