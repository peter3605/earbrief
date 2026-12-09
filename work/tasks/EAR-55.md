# EAR-55: Add the waitlist and invites, capped by active listeners

Story: https://www.notion.so/429074d920fe81ad802ac1f6b22edac7
Depends on: EAR-54 (done)

## Goal
Anyone can join a waitlist, and Peter can invite the next N from /admin, never past
`MAX_ACTIVE_LISTENERS`. Using an invite makes the person an active user with a listener of their own
that does not get episodes until onboarding (EAR-58) starts it. An invite left unused for 14 days
lapses and frees its slot.

## Context to read
- `docs/specs/waitlist.md`: **the contract**. Build exactly this, and report any part you cannot.
- `docs/decisions/0007-waitlist-and-invites.md`: why there are unstarted listeners, what the cap
  counts, why lapsing is computed and why joining sends no mail.
- `docs/specs/accounts.md` and `docs/decisions/0006-accounts-and-sessions.md`: what EAR-54 built.
  Mail goes out in a background task after the commit, and engines set `hide_parameters`.
- `docs/DESIGN.md` §18.1, §18.2, §18.7.
- `src/earbrief/accounts.py`, `src/earbrief/web/app.py` (the sign-in routes, `require_admin_token`,
  `admin_context`, the `/setup` POST pattern), `src/earbrief/listeners.py`, and
  `src/earbrief/admin.py` `add_listener` (the profile row a new listener gets).
- `tests/test_accounts.py`, `tests/test_accounts_probes.py`: the fixtures to reuse (FakeMailer,
  https TestClient, injected time).
- `README.md`, "The web service: feed, audio and admin" (the accounts bullet) and the settings
  table.

## What to build
Everything in `docs/specs/waitlist.md`:
- migration `0023_listener_start.py`, and the `all_listeners` filter
- the new `accounts` functions, plus `activate` and the changes to `request_signin`,
  `resolve_session` and `consume_link`
- `GET/POST /waitlist` with its templates
- the waitlist section on `/admin`, and `POST /admin/invite`
- the `/waitlist` link on `GET /` when it is on
- the `MAX_ACTIVE_LISTENERS` setting on `WebConfig`
- the README

Who may see what:
- `/waitlist` is public when sign-in is on, and 404 when it is off.
- `/admin/invite` needs the admin token; a wrong or missing token gets 404, as `/admin` does today.

The morning run: the one change is that listeners with `started_at` NULL are skipped. Every
existing listener, the primary included, is started by the migration, so if the new code fails,
the primary's episode is as today.

## Out of scope
- Onboarding, feed tokens for new listeners, and starting a listener (EAR-58). Queuing a first
  episode (EAR-59).
- Real account pages and deleting an account (EAR-60). The admin listener view (EAR-66).
- Disposable-email blocking (the design says only if it becomes a problem). CAPTCHA.
- Moving `/admin` to a session. It keeps `ADMIN_TOKEN`.
- Any change to `box/docker-compose.box.yml`.

## Done when
- [ ] Migration 0023 on a database with listeners leaves every existing listener started, and
      `all_listeners` skips a listener whose `started_at` is NULL. A test shows the morning run
      makes no episode for an unstarted listener and still makes the primary's.
- [ ] `POST /waitlist` with a new email adds a `waitlisted` user whose `requested_topics` holds
      only enabled, non-beta keys, deduplicated and in catalog order: an unknown key, a beta key
      (`health`) and a disabled key are dropped. Checked by a test.
- [ ] `POST /waitlist` for an email that is new, already waitlisted, invited, active or deleted
      returns the same 200 page and leaves an existing row unchanged. No mail is sent in any case.
      Checked by a test.
- [ ] `POST /waitlist`: the 4th for one email within an hour and the 21st from one address get
      429; a bad email gets 400; the email text reaching the page is escaped. Checked by tests.
- [ ] With sign-in off: `/waitlist` and `POST /admin/invite` answer 404, `/admin` shows no
      waitlist section, `GET /` has no waitlist link, and the existing tests pass unchanged
      (EI-11). Checked by tests.
- [ ] **Cap:** with `MAX_ACTIVE_LISTENERS=2`, one active user with a listener and three
      waitlisted, inviting 5 invites exactly 1. A second invite then invites 0, says the cap
      stopped it, and sends no mail. An admin user with no listener and an `add-listener`
      listener do not count. Checked by tests.
- [ ] Invite order: never-invited users first, oldest first. A lapsed user comes after them.
      Checked by a test.
- [ ] Each invited user gets exactly one mail through the FakeMailer, sent after the commit, with
      a working `/signin/confirm?t=` link. The stored link is `purpose='invite'`, expires 14 days
      after the invite, and stores only the hash. Checked by a test.
- [ ] **Activation:** posting the invite link to `/signin/confirm`:
      - makes the user `active`, with `activated_at` set and a new listener named
        `listener-<that listener's id>`, unstarted, with a profile row;
      - sets the session cookie.
      Using a sign-in link instead of the invite link does the same, and a second link does not
      make a second listener. Checked by tests.
- [ ] **Lapse:**
      - 14 days and one second after the invite, the link gets 400, `/signin` sends that user no
        mail, `slots` no longer counts them, and `lapse_invites` sets them back to `waitlisted`
        and keeps `invited_at`.
      - At 13 days 23 hours the invite still works.
      - A freed slot can be invited again.
      Checked by tests with injected time.
- [ ] Two `invite_next` calls on two connections at once never exceed the cap. Checked by a test
      with two connections, as `tests/test_accounts_probes.py` does for links.
- [ ] `/admin?t=` with sign-in on shows the slots line, the topic demand counts (topic names with
      counts, highest first) and the waitlist with escaped emails. `POST /admin/invite` with a bad
      `n` (0, 101, "x") gets 400, and with a wrong token gets 404. Checked by tests.
- [ ] `MAX_ACTIVE_LISTENERS` unset or bad means 10 (a bad value logs a warning), and 0 invites no
      one. Checked by tests.
- [ ] No log line contains an email, a token or a token hash during join, invite and activation.
      Checked by a `caplog` test.
- [ ] README updated: the accounts bullet gains the waitlist, invites, cap, lapse and unstarted
      listeners; the settings table gains `MAX_ACTIVE_LISTENERS`.
- [ ] `scripts/test.sh` passes, and the report quotes its last line.

## After merge (Peter)
Added to `docs/checklists/after-merge.md`:
- At launch (EAR-67), with mail on: join the waitlist from a phone, invite yourself from /admin,
  check that the invite mail arrives and the link activates you, then check the slots line.
- Later: set `MAX_ACTIVE_LISTENERS` from EAR-47's cost per listener.

## Paid calls
none

## Invariants
- **EI-4:** a new listener's rows are created only for that listener. `/admin/invite` needs the
  admin token, and a wrong one gets 404.
- **EI-5:** `/waitlist` reads no listener data and gives the same answer for every email.
- **EI-8:** invite tokens are stored hashed. Emails, tokens and hashes stay out of logs, and rate
  limits use keyed hashes.
- **EI-10:** the migration only adds a column.
- **EI-11:** with sign-in off, nothing new appears. With `MAX_ACTIVE_LISTENERS` unset, the cap is
  10. Existing listeners keep getting episodes.

## Changes

- After review round 1 (2026-12-02): /admin's waitlist is bounded. `accounts.waitlist` takes a
  `limit`, the route passes `WAITLIST_SHOWN = 200`, the new `waitlist_count` heads the list
  "Waiting (N)", and the page says "showing the first 200" when N is larger. One test: with limit
  2 and three people waiting, the first two come back in invite order and the count is 3. Spec and
  decision 0007 updated.
