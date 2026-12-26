# EAR-B44 review report

Verdict: PASS (round 2; round 1 was CHANGES)
Summary: The right change: one POST does the work through the shared `submit_about`, the route stays thin and
refusals write nothing. The four round 1 items are fixed. Reviewed by reading; I ran no suite in either round.

## Round 1 findings
- [Should fix, FIXED] web/app.py `refuse`: a refused zone left nothing selected, so the browser picked Africa/Abidjan.
- [Should fix, FIXED] onboarding_subscribe.html: with links off, a later visit said "shown once" and offered a link.
- [Should fix, FIXED] topics.py: a malformed `config/sections.yaml` gave a traceback, not a `TopicsError`.
- [Should fix, FIXED] _topic_fieldsets.html:1: the comment said onboarding shares it.
- [Note] Tester's second finding: no change needed. The run goes on without a catalog and uses it only to refresh
  the `topics` table, so the episode is unaffected (EI-11).
- [Note] web/app.py: the listener row is locked before the model call, so a double submit waits and makes no second
  paid call. Only an unstarted listener's row is held.
- [Note] onboarding.py `topic_cards` re-reads the YAML on every step 1 view, about 25 ms here. Fine for now.

Removed test: the API's `test_a_bad_opml_is_422_with_no_model_call_and_nothing_written` is as strong: status, exact
error, no model call, not started, plus no setup row and zone unchanged. The web refusal test covers kept text.

## Round 2
- Item 1: an invalid zone falls back to `DEFAULT_TIME_ZONE`; the Mars/Olympus case asserts Eastern is selected.
- Item 2: `links_on=config.serves_feed` guards that branch; tested with first-episode jobs on and off.
- Item 3: `OSError`, `ValueError` and `YAMLError` become a one-line `TopicsError`; three cases and a tester probe.
- Item 4: the comment now names `/account/topics` only.
- CSS, templates and script: no problem found in the code, or in the 4 of the `docs/screens/EAR-B44/` pictures I
  opened (step 1 at 1280 dark and 375 light, step 2 at 375 light, step 2 with links off at 1280 light).
- [Note] docs/specs/account-pages.md:98 (orchestrator): "from the same partial onboarding step 2 uses" is not true.
  Step 2 has its own layout; only `account_feed.html` includes `_feed_link.html`. Fix: "from `_feed_link.html`".
- [Note] earbrief.css: the forced-colours rules are checked by a test on the CSS text and by reading; I did not see
  them in a browser.

Invariants checked: EI-3, EI-4, EI-5, EI-8, EI-9, EI-10 (no migration), EI-11: all hold.
For the orchestrator:
- B44 must reach `main` together with B46 (decision 0031); `after-merge.md` now says so.
- The full suite has not run; CI on the pushed commit stands in for it (rule 14).
- In round 1 I timed `topic_cards` with one read-only Python call, outside my git-and-test.sh limit. It wrote nothing.
