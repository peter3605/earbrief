# apps-infra change for EAR-60b: make the audio sync delete what the box deleted

**What it enables:** when a listener deletes their account, their episode audio leaves S3 within an
hour of leaving the box (DESIGN §18.9, `docs/specs/account-deletion.md`).

**Until it is applied:** deletion still removes the files from the box; the S3 copies go when the
EAR-65 lifecycle rule expires them (`docs/checklists/apps-infra/EAR-65.md`).

## Change

In the apps-infra PR for EAR-63: `--delete` on the `aws s3 sync` in `box/earbrief-job.sh`, and
`s3:DeleteObject` on `episodes/*` for the box role in `box.tf`. An earlier version of this file left
the permission out; the sync would have failed every hour.

`--delete` only removes `.mp3` objects under `episodes/` that are no longer on the box. That includes
episodes EAR-65's cleanup removed (outside each listener's latest 50), so **the first sync permanently
deletes the older copies**; the bucket has no versioning. The app never reads the bucket back. With no
episodes on the box, nothing is synced.

Then `terraform apply` (the script is shipped through `earbrief_files`) and run the earbrief-sync
document as for any other change to these files.

## Check

- `systemctl start earbrief-job@audio-sync` returns, and the journal shows no failure.
- `aws s3 ls s3://earbrief-audio-426433020884/episodes/ | wc -l` matches
  `ls /opt/earbrief/audio/episodes/*.mp3 | wc -l` on the box.
