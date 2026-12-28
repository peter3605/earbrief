# EAR-B45a review report

Verdict: PASS
Summary: Two lines in `require_same_origin` accept `Origin: null` only with `Sec-Fetch-Site` exactly
`same-origin`, as decision 0032 says. The change is small, correct and well tested. I read the code and
reports; I did not run the suite (asked not to).

Findings:
- [Should fix] README.md:1351: "A session POST whose `Origin` header is present and not the site's gets 403" is
  no longer true for our own forms. Fix: add "`Origin: null`, which browsers send for our own forms because of
  `no-referrer`, is accepted only with `Sec-Fetch-Site: same-origin` (decision 0032)", and name
  `uv run pytest tests/test_same_origin.py`. Commit it with this story.
- [Note] src/earbrief/web/app.py, `require_same_origin`: the exception is safe. A page cannot set a `Sec-` header;
  a sandboxed frame has an opaque origin, so its posts are `cross-site`; another subdomain is `same-site`. A foreign
  `Origin` never reaches the new branch, because it needs the literal `null`. `SameSite=Lax` still stands behind it.
- [Note] `/signout`, `/onboarding/*` and `/waitlist` do not use this guard. That was so before and is out of scope;
  test_same_origin.py now names them, so a new POST route has to be put on one side.

Does it stand alone? Yes, by reading:
- The hunk uses nothing from EAR-B45. The helpers test_same_origin.py imports (`GOOD`, `Env`, `build`, `active`,
  `gossip_rule`, `rated_episode`, `ratings`, `topics_of`) all exist at HEAD, and EAR-B45 adds no POST route.
- Stage only: the `require_same_origin` hunk of app.py; tests/test_same_origin.py; decisions 0032 and 0012; the first
  hunk of docs/specs/account-pages.md (line 22; the second is EAR-B45's); the first hunk of tests/durations.json
  (`test_same_origin.py`; the second names a file not yet committed); the README line above.
- The reported runs were on the whole tree, not on this commit alone, so CI on it is the proof.

Invariants checked: EI-4 (credential checks and listener scoping unchanged), EI-8 (nothing new logged), EI-10
(no migration) all hold
For the orchestrator: `main` has the bug, so signed-in forms are refused in real browsers there until this merges.
