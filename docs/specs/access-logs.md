# Access logs (EI-8)

Stories: EAR-62a (split out of EAR-62). Written 2026-12-01. Extends `docs/specs/media-urls.md`,
which redacted only the media signature.

## Why

On the box uvicorn runs with `FORWARDED_ALLOW_IPS=*`, so its access log (docker's json-file logs)
records the real client address, and the query string carries the feed and admin token in `t=`.
Both are raw IPs or secrets in a log, which EI-8 forbids.

## Contract

The web service's access log (the `uvicorn.access` logger) never contains a raw client address or
a credential:

- **Client address.** The client address field of an access record is written as `-`. uvicorn's
  access record has args `(client_addr, method, full_path, http_version, status)`; the first is
  replaced.
- **Credentials in the query string.** The value of every query parameter that carries a
  credential, today the feed and admin token `t` and the media signature `s`, is written as
  `REDACTED`. Every occurrence is redacted, not only the first (`?t=a&t=b`). Other parameters
  (`e=`, `m=`, `x=`) are kept, and so are method, path, HTTP version and status, so the runbook's
  log checks still work.
- **Decoded names.** A parameter is matched by its decoded name: `%74=` is `t=` and is redacted.
  The name is kept as sent; only the value changes. A parameter whose name merely contains `t` or
  `s` (`at=`, `ts=`) is not a credential and is kept.
- **Where.** One `logging.Filter` on the `uvicorn.access` logger: `media.RedactSignature`, extended
  (the name stays, so the existing install check and tests keep working). It is installed by
  `media.install_log_redaction()`, which is idempotent and is called both by `create_app` and by the
  `web` entry point (`earbrief.web.__main__.main`) before `uvicorn.run`, so the filter is on in
  every way the app starts.
- **Not changed.** Application log lines, `listen_events` (already HMAC-hashed), and the response.

## Out of scope

The shared Caddy's access log (it records `remote_ip`, `client_ip`, the user agent and full URIs)
is an apps-infra change Peter applies: `docs/checklists/apps-infra/EAR-62.md`.
