# 0032: Accept a null Origin on our own forms

Status: accepted (2026-12-26, EAR-B45). Amends 0012, "A same-origin check on session POSTs".

## Problem
Every page is sent with `Referrer-Policy: no-referrer` (0009). Under that policy browsers send
`Origin: null` when a plain form is posted, even to the same site. The same-origin check then answered
403, so signed-in people could not save topics or rules, change their link or delete their account from a
real browser. Tests missed it because the test client sends no `Origin`.

## Decision
`Origin: null` is accepted only when the request also has `Sec-Fetch-Site: same-origin`. The browser sets
that header; a page cannot set or change it. Everything else stays: another site's `Origin` is refused
whatever the other header says, `null` without the header is refused, and a missing `Origin` is allowed.

## Rejected
- `Referrer-Policy: same-origin` on signed-in pages: loosens a rule that protects links carrying tokens.
- Accepting `null` always: a sandboxed frame on another site also sends `null`.

## Consequence
Safari before 16.4 does not send `Sec-Fetch-Site`, so these forms stay refused there.
