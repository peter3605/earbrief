# 0037: A podcast import holds no transaction during the model call

Date: 2026-12-28. Story: EAR-B57. Spec: `docs/specs/your-mix.md`, "Importing shows after sign-up".

## Decision

- **Read, embed, merge, in separate transactions.** The merge locks the listener's row and reads the profile again. A
  lock taken only around the save would lose nothing either, but the request's one transaction would still hold locks
  through the model call: the limit check deletes expired `rate_events` rows, so another listener's import could wait on it.
- **When another import got in first, the seed vector is estimated, not embedded again.** An import may make one
  model call. The next import makes the vector exact again. All statements of both files are kept either way.
- **The DOCTYPE is refused by a byte search, then by the parser's doctype event.** The search now covers UTF-16 as well. It stays
  because an exception from the event does not stop expat: the rest of the buffer is still parsed and its entities expanded
  (measured: a 600 KB file expanded 50 MB, +55 MB of memory, before the refusal). The event stays as the check that does not
  depend on our list of encodings.

## Rejected

- Locking before the model call: every other save would wait for the provider.
- A second embedding call after a conflict: twice the cost, and it can conflict again.
- Feeding the parser small slices instead of searching: expat holds back a long token, then parses everything at once.
- Storing each statement's vector: a migration for a rare race.

Other routes that call a model inside their transaction (typed words, sign-up) are not changed here.
