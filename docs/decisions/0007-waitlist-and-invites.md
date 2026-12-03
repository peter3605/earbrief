# 0007: Waitlist, invites and unstarted listeners

Date: 2026-12-02. Story: EAR-55. Spec: `docs/specs/waitlist.md`.

## Decision

- **A listener made by activation is not started.** DESIGN §18.2 creates the listener when an
  invite is used, but onboarding (EAR-58) comes after, and the morning run builds an episode for
  every listener. Without a start flag, an invited person who never finishes onboarding would get
  a paid general-brief episode every morning. `listeners.started_at` (NULL means not started)
  keeps the pipeline free of sign-in concepts: it only knows that some listeners have not
  started. EAR-58 starts the listener when onboarding finishes, and EAR-59 queues the first
  episode.
- **The cap counts users with a listener.** "Active listeners" means active users that have a
  listener, plus live invites. Peter's account counts once `add-user --listener primary` links it
  (his episodes cost the same as anyone's). An admin account with no listener, and listeners added
  with `add-listener` (friends on the private setup), are outside it.
- **Lapsing is computed, not scheduled.** An invite is live while `invited_at` is less than 14
  days old. Every read uses that rule, and `lapse_invites` rewrites stale rows when an invite runs
  (the admin page only reads, using the same rule). No timer is needed, and nothing depends on one having run.
- **Lapsed people go to the back.** "Invite the next N" takes never-invited people first, so a
  lapsed invite does not take the head of the list again at once.
- **Joining sends no mail.** A mail on join would let anyone use the form to send mail to an
  address they type. The first mail anyone gets is their invite.
- **The waitlist answers the same page for every email** (EI-5), and changes nothing for an email
  that already exists.
- **The waitlist opens with sign-in.** It needs no mail, but opening it as soon as `LISTEN_SALT` is
  set would open it in production on merge, before launch (EAR-67). One switch covers both.
- **Beta topics are not offered on the waitlist.** This follows Peter's 2026-12-02 rule for
  onboarding: a beta topic is never offered under a broader name than its sources cover.
- **Any link activates an invited user.** A sign-in link works as well as the invite link, so a
  lost invite email is not a dead end. Activation never checks the cap, because the invite
  already holds the slot.
- **The admin waitlist is bounded.** `/waitlist` is public with no CAPTCHA, so /admin shows the
  count and the first 200 in invite order (`WAITLIST_SHOWN`), never the whole list. (Added after
  EAR-55's review.)
