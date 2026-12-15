# EAR-64-ci: shellcheck in CI fails on box/deploy-box.sh

Story: EAR-64 (https://www.notion.so/429074d920fe819f92f4d32e1968868a)
Depends on: EAR-64 (362e15c)

## Goal
CI's `build` job (step "Shellcheck the deploy script", run 48381209707) fails with SC2015 (info) at
`box/deploy-box.sh` lines 235 and 247: `A && B || C` chains in step 0b. CI's shellcheck is newer
than the local one, which passed. Make the script clean under CI's shellcheck without changing
behaviour.

## What to build
Rewrite those two chains (and any other `&& ... ||` chain in step 0b) as explicit `if` blocks with
the same order and outcomes. No `# shellcheck disable` directive. Do not change anything else.

## Done when
- [ ] No `cmd && cmd || cmd` chain left in step 0b; local `shellcheck box/deploy-box.sh` clean.
- [ ] Behaviour unchanged: `scripts/test.sh tests/test_deploy_box.py tests/test_staging.py` passes
      with no test edited.

## After merge (Peter)
none

## Paid calls
none

## Invariants
EI-11: the unconfigured path and the failure path must behave exactly as before; the existing
tests prove it.
