# 0010: Onboarding

Date: 2026-12-03. Story: EAR-58. Spec: `docs/specs/onboarding.md`. Topic changes after sign-up: decision 0035.

## Decision

- **Three pages, not four.** The design lists four steps. The typed text and the OPML upload are
  both optional, and they feed the same seed call, so they share one page ("In your own words").
  The profile is seeded once, from everything at once, through the path `/setup` already uses. It
  is never re-seeded halfway through.
- **The catalog choice seeds the profile now. Filtering the ranking by topic comes later.** Chosen
  topics are stored in `listener_topics`. Their names and descriptions open the seed text, so they
  shape the profile embedding and the exploration priors, through `profile.interpret_setup`'s
  existing mapping onto story topics. Making the ranking read `listener_topics` directly would
  change what every listener hears, and it needs its own story and tests. The ranking works from
  the seeded profile and rules until then.
- **Beta topics are left out of onboarding.** Peter allowed either showing health as "FDA
  approvals and recalls" or leaving beta topics out. Leaving them out needs no wording rule, and it
  cannot drift when the catalog changes. `local` topics (the DC traffic and weather segment) stay
  Peter-only (§18.12). Region topics with real sources (DC local news) are offered, opt-in, and
  never pre-checked.
- **The feed link is shown once, in the response that creates it.** Only the token's hash is
  stored, so the subscribe page is rendered directly by the POST that issues the token, with
  `no-store`. A later visit offers a new link, which replaces the old one, instead of showing the
  old one again. EAR-60's account page owns the feed link after this.
- **The listener starts when onboarding finishes.** From then on the morning run includes them.
  A user who abandons onboarding never costs a morning-run episode.
- **A model failure never blocks onboarding.** The `/setup` failure rules apply. The listener can
  refine their profile later (EAR-60), and ratings teach the rest.
- **No CSRF token.** The session cookie is `SameSite=Lax`, so a cross-site POST carries no session.
  Every onboarding POST needs a session, and nothing here is reachable through a GET that changes
  state.
- **The model calls are rate-limited per user** (5 an hour), because each submit costs a parse and
  an embedding.
