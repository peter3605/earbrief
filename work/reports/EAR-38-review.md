# EAR-38 review report

Verdict: PASS
Summary: This round fixes the round-2 blocker. `independent_source_count` now takes the old key, `outlet_key(cites_source or source)`, and passes it through `aliases.get(k, k)`, a feed-name-to-publisher map loaded once per `cluster` run. The new set is the image of the old set under a function, so the count can never rise. The code, decision 0001, the tests and the docs agree, apart from one README sentence (note below).

Round 3: earlier findings
- [Blocker, round 2] src/earbrief/cluster.py: a credit was not resolved through the publisher map, so a re-run could raise the count (EI-1). FIXED. The `cites_source` and `source` paths now share one key, then one alias lookup. `Member.publisher` and the `_MEMBERS` column are gone, as asked.
- The review's tests exist and assert the right thing. Pure tests: Pro Football Talk plus a credit "Pro Football Talk" counts 1, and NPR News plus a credit "NPR News" counts 1 (tests/test_cluster.py). Database test: `test_a_post_item_crediting_pro_football_talk_does_not_corroborate_it` gives `single_source` (tests/test_eligibility.py). The ESPN, Post and AP database tests are unchanged from round 1 and pass. The tester also added a "never above the old count" property test over the real allowlist. It fails under the round-2 bug, so it guards the decision's guarantee directly.
- Decision 0001's "Decision" bullet now describes resolving credits through the map. Done as asked under "For the orchestrator".
- Round-2 notes (credits like "PFT" or "ProFootballTalk" match nothing; the prefix-based guard for multi-feed publishers; New York Post and MarketWatch share an owner): unchanged. Still notes only.

Findings:
- [Note] README.md:183-186: "counts a story's originating outlets as `cites_source`, else the publisher" is now slightly off, because a credit is also mapped to its publisher. Suggested wording if the orchestrator touches it: "an item's origin is the outlet it credits, else its own feed, and either one is mapped to its publisher, so a credit naming a feed matches that feed's own items". This is doc accuracy only; the behaviour is right.
- [Note] src/earbrief/cluster.py:116: the alias map is one step. A feed whose name equals another feed's publisher would not chain to that publisher. No allowlist entry does this, and it still cannot raise a count. The tester raised this too.
- [Note] src/earbrief/cluster.py:239: on the first run after deploy, the map loads before any sync if sync has not run yet. It is then empty and behaviour is exactly as before (EI-11). The morning pipeline syncs before ingest, so in practice it is filled.
- [Note] When a new item joins a story clustered before deploy, `_refresh` recomputes that story's count with aliases, so the count may drop. Decision 0001 intends this ("only lowers").
- [Note] migrations/versions/0019_source_publisher.py: unchanged since round 2. It is a nullable ADD COLUMN that only changes table metadata, and the downgrade drops the column (EI-10).

Invariants checked: EI-1 holds (no score or threshold moves, and the count can only fall; property-tested). EI-7, EI-10 and EI-11 hold. EI-3 and EI-9 are untouched (no provider path). EI-4, EI-5 and EI-8 are not touched.
For the orchestrator: the README wording note above is optional and can go into the commit. Decision 0001's "Needs Peter" entry in work/BLOCKED.md stands: Peter confirms the tightened corroboration and the proposed 0.80 scores in the PR.
