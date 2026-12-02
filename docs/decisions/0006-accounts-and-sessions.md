# 0006: Accounts and sessions

Date: 2026-12-02. Story: EAR-54. Spec: `docs/specs/accounts.md`.

## Decision

- **A sign-in link is used by a POST, not by following it.** `GET /signin/confirm?t=` shows a
  button; only `POST /signin/confirm` consumes the link. Mail scanners and link previews fetch URLs
  in email, and a single-use link they open would be spent before the person clicks it.
- **The link's token travels as `t=`.** The app's access-log filter (EAR-62a) and the Caddy log
  filter (EAR-62's checklist) already redact `t`, so no new log rule is needed.
- **A session page without a session answers 404** (with a link to `/signin`), not a redirect.
  EI-4 says a failed credential on a private route is a 404; this keeps one rule for every private
  route.
- **Rate limits live in Postgres** (`rate_events`), keyed by `keyed_hash(LISTEN_SALT, ...)` of the
  email and of the client address. The web container restarts on every deploy, so an in-memory
  counter would reset, and a table needs no new dependency. Sign-in is therefore off unless
  `LISTEN_SALT` is set as well as the mail settings and `PUBLIC_BASE_URL`.
- **Rate limits are checked before the user lookup**, so a limited, unknown and known email all get
  the same answer.
- **Sessions are found by the SHA-256 of the token** through the primary key, then the stored hash
  is checked with `hmac.compare_digest`. A full scan (as `feed_tokens.resolve` does for a handful of
  feed tokens) does not scale to every session; with 32-byte random tokens the lookup's timing says
  nothing an attacker can use.
- **EAR-54 does not move `/feedback` and `/listen` to the session.** It adds the session and one
  `current_user` dependency; EAR-60 moves the reading pages and keeps the old token links working
  for a transition period (DESIGN §18.2).
- **Mail is off until Peter sets the settings** (EAR-53 for SES). The box compose file is not
  changed by the loop, so merging EAR-54 changes nothing in production.
- **The sign-in mail is sent after the commit, in a background task.** Sending inside the request
  would make known emails measurably slower (an account-existence oracle) and could mail a link whose
  row then rolls back. (Added after EAR-54's review.)
- **Every web-facing engine sets `hide_parameters=True`.** From EAR-54 on, SQL parameters hold
  emails and token hashes; a failover or timeout must not print them in a traceback (EI-8). Later
  stories that create an engine keep this.
- **Rate-limit cleanup is per scope**, not per key, so `rate_events` stays bounded by one window of
  traffic.
