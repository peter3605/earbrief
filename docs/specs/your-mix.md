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

`onboarding.import_shows(transactions, listener_id, data, *, llm, embed_model) -> int`, where `transactions` is a
callable returning a context manager that yields a connection and commits on exit (`engine.begin`). Three steps, so
no transaction is open, and so no lock of any kind is held, during the model call (EAR-B57, decision 0037):

1. **Read.** Parse with `opml.parse`, given at most `opml.MAX_OPML_BYTES + 1` bytes; `OPMLError` raises
   `OnboardingError("opml")`, no shows raises `OnboardingError("no-shows")`, both before any model call. Then, in a
   transaction, load the stored `interests`. New = each statement not already there (casefold), at most 300 in all:
   the oldest stay, extra new ones are dropped. Nothing new: return 0, no model call.
2. **Embed, with no transaction.** One call through `profiles.build_seed` over stored + new, `topics=()`, the
   `SETUP_TOKEN_CAP` budget. No client, or any model error: `OnboardingError("unavailable")`, nothing stored.
3. **Merge.** In a second transaction, `lock_listener`, then load the profile again.
   - The listener is gone or no longer started: `OnboardingError("gone")`, nothing stored.
   - Interests are what step 1 read: save the seed from step 2 as it is.
   - They changed (another file was imported meanwhile): the stored list stays, and this file's statements still
     missing from it are added at the end, under the same 300. None missing: return 0, write nothing. No second model
     call: the new seed vector is `normalize(n * r * s + sum(v))`, with `s` the seed vector now stored, `n` the number
     of statements stored with it, `v` the step 2 vectors of the statements being added, and `r` the length of the
     plain mean of all step 2 vectors. This is an estimate, because `s` is stored at length 1 and `r` stands in
     for the length it had. The next import embeds every statement again and replaces it with the exact mean. With no
     stored seed vector, use the mean of the step 2 vectors of the statements in the final list.
   - Save with `profiles.save_seed(keep_seeded_at=True)`, which blends in the learned vector read under the lock.

**It does not touch** rules, bandit arms, ratings, the learned vector or topics, and makes no parse call.
`profile.seeded_at` keeps its date if it has one (a NULL one is set): exploration counts days from it and must not
restart. It returns how many were added. The log holds counts only, never a title.

The route opens its own short transactions the same way: session, started check and limit
(`accounts.allow(conn, "import", <the same keyed hash as rules>, limit=RULES_LIMIT, window=SIGNIN_WINDOW)`) in one that
commits before `import_shows` runs; an error page in another. `gone` is the 404 notice.

**DOCTYPE.** `opml.parse` refuses one twice over, with the same message as before. First it searches the raw bytes for `<!DOCTYPE`,
any case, in the three forms the parser can read it (ASCII-compatible, UTF-16 little and big endian), so nothing in the file is
parsed or expanded. Then the XML parser's own doctype event refuses whatever the search missed. The literal text in a comment or
CDATA is refused too, as it always was.

Messages. Success `?done=shows`: "Imported. Your next episode takes them into account." Nothing new
`?done=shows-known`: "There was nothing new to add from that list." (also true at the cap) No file chosen: "Choose a file first." `opml`:
"That file isn't a podcast list we can read. Nothing was saved." `no-shows`: "We found no podcasts in that file.
Nothing was saved." `unavailable`: "We couldn't read that right now. Nothing was saved. Try again later." (503)
Limit: "Too many tries. Wait an hour and try again."
