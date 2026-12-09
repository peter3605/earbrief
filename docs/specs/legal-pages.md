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
- `LEGAL_CONTACT_EMAIL` (non-secret; `box/docker-compose.box.yml` when Peter sets it). Default unset.
  Set: both pages show it as the address for questions and deletion requests. Unset: they say
  "A contact address will be added here before launch." Nothing else depends on it (EI-11).
  The code sets no default address (Peter, 2026-12-01); Peter sets it on the box.

## What the privacy page must say
Short, plain, specific to what the code does. Every claim below is true of the code today, except
those marked *(with accounts)*, which describe EAR-54 and are worded as "when you sign up".

| Claim | Where it is true |
|---|---|
| Email address, to sign in and to send sign-in links *(with accounts)* | EAR-54 (not built) |
| The topics and interests you choose; preferences you type, stored as you typed them | `profile.interests`, `preferences.text_raw` |
| Your thumbs up/down on stories, and which stories each episode had | `segment_ratings`, `segments`, `candidate_outcomes` |
| Listening: which part of the audio was fetched, and keyed hashes of your IP address and user agent, never the raw values | `listen_events` (`ip_hash`, `ua_hash`: HMAC with `LISTEN_SALT`) |
| Private feed link: we store only a hash of its token | `feed_tokens.token_hash` |
| Newsletters you forward are used only for your own episodes | `raw_items.listener_id` (EAR-50) |
| Newsletters you forward are sent to OpenAI to summarize them, including anything in their text (such as your address in a footer) | `email_in.py`, normalize |
| OpenAI receives your typed preferences, interests and style notes (to understand them and write your episode) and the episode script (to voice it); not your email address or ratings | `preferences.py`, `profile.py`, `script.py`, `openai_client.py` |
| AWS hosts the app, the database and the audio (us-east-1), and sends sign-in email *(with accounts)* | hosting; SES with EAR-54 |
| Cloudflare provides DNS, and receives newsletters you forward by email | Email Routing worker |
| No ads, no analytics, no selling or sharing data with anyone else | no analytics code |
| Kept while your account exists. Database backups are kept for a limited time and then deleted; the page states no period until Peter confirms what RDS and the weekly copies keep. Episode audio is kept until it is cleaned up (EAR-65) | today nothing expires except feed tokens |
| To delete everything: write to the contact address; self-serve deletion comes with the account pages *(with accounts)* | no deletion path today (EAR-60) |
| Episodes are written and read by AI | the open's disclosure, below |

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
account may be closed for abuse. No warranty. Contact as above. No governing-law or liability text:
that is Peter's (EAR-63).

## The AI disclosure in the open
- Every episode's open segment, as written and voiced, begins with the constant
  `opening.AI_DISCLOSURE = "This briefing is written and read by AI."`, followed by a space and the
  open (the model's, the fallback template, or a reframed one).
- Added in code after the judge, where the open row is written (`script._write`), so it is never
  sent to the script or judge model, never part of the open's check, and no replies are re-recorded.
- Exactly once per episode: a rerun of the same date (EI-6), a reframe, or a resume never adds it
  twice. Episodes already written are not changed.
- It counts toward the open's spoken length like any other text.
