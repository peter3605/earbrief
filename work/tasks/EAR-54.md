# EAR-54: Add accounts with email magic-link sign-in and a session cookie

Story: https://www.notion.so/429074d920fe81fa9920e8377d6a13cc
Depends on: EAR-46 (done)

## Goal
People can have an account: a `users` row, an emailed single-use sign-in link, and a session
cookie that web pages read the user from. It is the base every later public story (waitlist,
onboarding, account pages, admin view, iOS API) builds on. With the mail settings unset, which they
are in production until Peter's EAR-53, nothing visible changes.

## Context to read
- `docs/specs/accounts.md`: **the contract**. Tables, module functions, mailer, routes, cookie,
  admin command and settings. Build exactly this; report any part you cannot.
- `docs/decisions/0006-accounts-and-sessions.md`: why the confirm step is a POST, why the 404, and
  why rate limits live in Postgres.
- `docs/DESIGN.md` §18.2 (accounts and listeners), §18.3 (sign-in), §18.13 (privacy).
- `docs/invariants.md`: EI-4, EI-5, EI-8, EI-10, EI-11.
- `src/earbrief/feed_tokens.py`: how tokens are generated, hashed and compared today.
- `src/earbrief/listens.py`, `keyed_hash`: the keyed hash to use for rate-limit keys.
- `src/earbrief/web/app.py`: `WebConfig.from_env`, the existing route guards, how a missing
  credential becomes a 404, and the access-log filter that redacts `t`.
- `src/earbrief/admin.py`: the argparse subcommand pattern to extend with `add-user`.
- `migrations/` (latest `0021_topics.py`): the migration pattern. The new one is `0022_accounts.py`.
- `tests/test_web.py` and `tests/test_legal_pages.py`: how web tests build the app and client.
- `README.md`, "The web service: feed, audio and admin": the section to update.

## What to build
Everything in `docs/specs/accounts.md`:

1. Migration `0022_accounts.py` with `users`, `signin_links`, `sessions` and `rate_events`, and
   their indexes. Additive only. `downgrade` drops them.
2. `src/earbrief/accounts.py`: the service functions in the spec's table, plus `SessionUser` and
   `AccountError`. No FastAPI imports. Time is injected.
3. `src/earbrief/mailer.py`: the `Mailer` protocol, `SmtpMailer`, `FakeMailer`, `MailError` and
   `from_env`. Standard library only (`smtplib`, `email.message`).
4. Web, in `src/earbrief/web/`:
   - `WebConfig.mailer` and the "sign-in is on" rule.
   - The routes `GET/POST /signin`, `GET/POST /signin/confirm`, `POST /signout` and `GET /account`.
   - The `earbrief_session` cookie.
   - One `current_user` dependency.
   - Templates `signin.html`, `signin_sent.html`, `signin_confirm.html` and `account.html`, plus
     the 429/400 pages. Follow the existing template style and include `_footer.html`.
5. `python -m earbrief.admin add-user [--admin] [--listener primary|<id>]`, with the email read
   from `input()`.
6. README: a short "Accounts and sign-in" part of the web-service section. Cover the routes, the
   settings and what unset means, and `add-user`.

Who may see what:
- `/signin`, `/signin/confirm` and `/signout` are public.
- `/account` needs a valid session. A missing, unknown, expired or ended session gets a 404, and
  so does a user who is `waitlisted` or `deleted`.
- With sign-in off, `/signin` is a public page saying sign-in is not open yet, and the other four
  routes answer 404.

Settings: `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USERNAME`, `SMTP_PASSWORD` and `MAIL_FROM`. If any
of host, username, password or from is unset, there is no mailer, sign-in is off and every other
route behaves as today. Sign-in also needs `LISTEN_SALT` and `PUBLIC_BASE_URL`. Do **not** edit
`box/docker-compose.box.yml` or `.env.example` beyond adding the five names (commented, empty) to
`.env.example` if that file lists settings.

The morning run is not touched. If anything here fails, the primary listener's episode is
unaffected.

## Out of scope
- Waitlist sign-up, invites and the active-listener cap (EAR-55). Only `signin` links and `web`
  sessions are written here.
- Moving `/feedback`, `/listen`, `/admin` or `/setup` to the session, and any real account page
  (EAR-60). `/account` is a placeholder.
- The shared layout and design system (EAR-57). Plain pages in the current style are fine.
- Account deletion (EAR-60), the API and Sign in with Apple (EAR-B26).
- CSRF tokens. SameSite=Lax plus POST-only state changes are the protection for now.
- New dependencies of any kind.

## Done when
- [ ] Migration 0022 applies to a database that already has rows, and its downgrade drops the four
      tables. Checked by `tests/test_schema.py` or a new test.
- [ ] The `users` email check refuses mixed case and surrounding spaces at the database. Checked by
      a test.
- [ ] `POST /signin` for an `active` user sends exactly one mail through the `FakeMailer`. The
      mail's link is `{PUBLIC_BASE_URL}/signin/confirm?t=<token>`, and the stored `token_hash` is
      the SHA-256 of that token, never the token itself. Checked by a test in
      `tests/test_accounts.py`.
- [ ] `POST /signin` for an unknown email, a `waitlisted` user and a `deleted` user returns the
      same 200 page as a known user and sends no mail. Checked by a test.
- [ ] `GET /signin/confirm?t=` does not use the link: a following POST still succeeds. Checked by
      a test.
- [ ] `POST /signin/confirm` with a valid token answers 303 to `/account` and sets
      `earbrief_session` with `HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/` and a 30-day
      `Max-Age`. Checked by asserting on the `Set-Cookie` header.
- [ ] The same token a second time, a token 15 minutes and one second old, and a random token each
      get 400 and no cookie. Checked by tests with injected time.
- [ ] Two `POST /signin/confirm` calls racing on one token produce one session at most. Checked by
      a test that consumes the same token on two connections, or that shows `consume_link` is a
      single conditional `UPDATE ... RETURNING`.
- [ ] `GET /account` with the cookie shows the user's email, HTML-escaped (test with an email
      containing `<`). Without a cookie, with a made-up cookie, after `POST /signout`, after the
      session expires, and for a user set to `deleted`, it answers 404. Checked by tests.
- [ ] Session renewal: `resolve_session` more than an hour after `last_seen_at` extends
      `expires_at` and sets `renewed`, and the response re-sets the cookie. Within the hour it
      writes nothing. Checked by tests with injected time.
- [ ] The sixth `POST /signin` for one email within an hour gets 429 and sends no mail, and so
      does the 21st from one client address across different emails. An hour later the email is
      allowed again. `rate_events.key_hash` never equals the raw email or address. Checked by
      tests.
- [ ] An email that does not normalize gets 400. Checked by a test.
- [ ] With any mailer setting unset, or with `LISTEN_SALT` or `PUBLIC_BASE_URL` unset:
      `GET /signin` says sign-in is not open, the other four routes answer 404, and `/feed.xml`,
      `/audio`, `/feedback`, `/listen` and `/admin` behave exactly as before. Checked by tests,
      and by the existing web tests passing unchanged (EI-11).
- [ ] With sign-in on, the feed, audio, chapters, feedback, listen and admin routes still use
      their tokens or signatures, and a session cookie alone does not open any of them. Checked by
      a test.
- [ ] No log record emitted during a whole sign-in flow contains the email, the raw token or its
      hex hash. Checked by a test with `caplog`, the access-log filter included.
- [ ] A `MailError` from the mailer still gives the 200 page and logs the user id. Checked by a
      test with a mailer that raises.
- [ ] `SmtpMailer` sends through `smtplib.SMTP` with STARTTLS and login, and wraps failures in
      `MailError`. Checked by a test that monkeypatches `smtplib.SMTP`. No network.
- [ ] `mailer.from_env` returns `None` unless all four required settings are set, and defaults the
      port to 587. Checked by a test.
- [ ] `add-user` adds an active user, normalizing the email. With `--listener primary` it links
      listener 1. It exits 2 with one line for an invalid email, a taken email, a missing listener
      and a listener that already has a user. Checked by tests in `tests/test_admin.py`, with
      `input` monkeypatched.
- [ ] README updated: "The web service: feed, audio and admin" gains the accounts part (routes,
      settings, unset behaviour, `add-user`).
- [ ] `scripts/test.sh` passes; the report quotes its last line.

## After merge (Peter)
Added to `docs/checklists/after-merge.md` under EAR-54:
- With EAR-53: put `SMTP_USERNAME` and `SMTP_PASSWORD` in SSM, and set `SMTP_HOST` and
  `MAIL_FROM` in `box/docker-compose.box.yml`.
- Run `python -m earbrief.admin add-user --admin --listener primary` on the box with your own
  email.
- At EAR-67: request a link, check that it arrives, that a mail scanner does not spend it, and that
  the cookie survives a browser restart.

## Paid calls
none

## Invariants
- **EI-4:** `/account` and the confirm step give 404 or 400 on any failed credential. A session
  never opens another listener's feed, audio or pages.
- **EI-5:** the public sign-in pages read no listener data, and their answer never shows whether
  an email has an account.
- **EI-8:** link and session tokens are stored only as SHA-256 hashes, looked up by hash and checked
  with `hmac.compare_digest`. Rate-limit keys are keyed hashes. No email, token or hash appears in
  a log line.
- **EI-10:** the migration only adds tables.
- **EI-11:** with the new settings unset, every existing route behaves as today.

## Changes

- After review round 1 (2026-12-02): the spec now (a) sends the sign-in mail in a background task
  after the commit, (b) sets `hide_parameters=True` on the web and admin engines, and (c) cleans up
  `rate_events` per scope. Each needs a test: the commit happens before the send; the app's engine
  has `hide_parameters`; an old event for another key in the same scope is deleted by `allow`. Also
  move the README accounts part below the `GET /` sample bullet's `uv run pytest` line.
