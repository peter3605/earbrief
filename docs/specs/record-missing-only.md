# Recording only the missing replies (EAR-B33, eighth run)

Peter's decision (BLOCKED.md, 2026-12-09): a prompt change that touches one model call must not
re-roll the others. A full re-recording re-runs the script model as well as the judge. A new draw
can fail replay even when the script prompt has not changed.

## Turning it on

- `scripts/record-replies.sh --missing-only [pytest args...]` sets `EARBRIEF_RECORD_REPLIES=missing`.
  Any other arguments still go to pytest, as today.
- `EARBRIEF_RECORD_REPLIES=1` (the script with no flag) records everything live, exactly as
  today.
- Unset, or any other value, means no recording, as today.

## Behaviour, per payload

The base is the existing `tests/fixtures/frozen/replies/<payload>.json`. It is read once, before
the payload's first call and before anything is written. If the file is missing, every call goes
live.

A cursor starts at the first recorded entry and moves on by one with every call compose makes.
Each call is compared with the entry at the cursor:

- **It matches** when `task`, `model` and `prompt_sha256` (the existing `prompt_key`) are all equal
  to the entry's. The call is answered from the entry: same text and the same token counts. It is
  never passed to the live client.
- **It does not match**, or the cursor is past the end. The call goes to the live client, and its
  reply is kept as in the default record mode.

A call never searches the recording for a match elsewhere. Order is part of the match, as it is in
replay. When the calls drift apart (one extra regeneration, say), every later call goes live. That
costs more but is never wrong.

The file written at the end is the calls actually made, in order: replayed entries copied
verbatim, live ones as recorded today. Entries that were never used are dropped. The document's
format is unchanged: `ReplayLLMClient` reads it as it is, and `recorded_on` is today's date.

The run prints one line per payload:
`[script_regression] missing-only <payload>: <r> replayed, <l> live`. That line, together with the
existing summary line, is how the report shows which calls were paid for.

The token budget and the spend cap count replayed calls too, as replay does. This overstates the
spend and never understates it.
