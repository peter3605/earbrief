# EAR-47c: Set GLOBAL_DAILY_SPEND_CENTS=300 on the box (part of EAR-47; the story stays blocked)

Story: https://app.notion.com/p/429074d920fe81c49387c9ba9eec6390
Depends on: none

## Goal
Production gets a global daily spend cap of 300 cents, Peter's answer of 2026-12-10
(`work/BLOCKED.md`, "EAR-47: the global spend cap, 300 cents?"). With one listener at about 20
cents a day it never binds; it is a guard for launch. The code default stays unset (no cap).

## Context to read
- `work/BLOCKED.md`, the EAR-47 entry and its Answer.
- `box/docker-compose.box.yml`: the `worker` service (comment at ~121-123) and the `tick` service.
- `src/earbrief/run.py` ~160-180: how the value is read (positive integer, else warning and no cap).
- `tests/test_delivery_tick.py::test_the_box_compose_has_the_two_hourly_services_and_sets_no_flag`:
  `tick`'s environment must equal `worker`'s.
- `tests/test_public_site_claims.py::test_no_page_claims_a_global_spend_cap_while_the_box_sets_none`:
  written to fail once the box sets the cap ("drop this test's premise").
- `README.md` lines ~1463 (settings table) and ~1530 (EAR-47 measured section).

## What to build
1. `box/docker-compose.box.yml`: `GLOBAL_DAILY_SPEND_CENTS: "300"` in both `worker` and `tick`
   environments. Replace the comment "GLOBAL_DAILY_SPEND_CENTS stays unset until then." with one
   short comment for the cap: 300 cents a date across all listeners, Peter 2026-12-10, from EAR-47's
   one-listener numbers (about 20 cents a run); it is a launch guard and is re-measured after launch.
2. `tests/test_public_site_claims.py`: the spend-cap test's premise is gone, by Peter's decision.
   Replace it, do not just delete it: assert that the box sets `GLOBAL_DAILY_SPEND_CENTS` to a
   positive integer in both `worker` and `tick` (parse the YAML), so removing the cap again is
   caught. Pages are now allowed, not required, to mention the cap; do not change any page.
3. `README.md`: the settings row says the box sets 300 (Peter, 2026-12-10); the EAR-47 section's
   "proposed 300, for Peter to decide ... not set" becomes "set to 300 on the box (Peter,
   2026-12-10)". The code default in the table stays "none: no global cap".
4. Run `scripts/test.sh tests/test_public_site_claims.py tests/test_delivery_tick.py tests/test_deploy_box.py tests/test_legal_pages.py tests/test_run.py`
   (drop any path that does not exist; add any other test that reads the compose file:
   `grep -rln docker-compose.box tests`).

## Out of scope
`src/` (no code default changes), `LISTENER_CONCURRENCY`, `MAX_ACTIVE_LISTENERS`, public pages,
other services, the orchestrator's files (`docs/checklists/`, `work/`).

## Done when
- [ ] `worker` and `tick` both set `GLOBAL_DAILY_SPEND_CENTS: "300"`, and the tick/worker
  environment-equality test still passes: `tests/test_delivery_tick.py`.
- [ ] A test fails if the box stops setting a positive `GLOBAL_DAILY_SPEND_CENTS` in either service:
  `tests/test_public_site_claims.py`.
- [ ] README's settings row and EAR-47 section say the box sets 300.
- [ ] Narrowed `scripts/test.sh` run passes; quote its last line.

## After merge (Peter)
None new; the orchestrator rewords the EAR-56 and EAR-47 items in `after-merge.md`.

## Paid calls
none

## Invariants
EI-11: unset still means no cap in code; the box now sets a valid value. A value of 300 can only
stop listener episodes after the primary's (decision 0008), never the primary's own run.
