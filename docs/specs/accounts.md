# Spec: accounts, sign-in links and sessions

For EAR-54. Builds DESIGN §18.2 and §18.3; decision `docs/decisions/0006-accounts-and-sessions.md`
records the choices below that later stories rely on. The design wins where this file differs.

## Tables (migration `0022_accounts.py`)

Exactly as DESIGN §18.2, plus one table for rate limits. All additive; `downgrade` drops them.

```sql
users (
  id bigserial PRIMARY KEY,
  email text NOT NULL UNIQUE CHECK (email = lower(btrim(email))),
  status text NOT NULL CHECK (status IN ('waitlisted','invited','active','deleted')),
  listener_id bigint UNIQUE REFERENCES listeners(id),
  is_admin boolean NOT NULL DEFAULT false,
  requested_topics text[] NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  invited_at timestamptz,
  activated_at timestamptz
)
signin_links (
  token_hash bytea PRIMARY KEY,
  user_id bigint NOT NULL REFERENCES users(id),
  purpose text NOT NULL CHECK (purpose IN ('signin','invite')),
  expires_at timestamptz NOT NULL,
  used_at timestamptz
)
sessions (
  token_hash bytea PRIMARY KEY,
  user_id bigint NOT NULL REFERENCES users(id),
  kind text NOT NULL CHECK (kind IN ('web','api')),
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL,
  last_seen_at timestamptz NOT NULL
)
rate_events (
  scope text NOT NULL,          -- 'signin_email' | 'signin_ip' (later forms add scopes)
  key_hash text NOT NULL,       -- listens.keyed_hash(LISTEN_SALT, value); never the raw value
  at timestamptz NOT NULL
)
CREATE INDEX ON rate_events (scope, key_hash, at);
CREATE INDEX ON signin_links (user_id);
CREATE INDEX ON sessions (user_id);
```

EAR-54 writes only `signin` links and `web` sessions; `invite` (EAR-55) and `api` (EAR-B26) are
allowed now so those stories need no constraint change.

## Module `src/earbrief/accounts.py`

Service functions, no FastAPI imports (the iOS API calls the same ones, DESIGN §18.11). Time is
injected (`now`). Tokens are `secrets.token_urlsafe(32)` (32 random bytes); only
`hashlib.sha256(token.encode()).digest()` is stored. A token is found by its hash, then the stored
hash is checked with `hmac.compare_digest` (EI-8). Neither the token nor its hash is ever logged;
log lines name the user id, never the email.

| Function | Contract |
|---|---|
| `normalize_email(raw) -> str \| None` | Strip and lowercase. `None` unless it has exactly one `@` with text on both sides, no whitespace, and is at most 254 characters. |
| `add_user(conn, email, *, status, is_admin=False, listener_id=None, now) -> int` | Insert a user; `AccountError` if the email exists. Sets `activated_at` when status is `active`. |
| `request_signin(conn, email, *, now) -> str \| None` | If a user with that email has status `active` or `invited`, insert a `signin` link expiring at `now + 15 minutes` and return the raw token; otherwise `None`. |
| `consume_link(conn, token, *, now) -> int \| None` | In one statement, mark the link used if it exists, is unused, is unexpired and its user is `active` or `invited`; return the user id, else `None`. A second call with the same token returns `None`. |
| `create_session(conn, user_id, *, kind="web", now) -> str` | Insert a session expiring at `now + 30 days`; return the raw token. |
| `resolve_session(conn, token, *, now) -> SessionUser \| None` | The session's user if the session is unexpired and the user is `active` or `invited`, else `None`. If `last_seen_at` is more than one hour old, set it to `now` and extend `expires_at` to `now + 30 days` (renewed on use, DESIGN §18.3), and say so in the result so the cookie is re-set. |
| `end_session(conn, token) -> None` | Delete the session row. Unknown tokens are ignored. |
| `allow(conn, scope, key_hash, *, limit, window, now) -> bool` | Record one event for `(scope, key_hash)` and return whether the count inside `window` (this one included) is at most `limit`. Deletes every event in `scope` older than `window` (not only this key's), so one-off keys do not accumulate. |

`SessionUser` is a frozen dataclass: `user_id`, `email`, `status`, `listener_id`, `is_admin`,
`renewed`.

## Mailer `src/earbrief/mailer.py`

- `Mailer` protocol: `send(to: str, subject: str, body: str) -> None`. Plain text only.
- `SmtpMailer(host, port, username, password, sender)`: `smtplib.SMTP(host, port, timeout=10)`,
  `starttls()`, `login`, `send_message`. Errors propagate as `MailError`.
- `FakeMailer`: appends `(to, subject, body)` to `.sent`; tests use it. Never sends anything.
- `from_env() -> Mailer \| None`: an `SmtpMailer` only when `SMTP_HOST`, `SMTP_USERNAME`,
  `SMTP_PASSWORD` and `MAIL_FROM` are all set (`SMTP_PORT` defaults to 587); otherwise `None`.

## Web

`WebConfig` gains `mailer: Mailer | None` (from `mailer.from_env()`). **Sign-in is on** only when
`mailer`, `listen_salt` (the rate-limit key) and `public_base_url` (the link's host) are all set.
When it is off, `GET /signin` says sign-in is not open yet and every other route below answers 404.
Nothing else changes with it off (EI-11).

| Route | Behaviour |
|---|---|
| `GET /signin` | Form with one `email` field, posting to `/signin`. |
| `POST /signin` | Rate limits first, before any user lookup, so the answer never depends on whether an account exists: `signin_email` 5 per hour keyed by the normalized email (the raw input if it does not normalize), and `signin_ip` 20 per hour keyed by the client address (`request.client.host`). Over either: 429 with a "too many attempts, try again later" page, no mail. An email that does not normalize: 400 with the form and an error. Otherwise call `request_signin`; if it returns a token, mail `{PUBLIC_BASE_URL}/signin/confirm?t=<token>` with a subject "Your Earbrief sign-in link" and a body saying it works once, for 15 minutes. Always answer 200 with the same "check your email" page. The mail is sent **after the response's transaction commits** (a FastAPI background task), never inside the request, so the answer's timing does not depend on whether an account exists and the link row exists before the mail leaves. A `MailError` is logged with the user id. |
| `GET /signin/confirm?t=` | Does **not** use the link (mail scanners fetch links): renders a page with one button that posts `t` to `/signin/confirm` in a hidden field. No validity check here. |
| `POST /signin/confirm` | `consume_link`; on success `create_session`, set the cookie and 303 to `/account`. On failure 400 with "this link has expired or was already used" and a link to `/signin`. |
| `POST /signout` | `end_session` for the cookie's token (if any), delete the cookie, 303 to `/`. |
| `GET /account` | Needs a session. Shows "Signed in as <email>" and a sign-out button. EAR-60 replaces it with the real account pages. Without a valid session: 404 with a short body linking to `/signin` (EI-4: a failed credential is a 404). |

- **Cookie:** `earbrief_session`, value the raw session token, `HttpOnly`, `Secure`,
  `SameSite=Lax`, `Path=/`, `Max-Age` 30 days. Re-set with a new `Max-Age` when `resolve_session`
  renews. Always `Secure`, so local testing goes through `https://` (TestClient's
  `base_url="https://testserver"`).
- **One dependency** reads the session: `current_user(request, conn, now) -> SessionUser | None`.
  Session pages use it. `/feed.xml`, `/audio` and `/chapters` keep their token and signature
  unchanged, and `/feedback`, `/listen`, `/admin` and `/setup` keep their `t=` tokens for now
  (EAR-60 moves the reading pages to the session).
- **Engines:** every engine the web app or `admin` creates sets `hide_parameters=True`, so a database error never puts an email or token hash into a traceback.
- **Logs:** the link carries its token as `t=`, so the app's access-log filter (EAR-62a) and the
  Caddy filter (`docs/checklists/apps-infra/EAR-62.md`) already redact it. The confirm POST carries
  it in the body. No log line contains an email, a token or a token hash.

## Admin command

`python -m earbrief.admin add-user [--admin] [--listener primary|<id>]` reads the email from a
prompt (`input()` on a terminal; never an argument, so it stays out of shell history), normalizes it,
and adds an `active` user linked to that listener (`primary` is listener 1). Exit 2 with one line
if the email is invalid or taken, the listener does not exist, or it already has a user. Without
`--listener` the user is `active` with no listener (an admin who only signs in).

## Settings

| Name | Where | Default | Meaning |
|---|---|---|---|
| `SMTP_HOST` | box compose | unset | SES SMTP endpoint. Unset: no mail, sign-in off. |
| `SMTP_PORT` | box compose | 587 | STARTTLS port. |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | SSM | unset | SES SMTP credentials. |
| `MAIL_FROM` | box compose | unset | The From address (an SES-verified identity). |

The box compose file is not changed in EAR-54: setting these is Peter's step with EAR-53 (SES),
listed in `docs/checklists/after-merge.md`.
