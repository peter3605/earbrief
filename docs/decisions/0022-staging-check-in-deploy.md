# 0022: Staging is a fake-provider morning inside the deploy, before production is touched

Date: 2026-12-09. Story: EAR-64. Spec: `docs/specs/staging.md`.

## Context

A merge to `main` goes straight to the production box (`image.yml` → `earbrief-deploy` SSM document
→ `deploy.sh`). Once other people's mornings depend on it, a deploy that breaks the run means an
empty feed for everyone. The story asks for a staging stack on the same box (same image, its own
`earbrief_staging` database on the shared RDS instance, fake LLM and TTS), one morning run there, and
promotion only if it publishes. Cost must stay near zero, and the staging web runs only during the
check. The loop cannot change AWS or apps-infra; Peter applies that part.

## Decision

- **The check lives in `deploy.sh`, as a new step between extracting the deploy files (step 0) and
  rendering production's `.env` (step 1).** The existing `earbrief-deploy` document and the
  workflow's one SSM call stay; nothing in production (its `.env`, schema, containers, timers) is
  touched until the check passes. A second SSM document and a workflow-level gate were rejected:
  more infra, and two round trips that can disagree about which SHA passed.
- **Staging is on exactly when SSM has `/earbrief/staging/DATABASE_URL`.** The box role already
  reads `/earbrief/*`, and `get-parameters-by-path` without `--recursive` does not return the
  `staging/` children into production's `.env`, so no IAM change is needed. Unset: the deploy
  behaves exactly as today, with a one-line notice (EI-11). Set: every staging failure, including
  an SSM read error, stops the deploy.
- **Each check starts from an empty schema.** A rerun of a published date changes nothing and still
  prints `status=published` (EI-6), so a persistent staging database would prove nothing on the
  second deploy of a day. The check drops and recreates the `public` schema of the staging
  database, migrates from zero (which also seeds the primary listener, migration 0017), runs
  today's morning, and verifies the feed. The reset refuses unless it is told it is staging and the
  database name ends in `_staging`, so it can never be pointed at production. Migrations against
  production-shaped data are not tested by this; step 3 of the deploy still runs them on
  production after the check, with the old web serving if they fail.
- **Fake providers are forced in the staging compose file's `environment`,** which beats `env_file`,
  so no SSM value can make staging spend (EI-3, EI-9). The local segment is off and the staging
  worker's `NTFY_TOPIC` is blank. Feeds are fetched live, as in production: free, and the realest
  test of ingest. A day where every feed is empty fails the check (`stage=script`); the escape
  hatch below covers it.
- **A separate compose file and project** (`box/docker-compose.staging.yml`, project
  `earbrief-staging`): no `container_name`, not on `edge`, audio in a named volume that the check
  removes, the web container started for the probe and removed after it.
- **The alert on failure** is an ntfy push with production's `NTFY_TOPIC`, read from SSM by
  `deploy.sh` and handed to a one-shot container by name, never in argv.
- **Escape hatch:** a file `/opt/earbrief/staging/SKIP_ONCE` makes the next deploy skip the check
  with a loud notice and deletes the file. For a day when live feeds are empty or staging's
  database is down and a fix must ship.

## Consequences

- A deploy takes a few minutes longer; the SSM document's 900 s timeout goes to 1800 s (apps-infra
  patch), and the workflow waits up to 1860 s.
- The production web never stops for staging. Staging's worker briefly shares the box's 2 GB with
  production; it uses fake providers and no ffmpeg-heavy real audio, so it is light.
