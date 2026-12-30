# EAR-B57-ci: The page render script misses the import's new transactions

**Story:** EAR-B57 (CI fix round) · **Depends on:** none

## Goal
CI is green again. `scripts/render-pages.py` renders every page inside one rolled-back transaction.
EAR-B57 moved `POST /account/mix/shows` onto a new dependency, `get_transactions`
(`src/earbrief/web/app.py`), which the script does not override. So the route opens the real engine,
does not see the script's uncommitted user, and `account_mix_imported` renders as 404, not 200.
Production is not affected by this: both dependencies use the real engine there.

## Context to read
- `scripts/render-pages.py`: `render`, where `get_conn` and `get_tx` are overridden
- `tests/test_api.py` lines 60-70: how the tests override `get_transactions`
- `docs/decisions/0037-import-transactions.md`

## What to build
1. Override `get_transactions` in `scripts/render-pages.py` with the script's own connection, the way
   `tests/test_api.py` does. Check the `no_feed` app and any other app the script makes get it too.
2. Look for any other script or test helper that overrides `get_tx` and posts to
   `/account/mix/shows` without overriding `get_transactions`; fix it the same way, or say none.

## Out of scope
Application code under `src/`. Changing, narrowing or deleting any test. The uncommitted iPhone work
(`ios/`, `scripts/ios-screens.sh`, `docs/screens/`) and everything in `docs/`: another story's.

## Done when
- [ ] `test_each_page_is_rendered_with_its_intended_status_and_content` passes unchanged
- [ ] The rendered import page is the success page, and rendering leaves no rows behind in the database
- [ ] `scripts/test.sh tests/test_web_layout.py tests/test_web_layout_probes.py tests/test_remaining_pages.py tests/test_import_transactions.py tests/test_your_mix.py` ends `== all checks passed`

## After merge
none

## Paid calls
none

## Invariants
EI-4, EI-8
