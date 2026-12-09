# EAR-40: MEDIA_SIGNING_KEY

No apps-infra change: `box/deploy-box.sh` already renders every `/earbrief/*` parameter into
`/opt/earbrief/.env`. Until this parameter exists, audio and chapter URLs stay unsigned and work
exactly as today.

As `apps-admin`, after merging EAR-40:

```sh
V=$(openssl rand -hex 32)
aws ssm put-parameter --profile apps-admin --name /earbrief/MEDIA_SIGNING_KEY --type SecureString --value "$V" >/dev/null
unset V
```

Then redeploy (or wait for the next deploy) so the `.env` is re-rendered. From then on every feed
item's enclosure URL carries `?s=`; podcast apps see the same guid, so most will not re-download.
Never change the key casually: changing it breaks every enclosure URL apps have cached until they
refresh the feed.
