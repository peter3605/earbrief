# EAR-62: keep raw IPs, user agents and signatures out of Caddy's earbrief log

The privacy page (EAR-62) says Earbrief stores only keyed hashes of a listener's IP address and user
agent, and only a hash of the feed token (EI-8). The app's own access log now holds to that. The
shared Caddy's JSON access log for `earbrief.peterho.dev` does not: it records `remote_ip`,
`client_ip`, the raw `User-Agent` (and any client-sent `X-Forwarded-For`), the media signature
`s=` (only `t` is redacted in the request URI), and the raw feed or admin token in the `Location`
header of the app's 303 redirects (after a rating on `/feedback`, `/listen/<name>/rate`, and on
`/setup`), because Caddy logs response headers by default. Apply this before the privacy page's draft notice comes off (EAR-63).

Change in `~/Repos/apps-infra/caddy/Caddyfile`, the `earbrief.peterho.dev` block's `log` filter:

```diff
 			fields {
 				request>uri query {
 					replace t REDACTED
+					replace s REDACTED
 				}
+				request>remote_ip delete
+				request>remote_port delete
+				request>client_ip delete
+				request>headers>User-Agent delete
+				request>headers>X-Forwarded-For delete
+				request>headers>X-Real-Ip delete
+				resp_headers>Location delete
 			}
```

Also drop the whole query string from `/audio/...` and `/chapters/...` URIs in this log (EAR-40,
Peter 2026-12-01): those query strings carry only the media signature and its expiry, and neither
is useful in a log. A field takes one filter, so if the `request>uri` filter above stays a `query`
filter, wrap both in `multiple` (Caddy 2.8 or later; check `caddy version` on the box first):

```caddy
				request>uri multiple {
					query {
						replace t REDACTED
						replace s REDACTED
					}
					regexp "^(/(?:audio|chapters)/[^?]*)[?].*$" "${1}"
				}
```

If the box's Caddy is older than 2.8, keep the `query` filter alone (it already redacts `s` and
`t`) and note it here.

Update the block's comment to say the log keeps no client address, user agent or URL credential.
Then, as `apps-admin`, apply it the way apps-infra's README says Caddyfile changes go out (validate
with `caddy validate` / `caddy adapt` first: a bad filter stops Caddy for every site on the box).

Check: request `https://earbrief.peterho.dev/privacy?s=x&t=y` and read the newest earbrief line in
Caddy's log: no `remote_ip`, `client_ip` or `User-Agent`; `s` and `t` show `REDACTED`. Then
request an audio URL from the feed (it carries `?s=...`) and check its line's URI has no `?` at all. Then rate a story on an episode's feedback page (or in
`/listen`) and check that the 303 line has no `Location` header and no token anywhere. Old log
lines roll off with the 30 MB cap.

The Route 53 uptime skip (`log_skip @uptime`) still matches on the request header, which is not
affected by deleting it from the log output.

Also check Caddy's error log (not covered by the site `log` filter): if a 502 during a deploy logs
the request with its client IP, User-Agent or `t=` URL, that needs its own filter or a lower level
for this host.
