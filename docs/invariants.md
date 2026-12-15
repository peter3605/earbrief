# Invariants

Rules that are never traded off, for any story, by any agent. They come from `docs/DESIGN.md`,
`CLAUDE.md` and how production runs. A task that cannot be done without breaking one stops and
asks Peter. Changing this file is Peter's decision.

| ID | Rule |
|---|---|
| EI-1 | **Credibility is code.** The allowlist, the single-source rule, claim typing and citation-chain collapsing (design §3) are enforced by deterministic code, never left to a prompt. No change loosens one, or a threshold, a trust score or a default that feeds one, without Peter's approval. |
| EI-2 | **Grounding before voicing.** Every story segment that airs has passed the grounding checks (design §7, stage 5). A segment that fails is dropped and the episode runs shorter; nothing ungrounded is voiced. |
| EI-3 | **No paid calls in tests or CI.** The suite uses fake providers, recorded replies and mocked HTTP. The only paid call the loop makes is `scripts/record-replies.sh`. |
| EI-4 | **Listeners are isolated.** No feed, page, file, email, log line or API response ever shows one listener's episodes, interests, rules, ratings, email address or listening to anyone else. Every query for per-listener data is scoped by `listener_id`, and every private route checks its credential and answers 404 when it fails. Amended by Peter, 2026-12-06: on `/api/v1` only, a missing, expired or invalid bearer token answers 401 with `WWW-Authenticate: Bearer`; a valid token asking for another listener's data still gets 404. |
| EI-5 | **Public pages read no listener data.** The public site renders from checked-in files and the request's own form input only. |
| EI-6 | **Runs are idempotent and resumable.** Re-running a published `(listener, date)` changes nothing; stages checkpoint so a failed stage resumes without redoing paid work. |
| EI-7 | **Sources are read, not scraped.** Nothing fetches beyond what a feed or an email carries. `raw_items` is append-only. Feeds and pages carry summaries and links, never full article text. |
| EI-8 | **Secrets stay secret.** No secret, token, magic link, raw IP or user agent in the repo, a log, an error page, a template or a report. Tokens and session ids are stored as hashes and compared in constant time; IPs and user agents only as keyed hashes. |
| EI-9 | **Every paid stage has a budget.** A spend cap is checked before each paid call; no code path calls a provider without one. |
| EI-10 | **Production is Peter's.** No agent runs AWS, Terraform or SSH, pushes to `main`, merges, or applies anything to production. Migrations only add, keep existing rows valid, and downgrade cleanly, because they run on a live database at deploy. |
| EI-11 | **The morning comes first.** With every new setting unset, the feed and the morning run behave exactly as before; a failure in new code never stops the primary listener's episode from publishing. |
