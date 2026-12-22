# apps-infra change for EAR-53: SES sending for earbrief.peterho.dev

**What it enables:** sign-in links and invites (EAR-54, EAR-55). The app sends over SMTP; sign-in is
on only when `SMTP_HOST`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `MAIL_FROM`, `LISTEN_SALT` and
`PUBLIC_BASE_URL` are all set (README, "Sign-in").

**Until it is applied:** nothing changes. `/signin` says sign-in is not open yet, and the sign-in
routes are 404.

Prep written by the loop in the seventh run (EAR-53p), corrected 2026-12-22: the Terraform now
passes fmt, validate and tflint, and step 4 sends real messages.

**Status (2026-12-22): steps 1-4 are done.** Applied from apps-infra PR #22; the domain, DKIM and MAIL
FROM are verified; the test message reached an address SES had not verified with SPF, DKIM and DMARC
passing; the simulated bounce reached the alerts address. Only step 5 is left, on launch day.

The pattern is concertFinder's, in `~/Repos/apps-infra/ses.tf`.

## Order

1. Production access: done. Peter confirmed on 2026-12-22 that the apps account has it and that the
   suppression list covers BOUNCE and COMPLAINT, so skip the request.
2. Apply the Terraform below. It creates the identity, the SMTP user and both SSM parameters.
3. Add the DNS records in Cloudflare and wait for SES to show the domain verified.
4. Deploy so the box gets the credentials, then send two test messages from it (below).
5. Only on launch day (`docs/checklists/launch.md`): add the three settings to
   `box/docker-compose.box.yml` and deploy. That is the moment sign-in turns on.

## 1. Production access

```sh
AWS_PROFILE=apps-admin aws sesv2 get-account --region us-east-1 \
  --query '{prod:ProductionAccessEnabled,quota:SendQuota,suppression:SuppressionAttributes}'
```

`prod: true` means no request is needed. Otherwise submit the request text at the end of this file
(console: SES → Account dashboard → Request production access), a day or more ahead.

## 2. Terraform: `earbrief-ses.tf` in `~/Repos/apps-infra`

A separate file so concertFinder's resources keep their addresses.

```hcl
# SES for earbrief.peterho.dev (earbrief EAR-53). Same pattern as ses.tf.
# DNS stays manual in Cloudflare: see output earbrief_ses_dns_records.
locals {
  earbrief_mail_domain = "earbrief.peterho.dev"
  earbrief_mail_from   = "signin@earbrief.peterho.dev"
}

resource "aws_ses_domain_identity" "earbrief" {
  domain = local.earbrief_mail_domain
}

resource "aws_ses_domain_dkim" "earbrief" {
  domain = aws_ses_domain_identity.earbrief.domain
}

resource "aws_ses_domain_mail_from" "earbrief" {
  domain           = aws_ses_domain_identity.earbrief.domain
  mail_from_domain = "mail.${local.earbrief_mail_domain}"
}

# Bounces and complaints go to the alerts topic, so a bad address or a spam
# report reaches Peter. The account-level suppression list (BOUNCE, COMPLAINT)
# stops SES sending to that address again. Email forwarding off: the From
# address has no mailbox.
resource "aws_ses_identity_notification_topic" "earbrief" {
  for_each                 = toset(["Bounce", "Complaint"])
  identity                 = aws_ses_domain_identity.earbrief.domain
  notification_type        = each.key
  topic_arn                = aws_sns_topic.alerts.arn
  include_original_headers = false
}

resource "aws_sesv2_email_identity_feedback_attributes" "earbrief" {
  email_identity           = aws_ses_domain_identity.earbrief.domain
  email_forwarding_enabled = false
  depends_on               = [aws_ses_identity_notification_topic.earbrief]
}

resource "aws_iam_user" "earbrief_ses_smtp" {
  name = "earbrief-ses-smtp"
  tags = { project = "earbrief" }
}

data "aws_iam_policy_document" "earbrief_ses_send" {
  statement {
    actions   = ["ses:SendRawEmail", "ses:SendEmail"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "ses:FromAddress"
      values   = [local.earbrief_mail_from]
    }
  }
}

resource "aws_iam_user_policy" "earbrief_ses_smtp" {
  name   = "SendEarbriefEmails"
  user   = aws_iam_user.earbrief_ses_smtp.name
  policy = data.aws_iam_policy_document.earbrief_ses_send.json
}

resource "aws_iam_access_key" "earbrief_ses_smtp" {
  user = aws_iam_user.earbrief_ses_smtp.name
}

resource "aws_ssm_parameter" "earbrief_smtp_username" {
  name  = "/earbrief/SMTP_USERNAME"
  type  = "SecureString"
  tier  = "Standard"
  value = aws_iam_access_key.earbrief_ses_smtp.id
  tags  = { project = "earbrief" }
}

resource "aws_ssm_parameter" "earbrief_smtp_password" {
  name  = "/earbrief/SMTP_PASSWORD"
  type  = "SecureString"
  tier  = "Standard"
  value = aws_iam_access_key.earbrief_ses_smtp.ses_smtp_password_v4
  tags  = { project = "earbrief" }
}

output "earbrief_ses_dns_records" {
  description = "Cloudflare records for earbrief.peterho.dev mail. All DNS only."
  value = concat(
    [for t in aws_ses_domain_dkim.earbrief.dkim_tokens : {
      type  = "CNAME", name = "${t}._domainkey.${local.earbrief_mail_domain}",
      value = "${t}.dkim.amazonses.com"
    }],
    [
      { type = "MX", name = "mail.${local.earbrief_mail_domain}",
      value = "feedback-smtp.us-east-1.amazonses.com (priority 10)" },
      { type = "TXT", name = "mail.${local.earbrief_mail_domain}",
      value = "v=spf1 include:amazonses.com ~all" },
    ],
  )
}
```

The box role already reads `/earbrief/*`, so the next deploy renders both parameters into `.env`;
they do nothing until the three non-secret settings in step 5 are set.

```sh
cd ~/Repos/apps-infra && AWS_PROFILE=apps-admin terraform plan    # expect 11 to add, 0 to change, 0 to destroy
AWS_PROFILE=apps-admin terraform apply
AWS_PROFILE=apps-admin terraform output earbrief_ses_dns_records
```

If the account's suppression list is not already `BOUNCE, COMPLAINT` (step 1's output):
`AWS_PROFILE=apps-admin aws sesv2 put-account-suppression-attributes --suppressed-reasons BOUNCE COMPLAINT`.

## 3. Cloudflare DNS (zone peterho.dev, all DNS only)

- Three CNAMEs `<token>._domainkey.earbrief.peterho.dev` → `<token>.dkim.amazonses.com`.
- MX `mail.earbrief.peterho.dev` → `feedback-smtp.us-east-1.amazonses.com`, priority 10.
- TXT `mail.earbrief.peterho.dev` → `v=spf1 include:amazonses.com ~all`.
- DMARC: TXT `_dmarc.earbrief.peterho.dev` → `v=DMARC1; p=none`. No `rua`: it would publish an
  address in DNS, and many providers do not send reports to another domain without its consent.

Leave the existing A record for `earbrief.peterho.dev` as it is. Then wait until
`AWS_PROFILE=apps-admin aws sesv2 get-email-identity --region us-east-1 --email-identity earbrief.peterho.dev --query '{v:VerifiedForSendingStatus,dkim:DkimAttributes.Status,mf:MailFromAttributes.MailFromDomainStatus}'`
shows `true`, `SUCCESS`, `SUCCESS`.

## 4. Test messages

The SMTP credentials reach `/opt/earbrief/.env` only on a deploy. Start one (it redeploys `main` to
production) and wait for it to finish:

```sh
gh workflow run image.yml --repo peter3605/earbrief --ref main
```

Then open a shell on the box, from `~/Repos/apps-infra`:

```sh
AWS_PROFILE=apps-admin aws ssm start-session --region us-east-1 \
  --target "$(AWS_PROFILE=apps-admin terraform output -raw box_instance_id)"
```

On the box, define this once. The settings are passed to this one container only, so sign-in stays
off, and the credentials never leave the box:

```sh
send_test() {
  sudo -u earbrief docker compose -f /opt/earbrief/docker-compose.box.yml --profile jobs run --rm \
    -e SMTP_HOST=email-smtp.us-east-1.amazonaws.com -e SMTP_PORT=587 \
    -e MAIL_FROM=signin@earbrief.peterho.dev -e TEST_TO="$1" \
    check python -c 'import os; from earbrief.mailer import from_env; from_env().send(os.environ["TEST_TO"], "earbrief test", "A test message from earbrief."); print("sent")'
}
```

- [x] `send_test <address>` prints `sent`, and the message arrives. Use an address that is **not** a
      verified identity in SES (your own Gmail address is one), or it proves nothing about being out
      of the sandbox. In the message's original headers, check `dkim=pass` for
      `earbrief.peterho.dev` and `spf=pass`.
- [x] `send_test bounce@simulator.amazonses.com` prints `sent`, and a bounce notification reaches
      the alerts address within a few minutes. This is Amazon's test address and does not count
      against the bounce rate.

`AttributeError: 'NoneType'` means the credentials are not in `.env` yet: check that the deploy
finished. `MailError` names the SMTP failure.

## 5. Settings in `box/docker-compose.box.yml` (launch day only)

In the shared settings block beside `PUBLIC_BASE_URL`:

```yaml
    SMTP_HOST: email-smtp.us-east-1.amazonaws.com
    SMTP_PORT: "587"
    MAIL_FROM: signin@earbrief.peterho.dev
```

`MAIL_FROM` must be exactly the address in the IAM condition, or SES refuses the send. A display name
(`Earbrief <signin@...>`) has not been tested with the mailer; leave it plain.
`LISTEN_SALT` must also be set in SSM (`/earbrief/LISTEN_SALT`) for sign-in to turn on.

## Draft: production-access request

> **Mail type:** Transactional.
>
> **Website:** https://earbrief.peterho.dev
>
> **Use case:** Earbrief is a small, invite-only daily news podcast. We send only two kinds of email,
> both triggered by the recipient's own action or an explicit invitation:
> 1. A sign-in link, sent when someone enters their address on our sign-in page. It expires after
>    15 minutes and can be used once. The sign-in form is rate-limited.
> 2. An invitation, sent when an administrator invites someone who asked to join our waitlist.
>
> We send no marketing, newsletters or bulk mail, and we never buy or import lists. Every recipient
> has asked for the message they get. We expect well under 100 messages a day at launch, with a
> small number of listeners (we start with five).
>
> **Bounces and complaints:** the domain's bounce and complaint notifications go to an SNS topic
> that alerts the operator. The account-level suppression list is on for bounces and complaints,
> so we never send again to an address that bounced or complained. We review every notification;
> a complaint about a sign-in link leads us to check the form for abuse and, if needed, close it.
> Email is sent only from signin@earbrief.peterho.dev, by an IAM user restricted to that From
> address, with DKIM, SPF (custom MAIL FROM) and DMARC in place.
>
> **Unsubscribe:** these are transactional messages a user requests; there is no recurring mail
> to unsubscribe from. A user can delete their account from the site, after which we send nothing.
