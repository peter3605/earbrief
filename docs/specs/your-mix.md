# Your mix (`/account/mix`)

Story: EAR-B46. Look: `docs/design/redesign/AppMix.dc.html` and `screens/AppMix.png`, an iPhone screen
adapted to the web. Replaces the topics and rules pages of `account-pages.md` and moves the web's OPML
import here (`onboarding.md`). Access, session and origin rules are those of `account-pages.md`.

## Routes

| Route | What it does |
|---|---|
| `GET /account/mix` | The page. `?done=` picks a fixed `role="status"` message; unknown values say nothing. |
| `GET /account/topics`, `GET /account/rules` | 303 to `/account/mix`, same guards. Query dropped. |
| `POST /account/topics` | Saves and records what changed (`topic-changes.md`); then 303 to `/account/mix?done=topics`. |
| `POST /account/time-zone` | As today; then `?done=zone`. |
| `POST /account/rules` | As today (limit first, then `add_rules`); then `?done=words` or `?done=no-change`. |
| `POST /account/rules/toggle` | As today; then `/account/mix#words`. |
| `POST /account/mix/shows` | New. Multipart, one file field `subscriptions`. See below. |

The POST addresses stay: a page left open over a deploy keeps working. Every POST uses `account_post`
(session and same origin). An error re-renders the whole mix page at 400 or 429 with one alert, the typed
words or ticked topics kept, and every other section showing saved values.

## The page

`h1` "Your mix". Four sections, one column at 375; at 1280 topics, shows and time zone stack in the
left column and own words take the right one; the DOM order stays as listed. Nav item "Your mix" now points here. Title "Your mix".

1. **Topics.** Checkboxes drawn as wrapped chips in their section colour, on = filled, off = outline, never
   colour alone (a tick when on). Same offered topics as sign-up (`topic_groups`); region topics under their
   own small heading, opt-in. Button "Save topics". Line above: "Turn topics on or off.
   Changes start with your next episode." A topic turned on or off here nudges the mix from the next episode
   (`docs/specs/topic-changes.md`, decision 0035). The page must not promise a story on any topic.
2. **In your own words** (`id="words"`). Line: "Changes start with your next episode." One-line text field
   (`maxlength` = `preferences.MAX_TEXT`, label "Say what you want to change", placeholder "Less celebrity
   news") and "Add". Then what was said, newest first:
   - each submission: the typed words in quotes and a day ("Today", "Yesterday", "December 3", with the year
     when it is not this one; the listener's own zone; never ISO). A sign-up submission is headed "From
     sign-up" and its stored text is not printed, because it holds our own topic lines.
   - under it, one row per parsed setting: `Rule.plain()` and a switch. The switch is a submit button in its
     own small form (`role="switch"`, `aria-checked`, `aria-label` = the plain text), so it works without
     JavaScript. An off row is faint but keeps AA contrast.
   - none parsed: "We couldn't turn this into a change. Try saying it another way."
   - nothing said yet: "Nothing yet."
3. **Podcasts you already follow.** "Import the list your podcast app exports (an OPML file). We use the show
   names and descriptions to shape your mix." File input and "Import".
4. **Time zone.** The select, showing the current zone, a hint saying when episodes are made
   (`docs/specs/delivery-words.md`), and "Save time zone".

`Rule.plain()` in `preferences.py`, beside `describe()` (which `/feedback` and admin keep). Target X: "everything",
the topic key as words, the claim type as words + " stories", or the entity.
Exclude: "No X". Multiply above 1 or add above 0: "More X". Below: "Less X". Exactly 1 or 0: "The same amount
of X". Script note: the note itself, first letter capital. No numbers, no "score", no "rule".

Listeners never read "feed", "RSS", "rule" on this page. "OPML" appears once, as above, since it is the
name on the file the person is looking for.

## Importing shows after sign-up

`onboarding.import_shows(conn, listener_id, data, *, llm, embed_model) -> int`

- Read at most `opml.MAX_OPML_BYTES + 1` bytes. Parse with `opml.parse`; `OPMLError` raises
  `OnboardingError("opml")`, no shows raises `OnboardingError("no-shows")`, both before any model call.
- Interests = the profile's stored `interests` plus each new statement not already there (casefold), at most
  300 in all: the oldest stay, extra new ones are dropped. Nothing new: return 0, no model call.
- One embedding call through `profiles.build_seed` with `topics=()` and the `SETUP_TOKEN_CAP` budget, then
  `profiles.save_seed`. **It does not touch** rules, bandit arms, ratings, the learned vector or topics, and
  makes no parse call. `profile.seeded_at` keeps its date if it has one (a NULL one is set): exploration
  counts days from it and must not restart. `save_seed` takes a keyword for this, off by default. Any model error, or no client: `OnboardingError("unavailable")`, nothing stored.
- Returns how many were added. The log holds counts only, never a title.
- The route checks a limit first: `accounts.allow(conn, "import", <the same keyed hash as rules>,
  limit=RULES_LIMIT, window=SIGNIN_WINDOW)`.

Messages. Success `?done=shows`: "Imported. Your next episode takes them into account." Nothing new
`?done=shows-known`: "There was nothing new to add from that list." (also true at the cap) No file chosen: "Choose a file first." `opml`:
"That file isn't a podcast list we can read. Nothing was saved." `no-shows`: "We found no podcasts in that file.
Nothing was saved." `unavailable`: "We couldn't read that right now. Nothing was saved. Try again later." (503)
Limit: "Too many tries. Wait an hour and try again."
