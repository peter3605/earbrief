# Signed media URLs

Serves EAR-40. Design §8 ("audio URLs carry an independent long-lived signature") and §12.

## Setting

`MEDIA_SIGNING_KEY`: a secret, SSM `/earbrief/MEDIA_SIGNING_KEY`, at least 32 random bytes as text.

- **Unset (default):** behaviour is exactly today's (EI-11). `/audio/<id>.mp3` and
  `/chapters/<id>.json` serve any published episode without a signature, URLs are emitted unsigned,
  and an `s=` parameter, if present, is ignored. Startup logs one warning, like `LISTEN_SALT`.
- **Set:** both routes require a valid `s`; every place that emits them signs them.

## Signature

`s = hex(HMAC-SHA256(key, f"media:{listener_id}:{episode_id}"))[:32]` (128 bits). One function,
`media_signature(key, listener_id, episode_id)`, and one helper that returns a signed path,
`signed_media_path(config, kind, listener_id, episode_id)` for `kind` in `audio`/`chapters`, in a
small module (`src/earbrief/web/media.py`) so the feed, `/listen`, `/feedback` and later the JSON API
(EAR-B26) share it.

- Not tied to the feed token: rotating a listener's feed token does not change a URL.
- Long-lived: no expiry (podcast apps cache enclosure URLs indefinitely). Rotating the key changes
  every URL; that is the revocation lever, and it is Peter's.
- Compared in constant time (`hmac.compare_digest`).

## Routes

- `GET /audio/<id>.mp3?s=<sig>` (GET only; HEAD stays 405 as today) and `GET /chapters/<id>.json?s=<sig>`: look up the published
  episode, recompute the signature from its `listener_id` and id, and answer 404 (the same 404 as an
  unknown id, no different body or header) when `s` is missing or wrong. Otherwise serve exactly as
  before: range requests, headers, listen logging.
- The signature is never logged: no log line, no listens row, no error message contains `s` or the
  key (EI-8). The access log line for the route must not include the query string if the app logs
  request URLs.

## Emitters

When the key is set, these emit `?s=`:
- the feed's `<enclosure url>` and `podcast:chapters url` (guid unchanged);
- `/listen/<id>` (the player's audio source; it fetches no chapters JSON);
- `/feedback` (any audio or chapters link on it).

The demo sample under `/static` is a static file and is not affected.
