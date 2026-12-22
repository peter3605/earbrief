# EAR-65: expire old episode copies in the audio bucket

After EAR-65 the box keeps only each listener's latest 50 episodes. The host timer's `aws s3 sync`
has no `--delete` until EAR-60b is applied, so the bucket keeps every episode forever. This rule expires them by age.

Note: `earbrief.tf` says "no expiry, since the archive is the point". This reverses that decision;
apply it only if you agree the bucket is a recent-episodes backup, not an archive. At one listener
and ~7 MB a day the cost of keeping everything is a few cents a month; it matters once there are
many listeners.

Change in `~/Repos/apps-infra/earbrief.tf`, `aws_s3_bucket_lifecycle_configuration.earbrief_audio`
(and update the comment above it):

```hcl
  rule {
    id     = "expire-old-episodes"
    status = "Enabled"

    filter {
      prefix = "episodes/"
    }

    # The box keeps each listener's latest 50 (EAR-65); daily episodes,
    # so 90 days covers the feed with room for missed days.
    expiration {
      days = 90
    }
  }
```

As `apps-admin`: `terraform plan` (expect one in-place change to the lifecycle configuration, no
replacement), then `terraform apply`.

Check: `aws s3api get-bucket-lifecycle-configuration --bucket earbrief-audio-426433020884
--profile apps-view` lists both rules.
