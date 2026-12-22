# Legal pages and the AI disclosure

Story: EAR-62. Drafts only, not legal advice; Peter reviews the text in EAR-63.

## Routes
- `GET /privacy` and `GET /terms`: public, no credential, 200 for everyone. Rendered from checked-in
  templates (`web/templates/privacy.html`, `terms.html`) and config only, never from listener data
  (EI-5). Plain HTML in the style of `index.html`; no new dependency.
- Each page starts with a visible notice: "Draft: under review, not yet in effect." It stays until
  Peter removes it in EAR-63.
- Each page shows "Last updated: <date>" from a constant in the template (the date the text was
  written), not today's date.

## Footer on every page
- One partial, `web/templates/_footer.html`, links Privacy (`/privacy`) and Terms (`/terms`). Every
  HTML page includes it: `index`, `feedback`, `player`, `setup`, `admin`, `metrics`, `privacy`,
  `terms`. `index.html`'s existing footer text stays, alongside the links.
- When the shared layout (EAR-57) arrives, it takes over the partial. The sign-up form (EAR-55) links
  both pages next to its submit button; there is no sign-up form today.

## Setting
- `LEGAL_CONTACT_EMAIL` (non-secret; set for `web` in `box/docker-compose.box.yml`). Default unset.
  Set: both pages show it as the address for questions and deletion requests. Unset: they say
  "A contact address will be added here before launch." Nothing else depends on it (EI-11).
  The code sets no default address (Peter, 2026-12-01); Peter chose the box's in EAR-63.

## What the privacy page must say
Short, plain, specific to what the code does. Checked against the code on 2026-12-22 (EAR-63).

| Claim | Where it is true |
|---|---|
| Waitlist: email address and the topics ticked | `users.email`, `users.requested_topics` |
| Email address, to sign in and to send sign-in links; time zone; Apple's account ID with Sign in with Apple | `users.email`, `listeners.time_zone`, `users.apple_sub` |
| Topics and interests; preferences as typed; uploaded subscriptions' titles and descriptions | `listener_topics`, `profile.interests`, `preferences.text_raw`, `opml.py` |
| Thumbs, and which stories each episode had, used to choose later stories | `segment_ratings`, `segments`, `candidate_outcomes` |
| Listening: which part of the audio was fetched, and keyed hashes of IP address and user agent, never the raw values | `listen_events` |
| The iPhone app sends start, finish, skip and stop, with the position | `app_listen_events` |
| Private feed link: only a hash of its token | `feed_tokens.token_hash` |
| Keyed hashes of the email and IP address used on forms | `rate_events.key_hash` |
| One sign-in cookie, 30 days, renewed in use | `SESSION_COOKIE`, `accounts.SESSION_TTL` |
| OpenAI receives preferences, interests, style notes, uploaded shows and the script; not the email address or ratings | `preferences.py`, `profile.py`, `script.py`, `judge.py`, `tts.py` |
| AWS hosts everything (us-east-1) and sends email | hosting; SES (EAR-53) |
| No ads, no analytics services, no selling or sharing | no analytics code |
| Audio of the latest 50 episodes | `FEED_LIMIT` and `AUDIO_CLEANUP` on the box; the S3 copies only after EAR-60b's `--delete` |
| Database backups deleted within 100 days | RDS keeps 14 days; weekly dumps expire at 90 days plus 7 for the old version (apps-infra `backups.tf`) |
| Self-serve deletion, and what is left | `account.delete_account`, `retired_spend` |
| Waitlist removal by writing to the contact address | no self-serve path |
| Episodes are written and read by AI | the open's disclosure, below |

Forwarded newsletters are not mentioned: only the primary listener's can arrive (`email_in.py`).

**Before the draft notice comes off,** `docs/checklists/apps-infra/EAR-62.md` (the proxy's log keeps
raw addresses until then) and `EAR-60b.md` (S3 keeps deleted episodes until then) must be applied.
The contact address is set with EAR-63.

Anything the text says that is not in this table is a claim the tester checks against the code.

## Access logs (EI-8)
The privacy page's hashing claims must hold for logs too. The app side is built (EAR-62a) and its
contract is `docs/specs/access-logs.md`; EAR-62 adds nothing to it. The shared Caddy's log for this
host is an apps-infra change (`docs/checklists/apps-infra/EAR-62.md`): the privacy page's hashing
claims are true on the box only after Peter applies it.

## What the terms page must say
Free and invite-only; places are capped and the service may change or stop. Episodes are AI-written
summaries of other outlets' reporting: they can be wrong, are not advice, and link to the sources,
which belong to their publishers. The feed link is personal: don't share or republish it. An
account may be closed for abuse. No warranty. Contact as above. Added by Peter in EAR-63: a minimum
age of 13 (stated, not checked at sign-up), and a limit on liability as far as the law allows. No governing-law
clause: Peter chose to leave it out.

## The AI disclosure in the open
- Every episode's open segment, as written and voiced, begins with the constant
  `opening.AI_DISCLOSURE = "This briefing is written and read by AI."`, followed by a space and the
  open (the model's, the fallback template, or a reframed one).
- Added in code after the judge, where the open row is written (`script._write`), so it is never
  sent to the script or judge model, never part of the open's check, and no replies are re-recorded.
- Exactly once per episode: a rerun of the same date (EI-6), a reframe, or a resume never adds it
  twice. Episodes already written are not changed.
- It counts toward the open's spoken length like any other text.
