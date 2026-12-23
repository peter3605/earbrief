# Launch day (EAR-67)

Prep written by the loop in the seventh run (EAR-67p). The story and every step here are Peter's.
Work top to bottom; do not start a section until the one above it is done. Pick a weekday morning
after 07:00 ET, so that morning's run has already published and nothing builds while you change
settings.

## 1. What must be true first

- [ ] **EAR-49** decided: which sources may be summarized for listeners other than you. The source
      list in production matches the decision (anything excluded is disabled, not just noted).
- [ ] **EAR-53** done: `docs/checklists/apps-infra/EAR-53.md` steps 1-4. SES shows
      `earbrief.peterho.dev` verified (DKIM and MAIL FROM `SUCCESS`), the account has production
      access, `/earbrief/SMTP_USERNAME` and `/earbrief/SMTP_PASSWORD` exist, and bounces and
      complaints reach the alerts topic.
- [ ] **EAR-63** done: you have reviewed `/privacy` and `/terms` and the draft notice is off.
      `docs/checklists/apps-infra/EAR-62.md` (Caddy logs without addresses or tokens) is applied,
      since the privacy text promises it.
- [ ] Everything from `loop/public` that the launch needs is merged to `main` and deployed, and
      every line of `docs/checklists/after-merge.md` that is not marked "at EAR-67" is ticked.
- [ ] `/earbrief/LISTEN_SALT` and `/earbrief/ADMIN_TOKEN` exist in SSM (sign-in needs the salt;
      inviting needs the admin page).
- [ ] The last three mornings published on time (`/admin/metrics?t=` shows no missed or late day),
      and the latest weekly backup exists in `s3://apps-backups-426433020884/weekly/earbrief/`.
- [ ] If staging is on (EAR-64), the last deploy passed it.

## 2. Turn mail on

**Merging this opens the public waitlist:** `/waitlist` and `/signin` go live when the deploy ends.
Joining sends nothing; you send every invite. One commit to `main`, on the `web` service in
`box/docker-compose.box.yml` (only `web` sends mail):

```yaml
    SMTP_HOST: email-smtp.us-east-1.amazonaws.com
    SMTP_PORT: "587"
    MAIL_FROM: signin@earbrief.peterho.dev
    MAX_ACTIVE_LISTENERS: "6"      # you plus five; raise it later, never above what the spend cap allows
    FIRST_EPISODE_JOBS: "1"        # the timer is installed (apps-infra PR 25, 2026-12-22)
```

`MAX_ACTIVE_LISTENERS` defaults to 10; set it to the number you mean to invite so a slip on `/admin`
cannot invite more. You count once your user is linked to the primary listener (after-merge EAR-54),
and a test account holds a slot until you delete it. Merge and let it deploy (watch the workflow to the end).

## 3. Checks before opening the waitlist

Do these from a private browser window and a phone, not a logged-in admin session.

- [ ] `/privacy` and `/terms` show `LEGAL_CONTACT_EMAIL` and no draft notice; the footer links work
      on `/`, `/signin` and `/waitlist`.
- [ ] Sign-in (after-merge EAR-54): request a link for your own address. It arrives within a minute
      and is not in spam; the mail's headers show `dkim=pass` and `spf=pass`; the link opens a page
      with a button; the button signs you in to `/account`; Sign out ends it.
- [ ] The invite round trip (after-merge EAR-55) with a second address of your own: join
      `/waitlist`, "invite next 1" on `/admin`, the invite mail arrives, its link activates the
      account, onboarding starts the listener, and the slots line counts it.
- [ ] That test listener gets its first episode (next morning, or within minutes if
      `FIRST_EPISODE_JOBS=1`), and its feed URL works in a podcast app.
- [ ] Delete the test account from `/account/delete`; the slot frees on `/admin`.
- [ ] `/signin` with an address that is not an email gives a 400 and sends nothing; a sixth
      sign-in request for the same address within an hour gives 429 and sends nothing.
- [ ] The episode opens with the line saying it is an AI-generated briefing.

## 4. Open the waitlist and invite the first five

- [ ] Share `https://earbrief.peterho.dev/waitlist` with the five people you mean to invite (and
      nobody else yet). Joining sends no mail, so tell them to expect the invite from you.
- [ ] When all five appear under "Waiting" on `/admin?t=`, press "invite next" with 5. Check the
      slots line and that five invite mails went out (no "mail failed" lines in the web log).
- [ ] Ask each to finish onboarding the same day, so they get the next morning's episode.

## 5. The first week

Every morning, before 07:00 ET:
- [ ] The 06:00 check passed (no ntfy alert), and `/admin/metrics?t=` shows every started listener
      published on time.
- [ ] The day's spend is under `DAILY_SPEND_CAP_CENTS` with room to spare. Six listeners cost more
      than one; if a morning stops at `stage=spend_cap`, raise the cap deliberately or pause
      invites, don't let it repeat.

Once a day:
- [ ] SES: bounces and complaints (alerts topic). Any complaint: read it, and check the sign-in form
      is not being abused. Account dashboard: bounce rate well under 5%, complaint rate under 0.1%.
- [ ] Web log: no 5xx, no repeated 429s from one client, nothing that looks like a token.
- [ ] Feedback and ratings on `/admin`: any story flagged as wrong, a source misattributed, or a
      listener whose episode is empty or off-topic.
- [ ] Memory on the box (2 GB shared with the other apps): `docker stats --no-stream` during the
      05:00 run.

At the end of the week:
- [ ] Each of the five has listened (listen events on `/admin/metrics`); ask the ones who have not.
- [ ] The weekly backup after launch exists and is larger than the one before.
- [ ] Decide whether to raise `MAX_ACTIVE_LISTENERS` and invite more.

## If something goes wrong

- Mail misbehaving: remove `SMTP_HOST` (one commit) and deploy. Sign-in turns off, `/signin` says it
  is not open, existing sessions keep working.
- A bad deploy: `docs/shared-box.md`, "Rollback".
- A listener's data must go: they use `/account/delete`, or you do it as in `docs/specs/account-deletion.md`.
