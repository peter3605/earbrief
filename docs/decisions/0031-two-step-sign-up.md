# 0031: Sign-up in two steps

Date: 2026-12-25. Story: EAR-B44. Changes the flow in decision 0010. Contract: `docs/specs/onboarding.md`.

## Decision

- **Step 1 asks everything and does the work.** Topics, free text and time zone are one form; its button
  makes the episode. Step 2 only hands over the private link. This is what the picture shows, and it
  means no half-finished answers to store: no draft table, no migration.
- **The time zone is on step 1,** although the picture draws it on step 2. The first episode is dated and
  scheduled when step 1 is sent, so asking afterwards would be too late. Step 2 says which zone is set.
- **One text box.** "Less celebrity news" goes in the same box as "More about batteries". The model that
  reads it already separates the two. The API keeps its two fields.
- **The preview is honest.** It shows what was picked, not a running order: it says the day's news decides
  what makes it in, and gives no length.
- **Card text and colour live in `config/topics.yaml`,** next to the topic, as optional display fields.
  The topic's `description` seeds each listener's profile, so it is not shortened to fit a card.
- **The old `/onboarding/about` redirects** and writes nothing.

## Consequence

The web has no OPML import between this story and EAR-B46. The two must be merged together.

## Rejected

- **Step 1 saves topics and step 2 does the rest:** the model call would then sit behind "choose an app",
  and the link cannot be shown before the listener is started.
- **A database column for card text:** a migration for words only one page reads.
