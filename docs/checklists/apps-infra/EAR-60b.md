# apps-infra change for EAR-60b: make the audio sync delete what the box deleted

**What it enables:** when a listener deletes their account, their episode audio leaves S3 within an
hour of leaving the box (DESIGN §18.9, `docs/specs/account-deletion.md`).

**Until it is applied:** deletion still removes the files from the box; the S3 copies go when the
EAR-65 lifecycle rule expires them (`docs/checklists/apps-infra/EAR-65.md`).

## Patch, in `~/Repos/apps-infra/box/earbrief-job.sh`

In the `audio-sync)` case, add `--delete` to the `aws s3 sync`:

```bash
            aws s3 sync "$APP_DIR/audio/episodes/" "s3://$AUDIO_BUCKET/episodes/" \
                --region "$REGION" --exclude '*' --include '*.mp3' --delete \
                --no-progress --only-show-errors ||
                fail "aws s3 sync to s3://$AUDIO_BUCKET/episodes/ failed"
```

With `--exclude '*' --include '*.mp3'`, `--delete` only removes `.mp3` objects under `episodes/`
that are no longer on the box. It also removes copies of episodes that EAR-65's cleanup removed
from the box (outside each listener's latest 50); the app never reads the bucket back, so nothing
depends on them.

Then `terraform apply` (the script is shipped through `earbrief_files`) and run the earbrief-sync
document as for any other change to these files.

## Check

- `systemctl start earbrief-job@audio-sync` returns, and the journal shows no failure.
- `aws s3 ls s3://earbrief-audio-426433020884/episodes/ | wc -l` matches
  `ls /opt/earbrief/audio/episodes/*.mp3 | wc -l` on the box.
