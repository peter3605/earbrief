# EAR-B40 review report

Verdict: PASS
Summary: the change matches both spec sections and the brief, and stays small. Selection by key and
age, the re-read before the unlink, the two separate transactions and the hash-only queue are right.
One should-fix, about memory on the box. Review by reading; I ran no tests.

Findings:
- [Should fix] src/earbrief/audio_deletions.py:69: with any key queued, the drain fetches the
  `script_text` of every segment of every listener at once (psycopg's default cursor buffers the whole
  result) and keeps a hash of each. `segments` has no retention, so this grows for ever, in a 384 MB
  container. If one file cannot be removed, its row stays and the read repeats on every jobs tick
  (each minute). Small today, so not a blocker. Fix: pass `execution_options={"yield_per": 1000}` to
  that `conn.execute`, and keep only the keys that are queued, for example
  `queued = set(keys)`, then `held = {k for kind, script, date in rows if (k :=
  config.segment_cache_key(kind, script, date)) in queued}`. Behaviour and existing tests stay the same.
- [Note] src/earbrief/audio_deletions.py:69-78: a jobs tick can drain while a morning build runs. If
  another listener's script with the same text commits after `segments` is read, and TTS hits the file
  before the unlink, `cached.read_bytes()` in tts.py fails and that episode stays `scripted`. It needs
  a shared text and a window of well under a second; a retry voices the clip again. No action needed.
- [Note] src/earbrief/account.py:245: only working out the keys is guarded; a database error in the
  read or the insert still fails the deletion. That is right: the transaction would be aborted anyway,
  and the migration runs before web is replaced.
- [Note] src/earbrief/audio_cleanup.py:55: an old `scripted` episode that never gets resumed keeps its
  clips for ever. This is what the spec asks, and the privacy sentence says so.
- [Note] tests/test_audio_cleanup.py: the one edit sets AUDIO_DIR to a temporary directory; no
  assertion changed. The changed expectation in test_legal_pages.py follows from the brief's sentence.

Invariants checked: EI-3 (no provider call added), EI-4 (keys come from the listener's own segments; a
key another segment holds is kept), EI-6 (unfinished episodes' clips kept; second run removes
nothing), EI-8 (hashes in the queue; exception types only in the new log lines), EI-9 (budget check
unchanged), EI-10 (one new table, clean downgrade, no lock on existing tables), EI-11 (cleanup and
drain are best effort, the touch ignores `OSError`) all hold
For the orchestrator:
- The after-merge lines the brief assigns to you (the first cleanup on the box; Peter reads the two
  privacy sentences) are not in `docs/checklists/after-merge.md` yet.
- The tester's two low items (`scripts/test.sh` does not unset AUDIO_CLEANUP; the `queue` fixture does
  not truncate `cache_deletions`) are real but not blocking; I did not count them.
