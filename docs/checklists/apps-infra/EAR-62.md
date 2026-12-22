# EAR-62: keep raw IPs, user agents and signatures out of Caddy's earbrief log

The privacy page (EAR-62) says Earbrief stores only keyed hashes of a listener's IP address and user
agent, and only a hash of the feed token (EI-8). The app's own access log now holds to that. The
shared Caddy's JSON access log for `earbrief.peterho.dev` does not: it records `remote_ip`,
`client_ip`, the raw `User-Agent` (and any client-sent `X-Forwarded-For`), the media signature
`s=` (only `t` is redacted in the request URI), and the raw feed or admin token in the `Location`
header of the app's 303 redirects (after a rating on `/feedback`, `/listen/<name>/rate`, and on
`/setup`), because Caddy logs response headers by default. Apply this before the privacy page's draft notice comes off (EAR-63).

The change is in the apps-infra PR for EAR-63 (`caddy/Caddyfile`, snippet `private_request_fields`).
It drops the client address, every request header, the whole query string and the redirect
`Location`, for earbrief's access log and for Caddy's own error log. An earlier version of this file
proposed a `multiple` filter; Caddy has no such filter, and the config would not have loaded.

As `apps-admin`: `terraform apply`, then send the `shared-caddy-sync` document. It validates the file
before swapping it in.

Check: request `https://earbrief.peterho.dev/privacy?s=x&t=y`, play an episode, and rate a story.
The newest earbrief lines in `docker logs shared-caddy` have no `remote_ip`, `client_ip` or
`headers`, no `?` in any `uri`, and no `Location` on the 303. Old log
lines roll off with the 30 MB cap.

The Route 53 uptime skip (`log_skip @uptime`) still matches on the request header, which is not
affected by deleting it from the log output.
