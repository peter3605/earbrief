# EAR-55 review report

Verdict: PASS
Summary: Round 2. The should-fix from round 1 is resolved as the brief's "## Changes" and the updated spec describe it. /admin now lists at most 200 people, in invite order, under a "Waiting (N)" heading taken from a full count. The heading and the list share one `_WAITING` condition, so they cannot drift apart. The rest of the change is untouched since round 1, and the tester's route-level probes would fail if the bound or the heading were wrong.

Findings:
- [Fixed, round 1 Should fix] Unbounded admin waitlist. accounts.py:236 `waitlist(..., limit)` adds `LIMIT :limit` after `_ORDER`. accounts.py:250 `waitlist_count` uses the same `_WAITING` clause. app.py:403 sets `WAITLIST_SHOWN = 200`, and app.py:715 and app.py:1241-1242 pass the limit and the count. admin.html:46-47 shows "showing the first 200" only when the count is larger. The test asked for (test_waitlist.py:95) passes. test_waitlist_probes.py:179-214 covers N = 202, exactly 200 and 0 through the route, with lapsed, live-invite and active users mixed in.
- [Note] docs/specs/waitlist.md:37: the signature column still reads `waitlist(conn, *, now)`, and only the description mentions `limit`. The code makes `limit` required, which suits it. The orchestrator can update the signature when it next edits the spec.
- [Note] README.md:927: the admin bullet does not say the list is capped at 200. The heading on the page says so, and decision 0007 records it. No action needed.
- [Note] Unchanged from round 1 and accepted by the orchestrator: app.py:1261-1262 reads `free` before the advisory lock, so the "capped" flag can be wrong when two admins invite at the same moment (the cap itself holds). `/admin?...&invited=abc` gets a 422. A downgrade and re-upgrade of 0023 marks listeners created by activation as started.
- Round 1's points for the orchestrator are settled:
  - Decision 0007:14-16 now says Peter's account counts toward the cap once it is linked to a listener.
  - Decision 0007:19-20 records that the admin page only reads.
  - Decision 0007:34-35 and spec:65 make the admin view bounded.

Invariants checked: EI-4, EI-5, EI-8, EI-10, EI-11 all hold.
- EI-4: the fix adds reads only, behind `require_admin_token`. `/admin/invite` is unchanged.
- EI-5: the public `/waitlist` and `/` are unchanged by the fix.
- EI-8: emails on the admin page are still autoescaped (probe test at test_waitlist_probes.py:88). No new log lines.
- EI-10: no new migration. 0023 is as reviewed in round 1.
- EI-11: `waiting`/`shown` are set only inside `if config.signin_on`. With sign-in off, the template's section is not rendered.
- EI-1, EI-2, EI-3, EI-9: untouched. The change makes no provider calls and changes no thresholds.
For the orchestrator: none beyond the spec's signature line noted above.
