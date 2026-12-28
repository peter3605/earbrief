# 0012: Account pages

Date: 2026-12-03. Story: EAR-60. Spec: `docs/specs/account-pages.md`.

## Decision

- **EAR-60 is split in two.** EAR-60 builds the account pages and moves `/feedback` and `/listen`
  to the session; EAR-60b builds account deletion (`docs/specs/account-deletion.md`). Deletion
  touches every listener table, a new `retired_spend` table, the audio files and an apps-infra
  change, so it is its own reviewable change. The story goes In Review when both are done.
- **Logic lives in `src/earbrief/account.py`**, not in routes (§18.11), so the iOS API (EAR-B26)
  calls the same functions.
- **The feed link cannot be shown again; it can be replaced.** Only token hashes are stored. The
  account page offers a new link, shown once, with the old one working for the existing 7-day grace,
  so a podcast app keeps working while the user updates it. Storing raw or encrypted tokens to
  "show" the current one was rejected.
- **`/feedback` and `/listen` take either the token or the session.** A present `t` always decides
  (an invalid one is 404, with no fallback to the session), so an old link never shows a different
  listener's page. Show notes keep their `?t=` links for now: a podcast app's in-app browser is
  rarely signed in. Ending the token links is a later decision for Peter, logged in
  `work/BLOCKED.md`.
- **A same-origin check on session POSTs.** `SameSite=Lax` already blocks cross-site POSTs in
  current browsers; an `Origin` check is a cheap second guard now that session forms can change
  rules and (in EAR-60b) delete an account. A missing `Origin` is allowed, so older clients work.
  Amended by 0032 (`Origin: null` on our own forms).
- **Adding rules is rate-limited** like onboarding (5 an hour), because each add is a model call.
- **Topics are stored but do not change ranking yet** (decision 0010). The page says "Topics saved."
  and promises nothing about tomorrow's episode.
