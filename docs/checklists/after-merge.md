# After merge: what only Peter can check or do

The loop builds and tests everything it can locally. These are the steps that need production, a
real device, real email, a real morning, or an AWS change. The orchestrator adds to this file as
stories finish; work through it after merging, in story order.

Format: `- [ ] EAR-NN: what to do or check, and what "good" looks like`.

## Before or at merge

- [ ] EAR-38: confirm the proposed trust score (0.80, outlet class default) for the new sports outlet(s) in `config/sources.yaml`.

## After deploy

- [ ] EAR-40: add `/earbrief/MEDIA_SIGNING_KEY` and redeploy (`docs/checklists/apps-infra/EAR-40.md`). Then: the feed's enclosure URLs end in `?s=…`; the newest episode still plays in Apple Podcasts and on `/listen`; `curl -s -o /dev/null -w '%{http_code}\n' https://earbrief.peterho.dev/audio/<id>.mp3` prints 404, and the same with the feed's `?s=…` appended prints 200.

- [ ] EAR-37: the next episode's notes in Apple Podcasts start with "Rate this episode" and "Play in the browser"; tapping the first opens that episode's feedback page.
- [ ] EAR-43: the first morning after deploy, listen: the open says the date and the sections coming and hands off ("We start in ..."); every story starts "In <section>:"; the lead is a multi-source story and says why it matters. If the open sounds templated ("Good morning. It's ..., and this is your briefing."), the model's open failed the check: `docker compose logs` on the run shows the reason.
- [ ] EAR-62a: `docker logs --since 1h earbrief-api` (on the box) shows access lines starting `- - "GET ...`, with `t=REDACTED` on feed requests and `s=REDACTED` on audio, and no client IP or token anywhere.
- [ ] EAR-65: if you agree, apply `docs/checklists/apps-infra/EAR-65.md` (an S3 rule that expires `episodes/` after 90 days; it reverses the "archive is the point" comment in `earbrief.tf`). The morning after deploy, the worker log has the audio cleanup summary line, and after a week `du -sh /opt/earbrief/audio/segments` has stopped growing.

- [ ] EAR-45: read the DESIGN.md v0.3 diff (your document; the loop edits it only in EAR-45 and EAR-46). Note G2: the 70% target now applies to the thumbs-up share of rated segments (the old measure could not be counted); confirm or change the target. After deploy, the demo page at https://earbrief.peterho.dev shows step 8 as thumbs and episode-level fetches.

- [ ] EAR-46: read DESIGN.md §18 (the public product, v0.4) and the §2 non-goals: it is your document and the design EAR-54 to EAR-66 and Phase C build against.

## Later (needs days of data)

- [ ] EAR-38: on the first Monday after deploy, `python -m earbrief.admin why --date <that Monday> --grep <an NFL team>` shows at least one eligible NFL game story (outcome not `single_source`).
