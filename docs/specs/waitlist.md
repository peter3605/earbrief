# Spec: waitlist, invites and the active-listener cap

For EAR-55. Builds DESIGN §18.1, §18.2 (activation) and §18.7 (active listeners) on top of
`docs/specs/accounts.md`. Decision `docs/decisions/0007-waitlist-and-invites.md` records the choices
later stories rely on. The design wins where this file differs.

## Schema (migration `0023_listener_start.py`)

```sql
ALTER TABLE listeners ADD COLUMN started_at timestamptz DEFAULT now();
```

Existing listeners get the migration's time, so they are started. `listeners.create` (and so
`admin add-listener`) is unchanged and its listeners are started as they are inserted. A
listener made by activation is inserted with `started_at = NULL` explicitly. **The morning run
builds episodes only for started listeners:** `listeners.all_listeners` adds
`WHERE started_at IS NOT NULL`. EAR-58 sets `started_at` when onboarding finishes. No other
table changes: `users`, `signin_links` (`purpose = 'invite'`) and `rate_events` already exist.

## Rules

- `INVITE_DAYS = 14`. An invite is **live** while `status = 'invited'` and
  `invited_at > now - 14 days`. A user whose invite is no longer live is treated as waitlisted
  everywhere, even before `lapse_invites` has rewritten the row.
- **Taken slots** = users with `status = 'active' AND listener_id IS NOT NULL`, plus live invites.
  An admin user with no listener, and listeners with no user (`add-listener`), do not count.
- **Free slots** = `max(0, MAX_ACTIVE_LISTENERS - taken)`.

## Module `src/earbrief/accounts.py` (additions)

| Function | Contract |
|---|---|
| `join_waitlist(conn, email, topics, *, now) -> None` | Insert a `waitlisted` user with `requested_topics` set to `topics`, keeping only keys that are enabled, non-beta topics, without duplicates, in catalog order. If the email already exists, in any status, change nothing. |
| `lapse_invites(conn, *, now) -> int` | Set every invited user whose invite is no longer live back to `waitlisted` and return how many. Keep `invited_at`, which is history and orders the waitlist. |
| `slots(conn, *, cap, now) -> Slots` | A frozen dataclass: `cap`, `active`, `invited` (live), `free`. |
| `invite_next(conn, n, *, cap, now) -> list[Invite]` | First take `pg_advisory_xact_lock` on a constant for invites, so two admins cannot pass the cap. Call `lapse_invites`. Then pick up to `min(n, free)` waitlisted users: never-invited users first, then by `created_at`, then by `id`. For each, set `status = 'invited'` and `invited_at = now`, and insert an `invite` link expiring at `now + 14 days`. Return `Invite(user_id, email, token)`. With `n < 1` or no free slots it does nothing. |
| `waitlist(conn, *, now, limit) -> list[WaitlistEntry]` | Waitlisted users, plus invited users whose invite has lapsed, in invite order: `user_id`, `email`, `requested_topics`, `created_at`, `invited_at`. `limit` keyword (required by the web route: `WAITLIST_SHOWN = 200`). |
| `waitlist_count(conn, *, now) -> int` | How many people `waitlist` would return without a limit. |
| `topic_demand(conn) -> list[tuple[str, str, int]]` | For each topic key that waitlisted users requested: `(key, name, count)`, highest count first. |

**Changes to EAR-54 functions:**

- `request_signin` and `resolve_session` accept an invited user only while the invite is live.
- `consume_link` accepts a link of either purpose. When its user is `invited` with a live invite,
  the same transaction activates them through `activate(conn, user_id, *, now)`:
  - Insert a listener named `listener-<id>`, where `<id>` is the new listener's own id from
    `nextval` on the listeners id sequence, with `started_at = NULL`.
  - Insert its unseeded `profile` row, as `add-listener` does.
  - Set the user to `active`, with `listener_id` and `activated_at`.
- No feed token is made at activation: its raw value can be shown only once, so EAR-58 makes it on
  the subscribe step. A user who is already active is not activated again.
- A sign-in link used by an invited user activates them too, so a lost invite email is not a dead
  end. Activation never checks the cap, because the invite already holds the slot.

## Web

Waitlist, invites and their admin part are on only when sign-in is on (EAR-54: mailer,
`LISTEN_SALT`, `PUBLIC_BASE_URL`). With sign-in off, `/waitlist` answers 404 and `/admin` shows no
waitlist section. Merging therefore opens nothing in production (EI-11).

| Route | Who | Behaviour |
|---|---|---|
| `GET /waitlist` | public | Form: `email`, plus one checkbox `topics` for each enabled, non-beta topic, by `name`, in catalog order. |
| `POST /waitlist` | public | Rate limits come first, before any lookup: `waitlist_email` 3 per hour, keyed by the normalized email (or the raw input), and `waitlist_ip` 20 per hour, keyed by the client address. Over either: 429. An email that does not normalize: 400 with the form. Otherwise `join_waitlist`, then always the same 200 "you're on the list" page, whether the email was new, already waitlisted, invited, active or deleted (EI-5). No mail is sent. |
| `GET /admin?t=` | admin token | When on, adds a section showing the slots line ("N of CAP places taken: A active, I invited, F free"), the topic demand counts, the waitlist headed "Waiting (N)" from `waitlist_count`, showing the first 200 and saying so when N is larger (email, requested topic names, joined date, "invited before" when `invited_at` is set), and a form to invite the next N (default 1) that posts to `/admin/invite?t=`. |
| `POST /admin/invite?t=` | admin token | Field `n` (an integer from 1 to 100, otherwise 400). Runs `invite_next`, then in a background task after the commit, as with sign-in, mails each invite. The subject is "Your Earbrief invite" and the body gives the link `{PUBLIC_BASE_URL}/signin/confirm?t=<token>` and says it works once within 14 days. Then 303 to `/admin?t=<token>#waitlist`. The flash text (a query flag or a short page) says how many were invited, and that the cap stopped the rest when `n > free`. A `MailError` is logged with the user id; the invite stands, and the person can still use `/signin`. |

Rows written: `/waitlist` writes one `users` row and two `rate_events` rows. `/admin/invite`
changes only the invited users' rows and their links. Neither route reads listener data.

`GET /` (the public index) gains one link to `/waitlist` when it is on; EAR-61 rebuilds the page.

## Settings

| Name | Where | Default | Meaning |
|---|---|---|---|
| `MAX_ACTIVE_LISTENERS` | box compose | 10 | The cap above. An unset value, or one that is not a non-negative integer, means 10, with a warning on a bad value. 0 stops all invites. |

EAR-47's measured cost per listener should replace the default; `after-merge.md` "Later" lists it.
