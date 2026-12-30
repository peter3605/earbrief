# Earbrief

A personal, automatically generated daily podcast. Every morning a scheduled job reads a curated allowlist of credible news sources, picks the stories most relevant to me, writes a grounded script, voices it, and publishes it to a private RSS feed that any podcast app can subscribe to. It learns from per-segment thumbs up and down, and from preferences I type in plain English.

See `docs/DESIGN.md` for the full design.

## Case study

### How a morning's run works

At 05:00 ET a systemd timer on a small shared AWS box starts the worker. It
runs every stage in order and checkpoints after each one, so a killed run
resumes where it stopped, and re-running a published day changes nothing. A
web service serves the private feed, the audio and a companion app for
feedback.

```mermaid
flowchart TD
    sources["36 allowlisted sources<br/>RSS feeds and forwarded newsletters,<br/>each with a hand-set trust score"]
    subgraph worker["Nightly worker, 05:00 ET, resumable"]
        ingest["1. Ingest<br/>conditional GET, idempotent inserts"]
        normalize["2. Normalize<br/>LLM extraction: summary, entities,<br/>claim type, cited outlet; embedding"]
        cluster["3. Cluster<br/>items into stories,<br/>independent source count"]
        rank["4. Rank and select<br/>credibility filters, then score and MMR,<br/>plus Thompson-sampled exploration"]
        script["5. Script<br/>one LLM call, structured segments"]
        ground["Grounding check and judge<br/>numbers, names, attribution, length"]
        tts["6. TTS<br/>per segment, cached by text hash"]
        publish["7. Publish<br/>stitch, loudness-normalize,<br/>chapters and byte offsets"]
        ingest --> normalize --> cluster --> rank --> script --> ground --> tts --> publish
        ground -. "one regeneration, told why" .-> script
    end
    sources --> ingest
    web["Web service<br/>/feed.xml private RSS · /audio range-served<br/>/listen player · /admin/metrics"]
    publish --> web
    apps["Podcast app or the /listen web player"]
    web --> apps
    learn["Learning signals<br/>segment thumbs · typed preference rules<br/>profile vector · topic arms"]
    apps -- "thumbs and typed feedback" --> learn
    learn -- "nightly profile update" --> rank
```

**With more than one listener** (`src/earbrief/run.py`), the run goes in this
order: the primary listener's run alone, then the other listeners one at a time
until the day's stories (ingest, normalize, cluster) are built, then the rest
at most `LISTENER_CONCURRENCY` at once. A run counts as having built the stories
when it ran `cluster` or started past it. Ingest, normalize and cluster write
tables every listener shares, so nothing runs beside them.

**Who builds first** (EAR-B39, `listeners.build_order`): after the primary,
whoever has waited longest, by the date of their last published episode before
the date being built (a skipped or failed one does not count), or the UTC date
they started if there is none. Ties go by a hash of the date and the listener id,
so they rotate daily. The global cap can stop a morning part-way, and in id order
the newest listeners would lose every day; this way whoever was left out is ahead
tomorrow. Episodes from the date itself are ignored, so a rerun keeps the order.
If the ordering query fails the run logs one line and uses id order; only an
unreachable database ends the run. Tests: `tests/test_build_order.py`,
`tests/test_build_order_run.py`.

Each concurrent run
has its own database connection and commits its own checkpoints, and its own
token, character and spend budgets. With `LISTENER_CONCURRENCY` unset (1) every
listener runs one after another. The box sets 2
(design 18.8), so at most two ffmpeg encodes run at once inside the worker's
384m. One listener's failure never stops another's; the outcome line names the
first failure in id order.

**A crash costs only that listener** (EAR-B38), in the morning run and the tick,
the primary included. An unexpected exception (ffmpeg, a full disk, a bug, a
dropped connection) gets a `pipeline_runs` row whose outcome is `error`, holding
the tokens, characters and cost the run really used, and `daily_spend` records
them on top of what earlier runs spent that day. The log line holds the listener
id and the exception's type, never its message (EI-8). The other listeners still
run, the last line is `status=failed stage=error listener=<name>` (exit 1), and a
rerun resumes the crashed listener from its last checkpoint. The day's stories
count as built only once `cluster` has committed. A lost connection costs only
its listener, and a refused connection for a concurrent run is tried once more; if
the database does not answer at all the run ends with `status=failed
stage=database`, after any runs in flight finish. Recording the crash is best
effort: a row or spend write that fails is logged by type and the run goes on.

`GLOBAL_DAILY_SPEND_CENTS` caps what one episode date may spend across all
listeners, priced like the per-listener cap. It is checked before each listener
after the primary starts, never inside a run, so a run already started finishes
under its own cap and the day can pass the cap by what the runs in flight spend.
A listener it stops gets no episode, a `pipeline_runs` row whose outcome is
`global_spend_cap`, and counts as a failure (`status=failed
stage=global_spend_cap listener=<name>`, exit 1). One ntfy alert, "earbrief:
global spend cap reached", is sent per date: the date is kept in
`global_cap_alerts`, so a rerun does not alert again. A listener whose episode is
already published is not stopped. A cap check that fails is logged and ignored.
Unset means no global cap and nothing is written for it.
`uv run pytest tests/test_run_concurrency.py` covers it.

**The build lock and the marker** (EAR-59, `src/earbrief/jobs.py`). The run holds one
Postgres session-level advisory lock, `EPISODE_BUILD_LOCK`, on a connection of its own
from before sessionize until it ends, so a first-episode job (below) never builds at the
same time. It waits up to 20 minutes for it; past that it logs, sends one ntfy alert
("earbrief: morning run did not get the build lock") and runs anyway, because the
primary's episode matters more (`(listener_id, episode_date)` still allows only one
episode). `--dry-run` takes no lock. The run also keeps `morning_runs`: `started_at`,
`stories_built_at` (the first time the day's stories exist) and `finished_at` (written
even when the run fails). Every marker write is best effort: a failure is logged and the
run goes on. `uv run pytest tests/test_jobs.py` covers it.

**First-episode jobs.** With `FIRST_EPISODE_JOBS=1` on the web service, finishing
onboarding queues one `first_episode` job per account (`jobs` table, unique per listener
and kind). `python -m earbrief.jobs run-next` (compose service `jobs`, started once a
minute by `earbrief-first-episodes.timer`) handles at most one job and exits. It does
nothing from 04:45 ET until today's morning run has finished (or until 08:00), takes the
lock without waiting, dates the job by the latest day whose stories are built
(`morning_runs.stories_built_at`, else the latest run that reached `cluster`), and runs
that one listener through the morning run's own path with `shared=False`: no ingest,
normalize or cluster. It stops 15 minutes after it starts, at a checkpoint, so nothing
half-built is published. A job's status is one of:

| Status | Meaning (`outcome`) |
|---|---|
| `queued` | waiting for its turn |
| `running` | building; `stale` marks a job whose process died (over 20 minutes) |
| `published` | the episode is in the feed (`already_published`: it already was) |
| `failed` | the failed stage, `timeout`, `stale` or `error`; never retried |
| `skipped` | `global_spend_cap`; never retried |

A failed or skipped listener gets their episode from the next morning run. Read them with
`SELECT id, listener_id, status, outcome, episode_date FROM jobs ORDER BY id DESC;`.
Run one by hand on the box (see `docs/shared-box.md`) with
`docker compose -f /opt/earbrief/docker-compose.box.yml --profile jobs run --rm jobs`.
The 06:00 check leaves out a listener who started after that morning's run began.

### Design decisions

- **Grounding before voicing.** The model writes the script, but plain code
  checks every segment against its own story before any audio is made. Numbers
  must match the source exactly, whether written as digits or spoken as words.
  Names must fuzzy-match. A single-source story must name its outlet, and each
  segment must fit its time budget. A failing draft gets one regeneration, told
  what failed. A segment that still fails is dropped, and the episode runs
  shorter rather than airing it. An automated judge then scores the script that
  will air on voice, transitions, repetition and grounding.
- **Credibility rules are enforced in code, not left to the prompt.** Only
  allowlisted sources are read, with no aggregators and no social media. A story
  from one source with trust under 0.85 is not eligible. Two outlets repeating
  one report count as one source, because normalize extracts the outlet an
  article cites and clustering collapses them. Speculation, quizzes and
  listicles never air, and at most one analysis piece does. The model handles
  unstructured text. Eligibility, scoring and scheduling are deterministic code.
- **Ranking that avoids collapsing into one topic.** Eligible stories are scored
  on similarity to the listener's profile, importance, recency, trust,
  corroboration and a bonus for follow-ups to stories the listener rated up.
  They are then picked with maximal marginal relevance, so one
  big story cannot fill five slots. A few slots go to exploration: topic arms
  are drawn by Thompson sampling, with more draws in the first two weeks. An arm
  graduates into the profile's regular topics after 8 rated trials, if its
  posterior mean beats the median topic weight. Exploration segments are
  flagged, so they can be scored separately from the ranked ones.
- **Learning from thumbs, not from listening.** The original design inferred
  completions and skips from the byte ranges a podcast app requests. A scripted
  listening session (`docs/listening-test.md`) disproved that: Apple Podcasts
  fetched the whole 5.8 MB episode within two seconds of pressing play, so a
  planned skip and a planned stop never reached the server. The learning signal
  is therefore explicit: per-segment thumbs (in the `/listen` web player and on
  the feedback page) and typed preferences parsed into rules you can inspect. A
  nightly job folds the thumbs into the profile. Range requests are still
  logged, but only as "this device fetched this episode".
- **No paid model calls in CI.** Script regression tests run live and locally
  before a prompt or model change, and record the provider's replies, keyed by
  a hash of the request. CI replays those replies through the real validation,
  grounding and judge code, so it needs no provider key and costs nothing. A
  prompt change with no recorded reply fails loudly instead of silently calling
  a model.
- **Cheap to run.** The model is called only where text needs understanding or
  writing. Normalize and TTS are cached by content hash, so a re-run is free. The
  whole service runs on a t4g.small box shared with other apps, with a daily
  spend cap that halts a run, and an alert if no episode is out by 06:00.

### Measured so far

From a snapshot of the production database taken on 2026-11-29, covering the
first eight published episodes (2026-11-22 to 2026-11-29). The rating rate,
thumbs-up share, grounding rejection rate and replay nDCG against the baselines
are not here yet. That snapshot had no thumbs and no logged pipeline runs to
compute them from, and they will be added once a few weeks have built up.

| Measure | Value | Based on |
|---|---|---|
| Cost per episode | 17–34¢; mean 22.6¢, median 21¢ | 7 episodes, 23–29 Nov |
| Cost of the first episode | 153¢: about 711k tokens to normalize the cold backlog, against 79k–122k on later days | 22 Nov |
| Published by 06:00 ET | 7 of 8 (24 Nov came out at 10:46) | 8 episodes |
| Episode length | 5.6–7.1 min (mean 6.3) against a 7-minute target | 8 episodes |
| Stories per episode | 5–6 | 43 story segments |
| Automated judge score | 4.0–4.5 out of 5 | 8 episodes |
| Ingest | 3,925 raw items → 3,899 normalized → 1,657 stories | 36 sources, 22–29 Nov |

## Development

Requires [uv](https://docs.astral.sh/uv/). The Python version comes from
`requires-python`, so uv fetches 3.12 regardless of what is on your PATH.

```sh
uv sync          # create the venv and install everything
uv run ruff check .      # lint
uv run ruff format --check .
uv run pytest            # tests
```

### Running the whole suite locally

The suite no longer fits one 10-minute call, so `scripts/test.sh` can run it in shards of whole
test files, balanced by the seconds recorded in `tests/durations.json`:

```sh
scripts/test.sh --shard 1/12    # lint, format, migrations, its files, the email Worker's tests
scripts/test.sh --shard 2/12    # ... through 12/12: pytest on their files only
scripts/test.sh --shard 3/12 -x # extra arguments go to pytest
```

Run shard 1 first: shards 2 and up stop if the loop database is not at the migration head. The
default M is `DEFAULT_SHARDS` in `scripts/shards.py` (12): the smallest M for which every shard's
recorded total is at most 240 s, 2.5x headroom under the 10-minute cap when the machine is loaded.
Shard 1's total includes `SHARD1_EXTRA_S` (10 s) for its extra steps, so it gets fewer files. No
recorded file may exceed 240 s: a bigger one is split by moving whole tests into a `_more` file
(`tests/test_jobs_more.py`, `tests/test_delivery_tick_probes_more.py`; helpers both halves use are
in `tests/jobs_support.py` and `tests/delivery_probes_support.py`), and `tests/test_shards.py` checks
both limits. `python scripts/shards.py N/M` lists a shard's files. A test file with no recorded
duration is weighted by its size, so a new file needs no recording. To re-record, run each shard with
`RECORD_DURATIONS=1 scripts/test.sh --shard N/M` (existing entries for other files are kept; a
recording changes the weights, so restore `tests/durations.json` between shards, or the later shards
split differently and files can be missed). `scripts/test.sh` with no arguments or with pytest
arguments works as before, and CI runs the whole suite unsharded.

Every `scripts/*.sh` and `box/deploy-box.sh` is shellchecked by `tests/test_shell_scripts.py`, one case
per file, found by glob so a new script is covered with no edit. Locally the cases skip if
`shellcheck` is not installed; with `CI` set (as `scripts/test.sh` does) a missing shellcheck fails.

### The database

Postgres with pgvector, in Docker. It publishes on **5433**, not 5432, to stay
out of the way of any Postgres you already run.

```sh
docker compose up -d db          # start it
uv run alembic upgrade head      # create the schema
uv run pytest tests/test_schema.py
```

The schema is design section 6, written by hand in `migrations/versions/` —
there are no ORM models yet, so autogenerate is deliberately not wired up.
`raw_items` is append-only: it is the substrate offline replay reads, and
everything downstream is derivable from it only while nothing rewrites it.

The DSN comes from `DATABASE_URL`, defaulting to the compose database (see
`src/earbrief/db.py`). Without a reachable database the schema tests skip
locally and fail in CI, so a green CI run always means they really ran.

### Stage 1 — ingest

`src/earbrief/ingest.py` fetches every enabled feed and writes `raw_items`. It
sends the `ETag`/`Last-Modified` the source last gave us, so an unchanged feed
costs one 304 and no parsing; inserts go through `ON CONFLICT DO NOTHING`, so a
re-run inserts nothing rather than erroring.

A failed fetch is a return value, not an exception — that is what keeps one dead
source from taking the run down with it. Five consecutive failures disable the
source (design section 11) and send a push notification naming it and its last
error, once per disabled source, after the run's database writes; a failed or
unconfigured alert is logged and changes nothing. A single success clears the streak.

It never fetches anything but the feed URL. No article scraping, by design
(section 7): a headline-only feed yields a thin item, and that is reflected in
ranking rather than papered over.

Which sources exist is not this module's business — it reads the `sources`
table. The allowlist is curated below; newsletters arrive by email instead
(below).

```sh
uv run pytest tests/test_ingest.py
```

The tests drive the real fetch code through an `httpx.MockTransport` over
trimmed recordings of real feeds in `tests/fixtures/`, so the conditional-GET
headers and the retry loop are exercised rather than stubbed. Nothing in the
suite touches the network.

### The source allowlist

`config/sources.yaml` is the hand-curated allowlist of design section 3: every
source with its `kind`, `class`, `trust_score` and `topics`. The header of the
file records the rules for adding one, the feeds that were tried and left out,
and the wire gap — AP and Reuters publish no official feed, so nothing is at
wire trust yet.

The sports gap: ESPN is one outlet at 0.80, below the 0.85 single-source bar, so
a game only ESPN carries could never air. The New York Post's NFL, NBA and NHL
feeds and Pro Football Talk (NBC Sports) are listed as independent outlets (at
the class default, 0.80; ESPN's score is unchanged), so a game both report has
`independent_source_count = 2` and is eligible. The Post is New York coverage
and Pro Football Talk is NFL only, so the Capitals and Wizards are still mostly
ESPN-only; the file's comments say what was tried and left out. EAR-73 added The
Guardian's NFL and NBA feeds and Daily Faceoff (NHL), also at 0.80.

Independence is counted by publisher, not by feed. An entry may set `publisher`
(the outlet as a reader names it: "ESPN", "New York Post"); unset means the
entry's own `name`. `sources sync` stores it, and `cluster` counts a story's
originating outlets as `cites_source`, else the publisher. So two ESPN feeds
carrying one story count once, and an outlet crediting "ESPN" does not
corroborate ESPN. Every multi-feed publisher in the file sets it (decision
`docs/decisions/0001-sources-have-a-publisher.md`).
`uv run pytest tests/test_cluster.py tests/test_sources.py -k publisher` covers it.
`uv run pytest tests/test_eligibility.py -k nfl_game` covers the rule.

`primary_only: true` marks a source kept to the primary listener because its terms allow
personal use only, or are unread and waiting for Peter's decision (the Decision column of
`docs/source-terms.md`). Only the primary listener hears it. For everyone else its items are never candidates, count toward no story's sources,
trust, recency or vector, and never appear in show notes or the sources view, exactly as
with another listener's forwarded newsletters. Unset means false: everyone may hear the
source. After changing a mark, run `sources sync`; otherwise it takes effect at the next
morning run (decision `docs/decisions/0025-primary-only-sources.md`).
`uv run pytest tests/test_primary_only.py` covers it.

```sh
uv run python -m earbrief.sources check
```

fetches every enabled source once and exits 0 only if each returns a 200 that
parses to at least one item. It goes through ingest's own `new_client`,
`fetch_all` and `parse_feed`, so passing means ingest would get items from it
too. It also refuses an enabled `api` or `sitemap` source, which ingest would
otherwise skip without a word. The file is validated against the `sources`
table's constraints; the tests insert it into the real table to prove that.

`check --max-age-days N` also fails a feed whose newest dated entry is older than
N days, or that has no dated entry at all; without it the check is as above. Each
line ends with the age of the feed's newest entry. (`Formula 1`'s feed carries no
entry dates, so it fails `--max-age-days`; `uv run pytest tests/test_sources.py -k
max_age` covers the option.)

#### The topic catalog

`config/topics.yaml` lists the 15-25 topics a listener can choose from (onboarding
and the account pages build on it): `key` (snake_case, stable), `name`, a one-line
`description` (later the seed statement for the profile), the `sources` that cover
it, and optional `region`, `beta`, `local` and `hidden`. A topic points at sources by name;
sources do not point at topics. `earbrief.topics` enforces the rules when the file
is loaded, so a bad file is refused at sync as well as in CI: 15-25 topics with
unique keys and names; every source enabled, not `kind: email` and not
`primary_only`; **at least two
independent outlets, counted by publisher** (two feeds of one publisher are one);
a `beta` topic has exactly one outlet whose sources are all `primary` at or above
`SINGLE_SOURCE_MIN_TRUST`; a `local` topic (DC traffic and weather, from
`local.py`) has no sources and a region; a `hidden` topic has too few outlets
everyone may hear, so it is offered to nobody and may list the `primary_only`
sources it waits for (recount in `docs/source-terms.md`); `dc_local` and `dc_traffic_weather`
carry `region: dc`. Topics left out for lack of a second outlet are listed in the
file's header (decision `docs/decisions/0005-topic-catalog.md`, spec
`docs/specs/topic-catalog.md`).

```sh
uv run python -m earbrief.sources sync [--topics PATH]
```

loads the catalog into `topics` and `topic_sources` in the same transaction as the
allowlist: upserted by key, `position` from file order, a topic's sources
replaced, and a topic missing from the file switched off, never deleted. A second
sync changes nothing; it prints one line beginning `topics:` with the counts. An
invalid catalog exits 2 and changes nothing; a missing file is skipped. The
morning run loads it too, but there a bad catalog is only logged: it does not
feed the episode yet. `uv run pytest tests/test_topics.py` covers it, and
`tests/test_run.py -k topics` the morning run.

New sources added for the catalog (NASA, FDA press releases) carry the class
default trust score as a proposal (`# proposed, EAR-52`) and a `keep` row in
`docs/source-terms.md`.

### Email-in: forwarded newsletters

Newsletters subscribed (or forwarded) to one unguessable address on
peterho.dev become
`raw_items` rows under the `email` source `Forwarded newsletters` in
`config/sources.yaml` (design section 7).

```
sender ─▶ Cloudflare Email Routing ─▶ Worker (email-worker/) ─▶ POST /email-in ─▶ raw_items
          (one custom address)         drops senders not on       Bearer EMAIL_IN_SECRET
                                       ALLOWED_SENDERS; 5 MB cap  (src/earbrief/email_in.py)
```

- **The address** is `earbrief-in-<random>@peterho.dev`. Its random part
  exists only in the Cloudflare routing rule, never in this repo.
- **The Worker** drops, without a bounce, any message unless its envelope
  sender or its `From:` header is on `ALLOWED_SENDERS` (a Worker secret,
  comma-separated). An entry is an address (`me@gmail.com`; compared
  lowercased with any `+tag` dropped, so Gmail's auto-forward sender
  `me+caf_=…@gmail.com` matches) or a domain (`axios.com` or `@axios.com`),
  which also matches its subdomains. Domains are what let you subscribe a
  newsletter straight to the address: its envelope sender is its mail
  provider's per-message bounce address (`bounce-…@mcsv.net`), so the
  `From:` domain is the stable thing to allow. `From:` can be forged, which
  is acceptable here: the address is unpublished, and anything that gets
  through is one newsletter-trust item that airs only if another source
  corroborates it. A bare TLD (`com`) is never an entry. It posts the raw message to
  `WEBHOOK_URL`. If the webhook answers anything but 2xx, or cannot be reached,
  the Worker bounces the message, so whoever forwarded it hears that it did not
  land.
- **The webhook** is `POST /email-in` on the web app. It needs
  `Authorization: Bearer $EMAIL_IN_SECRET`. A missing or wrong secret, or
  `EMAIL_IN_SECRET` unset, gets 404. Over 5 MB gets 413, a message with nothing
  to store gets 422, and no enabled `email` source named `EMAIL_IN_SOURCE` gets
  503. Each message is one row:
  - the title is the newsletter's subject, with `Fwd:` removed;
  - the author is the newsletter's sender. A forward done by hand quotes the
    newsletter's headers in its body, and they are read from there. The
    forwarder's note and the quoted headers are dropped from the text;
  - the body is the plain-text part, or the HTML reduced to text, capped at
    100,000 characters (normalize reads the first 1,500);
  - the url is the newsletter's own "view in browser" link if it has one, and
    otherwise the message's `mid:` URI. Nothing ever fetches that link;
  - `external_id` is `mid:<Message-ID>`, so delivering the same message twice
    inserts nothing the second time.
- **One row per newsletter, not per story.** Everything lands under one source
  at newsletter trust (0.70), so one of its stories runs only when another
  source corroborates it (the single-source rule).
- **Forwarded items are private to the primary listener.** `raw_items.listener_id`
  is set on every email item (nothing records who forwarded it yet, and only the
  primary's address can). For any other listener such an item is never heard, never
  shown and never counted toward a story's sources or trust: their episodes read a
  story from the best item they can see, and `segments.item_id` records which, so
  show notes, chapters and the player never fall back to a newsletter. The story's
  recency and vector come from those items too, so a newsletter cannot keep an old story
  in another listener's 48-hour window or bring back a follow-up they already heard.
  The primary's episodes are unchanged (docs/specs/private-items.md).
  A segment with no `item_id` is read from its story's canonical item only if the
  episode's listener may see it, under that same rule (which also covers `primary_only`
  sources): otherwise chapters, show notes, the player, the feedback and admin pages and
  the API call it "Story N", N being its place among the episode's stories, with no source
  title or link; it keeps its thumb, and the profile counts it with no topic.

```sh
uv run pytest tests/test_private_items.py     # who can hear a forwarded item
uv run pytest tests/test_hidden_items.py      # no private headline for a segment with no item
uv run pytest tests/test_email_in.py          # parsing and the webhook, on saved messages
(cd email-worker && node --test)              # the Worker
```

**Turning it on** (Peter; needs the web service live at
earbrief.peterho.dev first, EAR-16):

1. Make the shared secret in a 0600 file, so it never appears in argv or
   history:
   `umask 077 && openssl rand -base64 32 | tr -d '\n' > /tmp/email-in-secret`
2. Store it for the box:
   `AWS_PROFILE=apps-admin aws ssm put-parameter --name /earbrief/EMAIL_IN_SECRET --type SecureString --value file:///tmp/email-in-secret`.
   Then redeploy, so `deploy.sh` renders it into `/opt/earbrief/.env` with
   the other `/earbrief/*` parameters (the web container reads that file):
   `gh workflow run image.yml --ref main && gh run watch`. Until it is there,
   `POST /email-in` answers 404 and the Worker bounces every message.
3. Load the allowlist into the production database, so the `Forwarded
   newsletters` source exists before the first message (without it
   `/email-in` answers 503). The 05:00 run syncs it anyway; this is only so
   today's test works. Over `aws ssm start-session --target "$BOX"`:
   `sudo -u earbrief env HOME=/opt/earbrief DOCKER_CONFIG=/opt/earbrief/.docker docker compose -f /opt/earbrief/docker-compose.box.yml --profile oneshot run --rm oneshot python -m earbrief.sources sync`
   (the session's `ssm-user` cannot enter `/opt/earbrief`, so no `cd`)
   (prints `inserted  Forwarded newsletters`).
4. Deploy the Worker with its two secrets:
   `cd email-worker && npx wrangler@4 login && npx wrangler@4 deploy`,
   `npx wrangler@4 secret put EMAIL_IN_SECRET < /tmp/email-in-secret`, and
   `npx wrangler@4 secret put ALLOWED_SENDERS` (comma-separated: your own
   address for test sends, plus the domain in each subscribed newsletter's
   `From:`, e.g. `me@gmail.com,axios.com,substack.com`; run it again to
   change the list). Then `rm /tmp/email-in-secret`.
5. Check MX first: `dig +short MX peterho.dev` should print nothing. Enabling
   Email Routing sends mail for every address on peterho.dev through
   Cloudflare. SES sending is unaffected.
6. Cloudflare dashboard: peterho.dev → Email → Email Routing → Get started
   (it adds the MX and SPF records). Then Routing rules → Create address:
   custom address `earbrief-in-<random>` (for example
   `openssl rand -hex 6`), action **Send to a Worker**, Worker
   `earbrief-email-in`. Leave the catch-all disabled or set to drop.
7. Send a message to the address from an allowlisted address (or subscribe a
   newsletter whose domain is allowlisted).
   Within 5 minutes:
   `SELECT r.id, r.raw_title, r.fetched_at FROM raw_items r JOIN sources s ON s.id = r.source_id WHERE s.kind = 'email' ORDER BY r.id DESC LIMIT 1;`
   If nothing arrives, check `npx wrangler@4 tail earbrief-email-in` and the
   web container's logs, which name each message stored or refused.

### Stage 2 — normalize

`src/earbrief/normalize.py` turns `raw_items` into `items`: a clean title, a
two-sentence summary, topics, entities, event type, `claim_type`,
`cites_source` and importance, plus an embedding of `title + summary`.

```sh
LLM_PROVIDER=fake uv run python -m earbrief.normalize --limit 10
uv run pytest tests/test_normalize.py
```

Live runs use OpenAI (`LLM_PROVIDER=openai`, `TTS_PROVIDER=openai`, the models
in the tables below). Nothing loads `.env` for you, so export it first, and
check the per-run caps before a run spends money:

```sh
set -a; . ./.env; set +a
uv run python -m earbrief.normalize --limit 10
```

`--limit` takes the next N candidates, newest published first, so running it twice
processes two different batches. A re-run of the *same* items is what the
cache makes free.

- Ten items per call to the small model. Every entry is validated outside the
  model. An invalid entry gets one retry and is then dropped.
- Results are cached in `normalize_cache` by `content_hash` + `model_version`
  (the extraction model, embedding model and prompt version together). A
  re-run makes no calls, including for entries already dropped. The same text
  in two feeds costs one extraction.
- Newest published first (`published_at`, or `fetched_at` for an undated
  item), a page at a time, committing after each batch. Ingest order is no
  guide: a backlog ingested last gets the highest ids. In the daily run the
  episode's 48-hour window goes first, then everything else, so when the token
  cap stops a run, today's news is what got done, and an interrupted run keeps
  what it paid for.
- In the daily run normalize stops with `SCRIPT_TOKEN_RESERVE` tokens of the cap
  still unspent, and as soon as the day's spend cap would no longer fit those
  tokens plus `TTS_CHARACTER_RESERVE` characters. (A day whose cap cannot fit
  them even before normalize is left to the spend-cap checks, with a warning.) So a backlog (a first run,
  the morning after an outage) cannot leave the script and TTS nothing to spend.
  The command `python -m earbrief.normalize` keeps no reserve.

Configuration, all from the environment:

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | *(none: required)* | `openai` for the live models, or `fake` to run offline with deterministic answers |
| `LLM_API_KEY` | *(none)* | The OpenAI key, needed when `LLM_PROVIDER=openai` |
| `LLM_FALLBACK_PROVIDER` | *(none: no fallback)* | Completions retry the primary 3 times with backoff (2 s, 4 s), then go to this provider. Embeddings never fall back (another provider's vectors are not comparable). `fake` is refused behind a live primary. If every provider fails while scripting, nothing is published and the run pushes an alert. |
| `NORMALIZE_MODEL` | `small` | Extraction model. Live: `gpt-4.1-mini` |
| `EMBED_MODEL` | `embed` | Embedding model (must return 1536 dimensions). Live: `text-embedding-3-small` |
| `LLM_TOKEN_CAP` | `400000` | Tokens one run may spend across all LLM calls |
| `SCRIPT_TOKEN_RESERVE` | `50000` | Tokens of that cap the daily run's normalize leaves for the script |
| `TTS_CHARACTER_RESERVE` | `8000` | TTS characters the daily spend cap must still fit when the daily run's normalize stops |

There is deliberately no default provider. Falling back to the fake would
publish a fabricated episode, and falling back to a live provider would spend
money nobody approved.

### Stage 3: cluster

`src/earbrief/cluster.py` groups the items from the 48 hours ending at the close
of the episode date (UTC) into `stories`.

```sh
uv run python -m earbrief.cluster --date 2026-11-08
uv run pytest tests/test_cluster.py
```

- **Greedy, oldest first.** An item joins the most similar story in the window
  at or above `CLUSTER_THRESHOLD`, or starts a new one.
- **`independent_source_count`** is the number of distinct originating outlets:
  an item's `cites_source` if it has one, otherwise its own source. Two outlets
  repeating one report count once.
- **Canonical item** is the highest `trust_score`, then the longest summary.
- **Follow-ups.** A new story similar to one last seen in the 7 days before the
  window gets it as `parent_story_id`.
- Each run logs the distribution of best-match similarities, for tuning the
  threshold. A re-run changes nothing, because items already in a story are
  skipped.

| Variable | Default | Meaning |
|---|---|---|
| `CLUSTER_THRESHOLD` | `0.86` | Cosine similarity needed to join a story or link a parent |

### Stage 5: script

`src/earbrief/script.py` writes one episode's script into `segments`: an open,
5-7 story segments and a sign-off. Each is its own row, with `kind`
(`open | story | signoff`) and `est_seconds`.

```sh
LLM_PROVIDER=fake uv run python -m earbrief.script --date 2026-11-08
uv run pytest tests/test_script.py
```

- **Selection (v0, no ranking).** Stories from stage 3 last seen in the 48 hours
  ending at the close of the episode date (UTC). The top 7 by their canonical
  item's `importance` are taken, after dropping `speculation`, `not_news`
  (quizzes, puzzles, listicles), any second `analysis`, and anything an episode in the past week already aired. Run the
  cluster stage first when running this on its own.
- **One call.** The prompt is the factual rules in the module plus
  `prompts/voice.md`, read on every run, so the voice changes without a
  deploy. The reply is validated outside the model. A segment with a bad
  `story_id`, empty text or `est_seconds` outside 45-95 is dropped. A draft
  with no open, no sign-off or fewer than five segments gets one retry. If that
  also fails, the episode is marked `failed` and nothing is written.
- **Sections, the open and the lead (EAR-43).** Every story belongs to a
  section, chosen by code, never the model: the candidate query loads the source's
  first topic (`sources.topics[1]`) and `config/sections.yaml` maps it to a name
  (`sports`, `politics`, `the news` for a topic it does not list). A test fails
  if a topic in `config/sources.yaml` is missing from the map. The payload carries
  `date_spoken`, `sections` (distinct, in running order) and each story's
  `section`.
  - **The label.** Code writes `In <section>: ` before every story segment when
    the segments are stored, after grounding and the judge, so neither sees it and
    it counts toward no length. The open, local segment and sign-off get none, and
    the model is told never to write one.
  - **The open check.** The model writes the open, and code then requires the
    date (month and day, as digits or words), every section named, and a last
    sentence that names the first section. A failing open is replaced by a
    template (`earbrief/opening.py`), never sent back to the model, and the same
    check runs on a reframed open and on a judge rewrite. The log line names the
    date and the reason only.
  - **The lead.** After selection, `rank.lead_first` moves the non-exploration
    pick with the highest `importance` among those with two or more independent
    sources to position 1 (ties: score, then pick order). With none, the order is
    unchanged. Only the order changes, never the set of picks, and exploration
    picks keep their positions. The model is told the first story is the lead and
    says why it matters. Specs: `docs/specs/episode-structure.md`.
  - **The AI disclosure (EAR-62).** Every open is stored and voiced as
    `opening.AI_DISCLOSURE` ("This briefing is written and read by AI.") followed by
    the open. `_write` adds it after the check and the judge, so no model or check
    sees it, and it is never added twice. Tested in `tests/test_legal_pages.py`.

  - **Sections on pages and in the app (EAR-B42).** The spoken label is not
    stored, so the section is worked out again for display from the item the
    listener heard (`segments.item_id`, else the story's canonical item) and its
    source's first topic, under the same visibility rule as ranking: an item this
    listener may not see gives no section. `display` in `config/sections.yaml`
    gives each section a key and a label (`world`, `politics`, `local`,
    `science`, `sports`, `tech`, `business`). The keys are a public contract and
    are never renamed, and a client treats one it does not know as neutral. The
    default section has no entry, so an unlisted topic shows nothing. If the file
    cannot be read, pages and replies go out without sections and one line is
    logged. Spec: `docs/specs/story-sections.md`.

  ```sh
  uv run pytest tests/test_sections.py tests/test_story_sections.py tests/test_opening.py tests/test_rank.py tests/test_script.py
  ```

- **Grounding** (`earbrief/grounding.py`) then checks each segment against its
  own story: numbers exact-match the payload, whether written or spoken, names
  fuzzy-match it, a `needs_attribution` segment names the outlet, and the length
  is within 25% of a 70-second budget. A failing draft gets one regeneration,
  told why. A segment that still fails is dropped and the episode runs shorter;
  only a draft with no segment left fails it. The rejection rate is logged.
- **The judge** (`earbrief/judge.py`) then scores the draft that would air.
  One small-model call (`JUDGE_MODEL`) rates voice (against the voice guide),
  transitions, repetition against yesterday's segments, and grounding, each
  1-5. Each segment in its input carries the section label code will speak
  before it (`"In sports"`), and the rubric tells the judge those labels are the
  transitions: a draft is not marked down for lacking bridges of its own, only
  for restating a label or a list-like segment (EAR-B33). `episodes.judge_score` is their mean to one decimal, and
  `judge_detail` holds the four scores and the judge's notes.
  `uv run pytest tests/test_judge.py`
  - **One regeneration per episode, shared.** An unusable draft or a grounding
    failure has first claim on it, and then a low score airs anyway: there is
    no third script call. Otherwise a draft under `JUDGE_THRESHOLD` is
    rewritten once with the judge's notes. The rewrite goes back through
    grounding, and a rewritten segment that fails keeps the first draft's
    version. The result is judged again, and it airs only if it scores higher.
    So the stored score is always the score of the script that airs, and the
    judge makes at most two calls.
  - **The judge never fails an episode.** A malformed verdict or a spent token
    budget means no score (`judge_score` NULL), and the script still airs.
- Re-running a date replaces its script, and its score with it. Once the episode is `rendered` or
  `published`, it refuses.
- **The candidate log (EAR-39).** Once an episode's segments are final, the stage
  writes one `candidate_outcomes` row per story in that listener's candidate
  window: its score under their profile and rules, and an outcome. `picked` and
  `exploration` rows carry the segment position; the rest say why the story was
  left out: `single_source`, `recently_aired`, `claim_type` (speculation or
  not-news, in `detail`), `preference_exclude` (their `exclude` rule, in
  `detail`), `source_cap`, `analysis_cap`, `topic_floor`, `not_selected` (scored
  below what was picked), `dropped_script` (sent to the model but did not air:
  the reply failed validation or left it out), or `dropped_grounding` (picked,
  then failed grounding and not backfilled into the episode). The source and
  analysis caps are recorded when the cap blocked a story that outranked the
  pick, not from the counters at the end. The reasons are returned by
  `eligibility.partition` and `rank.select_with_reasons`, the code that decides
  them, not worked out afterwards. A story with several reasons gets the first
  in the order eligibility, preference, selection. Re-scripting a date replaces
  its rows, so it writes the same ones; the write is under a savepoint, so a
  failure is logged and the episode still commits. Every query is scoped by
  listener. Contract: `docs/specs/candidate-log.md`.
  **The terms (EAR-B30a).** `picked` and `exploration` rows also carry, in `detail`,
  `terms` (each weighted ranking term: `similarity`, `importance`, `recency`, `trust`,
  `corroboration`, `follow_up`), `rules` (what the listener's rules added to or took
  from the score) and `sources` (the independent sources their ranking saw), rounded to
  four places. `rank.score` and `rank.score_terms` share one code path, so
  `score == sum(terms) + rules`, and scores and picks are unchanged. Other outcomes'
  `detail` is as before; a rerun rewrites the rows; building `detail` is inside the same
  best-effort guard. Nothing is back-filled: older episodes have no terms. The "Sources
  and why" view reads them (`src/earbrief/why.py`, `docs/specs/segment-why.md`).
  `uv run pytest tests/test_rank.py tests/test_candidates.py`

  ```sh
  uv run python -m earbrief.admin why --date 2026-11-08 [--listener NAME] [--grep TEXT]
  uv run pytest tests/test_candidates.py tests/test_admin.py
  ```

  `why` prints one line per story, best score first and unscored last: score,
  outcome, segment position, source count, max trust, topic and title.
  `--listener` defaults to the primary listener; `--grep` filters on the title,
  ignoring case. A date with no rows prints one line and exits 0.

| Variable | Default | Meaning |
|---|---|---|
| `SCRIPT_MODEL` | `large` | Script model. Live: `gpt-4.1` |
| `SCRIPT_LENGTH_S` | `420` | Target episode length sent to the model |
| `SCRIPT_VOICE_PATH` | `prompts/voice.md` | Voice guide |
| `RANKING_CONFIG_PATH` | `config/ranking.yaml` | Score weights, MMR λ and read-time estimates |
| `JUDGE_MODEL` | `small` | The judge's model. Live: `gpt-4.1-mini` |
| `JUDGE_THRESHOLD` | `3.5` | A draft scoring under this is rewritten, if the regeneration is unused |

#### Script regression (EAR-B5)

`tests/test_script_regression.py` writes scripts for the frozen story sets in
`tests/fixtures/frozen/` through `earbrief.script.compose` and checks
invariants: grounding, budget, attribution, no speculation, nothing about the
prompt on air, a judge score of at least 3.5, an open that passes the code check
without falling back to the template, no segment that begins with its own
section label, and a lead segment with a why-it-matters sentence (a simple
marker check, not the judge). Each frozen story carries its `section`. It runs
two ways:

- **Replay, free, in the default suite and CI.** The live replies recorded in
  `tests/fixtures/frozen/replies/` are fed back through `compose`, so
  validation, grounding, the regeneration and the judge's parsing run for real
  with no provider. CI never calls a paid model and needs no provider key.
- **Live, local, before a prompt or model change.** It costs a few cents:

  ```sh
  set -a; source .env; set +a
  uv run pytest -m script_regression -s                            # check
  EARBRIEF_RECORD_REPLIES=1 uv run pytest -m script_regression -s  # check and re-record
  ```

Each recorded call is keyed by a hash of what was sent, so after a change to
the script or judge prompt, `prompts/voice.md`, a payload or grounding, replay
fails naming the call with no reply. Run the live check with
`EARBRIEF_RECORD_REPLIES=1` and commit the new replies with the change.
`scripts/record-replies.sh --missing-only` (`EARBRIEF_RECORD_REPLIES=missing`) instead keeps each
recorded reply whose call (task, model, prompt hash) still matches at the same position and
sends only the rest to the provider, so a judge prompt change does not re-draw the script
replies. It prints `missing-only <payload>: <r> replayed, <l> live` per payload.

### Offline replay (EAR-B3)

`eval/replay.py` re-ranks past episodes with candidate weights and scores them
against the listener's thumbs. It reads the database and writes nothing, and it
is not in the image: run it from a checkout with `DATABASE_URL` pointing at the
data to replay.

```sh
uv run python -m eval.replay --from 2026-12-01 --to 2026-12-31 --weights configs/candidate.yaml
uv run pytest tests/test_replay.py
```

- **Rankers.** The candidate (`earbrief.rank` under the weights file, with
  exploration off) against three baselines: recency, importance (what v0
  aired) and a seeded random shuffle. Each sees the same rebuilt pool, after the
  credibility rules and that day's typed `exclude` rules.
- **Metrics**, averaged over days. **nDCG** against thumbs: up is relevant, down
  is not, unrated stories are left out. Thumbs exist only for stories that
  aired, so it scores how each ranker orders the shipped slate, not the whole
  pool. **Overlap**: the share of what aired that the ranker's slate also
  holds. **Topics**: distinct main topics per slate.
- **Exploration segments** are left out and counted: they aired by sampling,
  not on score.
- **No leakage.** Each day uses the profile and rules as they stood at its
  05:00 run: the profile is rebuilt from the seed and the thumbs given before
  then. A story's clustering, the seed vector and each rule's `active` flag are
  read as they are now. `segment_ratings` holds only the latest press, so a
  rating changed after the cutoff counts as unrated for that day, as it already
  does for the profile.
- `configs/candidate.yaml` starts as a copy of `config/ranking.yaml`. The v2
  exit criterion is that the ranking beats the baselines here; meaningful
  numbers need a few weeks of thumbs.

### Clustering-threshold eval (EAR-44)

`eval/cluster_threshold.py` picks `DEFAULT_THRESHOLD` from labelled data instead of a guess. It is
not in the image, and the only database it reads is a restore of production whose name ends
`_snapshot`, given with `--snapshot-url` (no default, no environment fallback; any other name
exits 2), through read-only transactions.

```sh
uv run python -m eval.cluster_threshold sample --snapshot-url URL --from 2026-11-22 --to 2026-12-10 --per-bin 18 --seed 44
uv run python -m eval.cluster_threshold metrics
uv run python -m eval.cluster_threshold recluster --snapshot-url URL --from 2026-11-24 --to 2026-12-10 --old 0.82 --new 0.86
uv run pytest tests/test_cluster_threshold_eval.py
```

- **`sample`** draws a seeded, binned sample of cross-outlet pairs (the only merges that change a
  story's independent source count; private items never) into `eval/cluster_pairs/`, and writes
  a labelling worksheet to `var/eval/` with no similarity or bin and in shuffled order, so
  labellers cannot anchor on the score.
- **`metrics`** reads the labelled `pairs.csv` and reports precision per threshold, each bin
  weighted by how many pairs it held (the equal-per-bin sample over-represents the rare high bins,
  so unweighted precision is optimistic), recall, and, as one line, the lowest threshold that
  reaches weighted precision 0.95. That line is reported, not the choice.
- **`recluster`** re-runs the greedy stage in memory at two thresholds and reports story counts and
  how many labelled `same` and `different` pairs end up together. Parent links are not simulated,
  and the same threshold links parent stories, so changing it moves those too.

**Result (`DEFAULT_THRESHOLD` is 0.86, was 0.82; Peter's choice).** 198 pairs were labelled blind by two agents
(97.5% agreement; method in `eval/cluster_pairs/labelling.md`). Weighted precision, from
`eval/cluster_pairs/metrics.md`:

| t | n | false merges | P weighted | R weighted |
|---|---|---|---|---|
| 0.78 | 126 | 19 | 0.818 | 0.568 |
| 0.80 | 108 | 16 | 0.813 | 0.423 |
| 0.82 | 90 | 11 | 0.845 | 0.327 |
| 0.84 | 72 | 8 | 0.850 | 0.228 |
| 0.86 | 54 | 3 | 0.936 | 0.149 |
| 0.88 | 36 | 2 | 0.930 | 0.082 |
| 0.90 | 18 | 0 | 1.000 | 0.033 |

A false merge counts an outlet as corroboration of an event it did not report, which is worse
than a missed merge. The 0.95 rule (the lowest threshold with weighted precision of at least 0.95)
picks 0.90, but Peter chose 0.86 on 2026-12-10: the bins step between 0.84 and 0.86 (72-83% `same`
below, 89-100% from 0.86 up), above 0.86 the differences are one or two labels in 18, which the
sample cannot resolve, and weighted precision goes from 0.845 to 0.936 while 110 of 154
multi-source stories stay (68 at 0.90). The reasons are in `eval/cluster_pairs/README.md`,
"Decision" (decision 0024). Pairs above 0.92 were not sampled; they are assumed to merge. If
episodes run short, `CLUSTER_THRESHOLD=0.82` restores the old behaviour.

Re-clustering the snapshot's episode days 2026-11-24 to 2026-12-10 in memory (greedy stage only;
`eval/cluster_pairs/recluster.md`):

| | 0.82 | 0.86 |
|---|---|---|
| stories | 3518 | 3639 |
| multi-source stories | 154 | 110 |
| mean source count | 1.06 | 1.04 |
| labelled `same` pairs in one story | 73 | 46 |
| labelled `different` pairs in one story | 8 | 0 |

Multi-source stories fall from 154 to 110. A higher threshold means more single-source stories,
which the single-source credibility rule then holds out unless a second independent outlet
corroborates them. Raising the threshold splits 27 labelled `same` pairs and all 8 labelled
`different` pairs, so the move trades some missed merges for no false ones in the sample. Watch the
first mornings' story counts.


### Traffic and weather

`src/earbrief/local.py` writes a DC-area traffic-and-weather segment from that
morning's live data. The daily run fetches it just before the script stage, and
the script stage places it right after the open as a `local` segment.

- **Sources, both keyless.** The National Weather Service forecast for the
  downtown DC grid point of the Sterling office (`api.weather.gov`,
  `gridpoints/LWX/97,71`), which refuses requests without a User-Agent, and
  DDOT's road closures and road blocks on the DC GIS server. WMATA and VDOT 511
  need a developer key or registration, so they are not wired in yet.
- **Not news.** It is never an item or a story. Clustering, corroboration, the
  single-source rule, rank, grounding and the judge never see it. It takes no
  story slot, has no `story_id`, and its listening data never counts toward
  topic weights or the seed's fade.
- **Never fails the run.** A dead source leaves out its part of the segment. If
  every source fails, the episode publishes without it and the run logs which
  sources failed and why.
- **Cached by date.** Tomorrow's forecast can read word for word like today's,
  so TTS keys this segment by the date as well as the text.

```sh
uv run pytest tests/test_local.py
```

| Variable | Default | Meaning |
|---|---|---|
| `LOCAL_SEGMENT` | `on` | `off` leaves the segment out for everyone. On, the primary listener always gets it and any other listener only if they chose the `dc_traffic_weather` topic |
| `NWS_CONTACT` | *(none)* | A contact (email or URL) added to the User-Agent the NWS asks for |

### Stage 6: TTS

`src/earbrief/tts.py` voices every segment of a `scripted` episode, including
the open and the sign-off, into one CBR MP3 per segment at
`$AUDIO_DIR/segments/<episode_id>/<position>.mp3`. It needs `ffmpeg` and
`ffprobe` on the PATH (`brew install ffmpeg`).

```sh
TTS_PROVIDER=fake uv run python -m earbrief.tts --date 2026-11-08
uv run pytest tests/test_tts.py
```

- **Cached by text hash.** The key is `sha256` of the text, voice, settings
  (bitrate included) and model. Audio is cached as files in `$AUDIO_DIR/cache/`,
  so a re-run makes no TTS calls, and a run that dies halfway keeps what it
  already paid for. A hit sets the file's modified time, which Cleanup goes by.
- **CBR only.** v1 listening data maps byte offsets to time, so audio that is
  not constant-bitrate is re-encoded. Files carry no Xing frame or ID3 tag.
- **Failures.** A story segment or the traffic and weather the provider fails
  on is dropped and the later segments renumbered. A failed open or sign-off, or hitting the character cap,
  fails the run and leaves the episode `scripted` for a retry.
- `ffprobe` measures each file. `start_ms`/`end_ms` place segments on the
  episode timeline with 0.6s gaps, as publish lays them out. When it finishes,
  the episode is `rendered`.
- The fake provider makes a sine tone as long as the text takes to read aloud,
  so publish can be checked with `ffprobe` and `ebur128` offline.
- Audio stays on local disk. A timer on the box, outside the container, copies
  it to S3, so the app has no AWS code.
- **Cleanup.** With `AUDIO_CLEANUP=1` (set in `box/docker-compose.box.yml`) the
  morning run ends by removing audio nothing needs
  (`src/earbrief/audio_cleanup.py`, `docs/specs/audio-cleanup.md`): the
  `episodes/<id>.mp3` of a published episode outside its listener's latest 50
  (the feed's own query, so every listed episode is kept), and the
  `segments/<id>/` directory of any episode dated more than 7 days before the
  run's date, except a `rendered` one (a resume from `scripted` rebuilds them
  from `cache/` with no TTS call, but `rendered` resumes at publish, which needs
  the files). In `episodes/` and `segments/` it never touches temp files or a
  name that is not an episode id with a row.
  It also prunes the voice cache (EAR-B40, decision 0029): `cache/<key>.mp3`,
  and the `.partial` a killed write leaves, not written or reused for more than
  7 days by the clock, unless a `scripted` or `rendered` episode needs the key,
  which would otherwise mean paying for it again. The age is read again just
  before the unlink. Other names and symlinks are left, and if the keys cannot
  be worked out (bad voice settings) no cache file goes.
  A path that cannot be removed is skipped and counted as failed. It is best
  effort: a failure is one log line and the run's exit code is unchanged, and
  the cache step and the rest cannot stop each other. It logs one summary line
  (files, directories, bytes). The S3 copy
  is not deleted by it; an S3 lifecycle rule expires `episodes/` instead (see
  `docs/checklists/apps-infra/EAR-65.md`). `/listen/<id>` of a removed episode
  still renders, with its audio a 404.
  Files of deleted accounts are removed separately, whatever `AUDIO_CLEANUP` says (see Account
  deletion).
  `uv run pytest tests/test_audio_cleanup.py`

| Variable | Default | Meaning |
|---|---|---|
| `TTS_PROVIDER` | *(none: required)* | `openai` for live speech, or `fake` to run offline |
| `TTS_API_KEY` | *(none)* | The OpenAI key, needed when `TTS_PROVIDER=openai` |
| `AUDIO_DIR` | `var/audio` | Where segment audio and the cache live |
| `TTS_VOICE` | `narrator` | Voice id. Live: an OpenAI voice such as `alloy` |
| `TTS_MODEL` | `default` | TTS model. Live: `tts-1` (billed per character) |
| `TTS_SETTINGS` | `{}` | Provider voice settings, as JSON |
| `TTS_BITRATE_KBPS` | `128` | CBR bitrate |
| `TTS_CHARACTER_CAP` | `60000` | Characters one run may send to TTS |
| `AUDIO_CLEANUP` | *(unset: off)* | `1` or `true` removes old episode files and segment audio after the run (see Cleanup above) |

### Staging check (EAR-64)

`box/deploy-box.sh` runs one fake-provider morning against a separate `earbrief_staging` database
before it touches production, and deploys only if it published and the feed serves the episode
(decision 0022, `docs/specs/staging.md`, `docs/shared-box.md`). The commands it runs inside the
staging containers:

- `python -m earbrief.staging reset` empties the `public` schema and `AUDIO_DIR`. It exits 2
  unless `EARBRIEF_STAGING=1` and the database name ends in `_staging`.
- `python -m earbrief.staging probe --date YYYY-MM-DD [--base-url ...]` waits up to 60 s for
  `/healthz`, then needs a feed item for the date whose enclosure answers 200 as non-empty audio.
  Exit 1 with one line on failure; the `FEED_TOKEN` is never printed.
- `python -m earbrief.staging alert --sha SHA --step STEP` sends one ntfy push (exit 2 without
  `NTFY_TOPIC`).

| SSM parameter | Meaning |
|---|---|
| `/earbrief/staging/DATABASE_URL` | Turns the check on. Unset: no check, deploy as before. |
| `/earbrief/staging/FEED_TOKEN` | The feed token the probe uses. Required when the check is on. |

`uv run pytest tests/test_staging.py tests/test_deploy_box.py`

### The web service: feed, audio and admin

`src/earbrief/web/app.py` serves the private podcast feed and the episode audio.

```sh
FEED_TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))') \
PUBLIC_BASE_URL=http://localhost:8000 uv run web
curl "localhost:8000/feed.xml?t=$FEED_TOKEN"
curl -H 'Range: bytes=0-1023' localhost:8000/audio/<id>.mp3 -o part.bin
uv run pytest tests/test_web.py
```

- **`GET /feed.xml?t=<token>`** returns RSS 2.0 with the iTunes namespace and
  `itunes:block`. It lists the latest 50 published episodes. Each item's
  enclosure is `PUBLIC_BASE_URL` + `audio_url`, its length is the file's size
  on disk, and `itunes:duration` comes from `duration_ms`. A published episode
  whose file is missing is left out and logged. Each item's notes open with
  "Rate this episode" (`/feedback?e=<id>&t=<token>`) and "Play in the browser"
  (`/listen/<id>?t=<token>`), so the thumbs are reachable from a podcast app.
  The links carry the token the feed was requested with, not `FEED_TOKEN`, so a
  second listener's feed links with their own token and a rotated token in its
  grace period links with itself. The feed is built per request, so past
  episodes get the links too.
  `uv run pytest tests/test_web.py tests/test_multi_listener.py -k "links or notes or token_needing or round_trips"`
- **Pages and the stylesheets.** Every page extends `templates/base.html` (the
  header with the Earbrief wordmark, a skip link, `<main>`, the footer, `lang="en"`,
  the viewport meta and `no-referrer`) and links the shared stylesheet,
  `/static/earbrief.css` (tokens for light and dark, buttons, forms, switches, section
  colours, notices, tables in `.table-wrap`, each focusable with a region role and label;
  `docs/specs/web-layout.md`). A large area has its own file, linked after it from the
  `styles` block by its own pages only: `home.css` (`/`), `player.css` (`/account`,
  `/listen`), `onboarding.css` (the two sign-up steps, and the pages that reuse their parts),
  `mix.css` (`/account/mix`, and `/feedback` for its switches), `entry.css` (the short-task pages)
  and `metrics.css` (`/admin/metrics`).
  **Short-task pages** (EAR-B47; spec `docs/specs/remaining-pages.md`): the waitlist and its
  result, sign-in, "check your email", confirm, the sign-in notices and "account deleted" extend
  `_entry.html`, section-coloured strips beside (above, on a phone) a signal-coloured block with
  one heading, one line and the form. `/how-it-works`, `/privacy` and `/terms` are one reading
  column. No listener page says "feed", "RSS" or "rule" (`/how-it-works` may);
  `uv run pytest tests/test_remaining_pages.py`.
  An area file has no `:root`, `@import` or `url()`, and no colour outside the metrics chart
  tokens; a rule that two areas need goes in `earbrief.css`. The sheets one page links total
  under 32 KB (decision 0033). There is one self-hosted font, Schibsted Grotesk, in
  `/static/fonts/` with its licence: nothing is requested from another site, because a font
  request from a private page would tell a third party it was opened. The system font stands
  in until it loads. Pages are `noindex` unless they override the `robots`
  block (`/`, `/how-it-works`, `/privacy`, `/terms`). No template has a `<style>` element or a
  `style=` attribute. `tests/test_web_layout.py` renders every page and checks
  the structure (one h1, labels, button and link text, `alt`, wrapped tables),
  escaping, the `/setup` plain words and the stylesheet's WCAG contrast.
  `uv run python scripts/render-pages.py <out-dir>` writes every page with fake
  data (rolled back, loop database only; `index_off.html` is `/` with sign-in off) plus the
  stylesheets, fonts and sample files in `static/`, and
  `components.html`, a sheet of every shared part in every state that no route serves, for
  screenshots and axe.
  `uv run pytest tests/test_web_layout.py tests/test_web_layout_probes.py`
- **The token is the only access control.** A missing or wrong token gets 404,
  the same as an unknown path. If `FEED_TOKEN` or `PUBLIC_BASE_URL` is unset,
  the app serves no feed at all.
- **Rotating the token.** `python -m earbrief.admin rotate-feed-token` prints a
  new token (and, with `PUBLIC_BASE_URL` set, the new feed URL). The old token
  keeps working for 7 days, then gets the same 404 as any wrong token. No
  restart is needed: rotated tokens live in `feed_tokens` (SHA-256 hashes
  only), which the service reads on every request. Run the first rotation with
  `FEED_TOKEN` set to the service's value, since that is the token it retires,
  and leave `FEED_TOKEN` set on the service: it stays the feed's on/off switch.
  The feedback page follows the same tokens. `--listener NAME` rotates another
  listener's token.
  `uv run pytest tests/test_token_rotation.py`
- **A second listener.** `python -m earbrief.admin add-listener NAME` adds a
  listener with their own feed token (printed, with the feed URL), profile,
  preference rules, exploration arms, spend and episodes. `--interests FILE`,
  a file shaped like `config/interests.md`, answers their setup conversation
  as `/setup` does (it calls the LLM); without it they get the general brief.
  Their token opens only their feed and their feedback pages. The daily run
  builds the day's stories once and then scripts, voices and publishes an
  episode per listener, primary first; each listener's spend counts against
  `DAILY_SPEND_CAP_CENTS` on its own, and normalize's share is the primary
  listener's. `/setup`, `/admin` and `/admin/metrics` still show the primary
  listener only.
  `uv run pytest tests/test_multi_listener.py`
- **`GET /audio/<id>.mp3`** serves a published episode's file from
  `$AUDIO_DIR/episodes/` as-is, as `audio/mpeg`. A `Range` request gets 206.
  It goes through the app, not a storage URL, because v1 listen tracking needs
  to see these requests.
- **Every audio request it serves is logged to `listen_events`**, one row for
  each segment the served range overlaps. Overlap is measured against
  `segments.start_byte`/`end_byte`. A range that overlaps no segment still gets
  a row, with `segment_id` NULL: that covers the ID3 tag, the gap between
  segments, and episodes published before byte offsets existed. The raw `Range`
  header and the bytes served are kept for the sessionizer. IP and user agent
  are stored only as HMAC-SHA256 under `LISTEN_SALT`. If `LISTEN_SALT` is unset,
  audio is still served but nothing is logged.
  `uv run pytest tests/test_audio_range.py`
- **Signed media URLs (`MEDIA_SIGNING_KEY`).** Episode ids are sequential, so
  with the key set `/audio/<id>.mp3` and `/chapters/<id>.json` require
  `?s=<signature>`, the first 32 hex characters of
  HMAC-SHA256(key, `media:<listener_id>:<episode_id>`), and answer the same
  404 as an unknown id otherwise (GET, with or without Range; HEAD is not routed). The feed's
  enclosure and chapters URLs and the player's audio source carry it; the guid
  is unchanged. It is independent of the feed token (rotating the token changes
  no URL), never expires, because podcast apps cache enclosure URLs
  indefinitely, and one listener's signature never opens another's episode.
  Rotating the key changes every URL: that is the revocation lever. Unset,
  nothing is signed and `s` is ignored. The signature is never logged, and
  uvicorn's access log has it redacted: it writes the client address as `-`
  and the value of every `t=` and `s=` as `REDACTED` (spec
  `docs/specs/access-logs.md`; `uv run pytest tests/test_access_log.py`). The demo sample under `/static` is
  unaffected. Code in `src/earbrief/web/media.py`.
  `uv run pytest tests/test_media_urls.py`
- **`python -m earbrief.sessionize [--episode ID]`** collapses those rows into
  one `event='fetch'` row per device and burst: requests grouped by episode,
  IP hash and user-agent hash, a new fetch after 30 minutes of silence, and a
  burst of nothing but `bytes=0-1` size probes is not a fetch. The daily run
  runs it first, best-effort. That is all byte ranges can say: podcast apps
  such as Apple Podcasts fetch the whole episode at once (EAR-25,
  `docs/listening-test.md`), so per-segment outcomes come from the feedback
  page's thumbs instead. Re-running writes nothing new.
  `uv run pytest tests/test_sessionize.py`
- **`GET /admin?t=<token>`** is the companion web app's admin page: a
  server-rendered Jinja page (no SPA) showing today's episode (UTC date, in
  whatever status the run left it, with its stories and source links) and every
  source with its trust, enabled flag, last success and failure count. It has
  its own `ADMIN_TOKEN`, guarded like the feed: a missing or wrong token gets
  404, and with `ADMIN_TOKEN` unset there is no admin at all. The response is
  `no-store` and `Referrer-Policy: no-referrer`, so the token in the URL does
  not leak to a source site through a followed link.
  `uv run pytest tests/test_admin_auth.py`
- **`GET /admin/listeners?t=<token>`** (EAR-66) lists every listener, so one costing far
  more than the rest, or one whose episodes keep failing, stands out. Same guard as
  `/admin/metrics`: a missing or wrong token, or `ADMIN_TOKEN` unset, is a 404 before any database
  connection opens, and a signed-in listener's session (even the admin user's) does not open it.
  `no-store`, `noindex`; no email, feed token or feed URL is shown. `/admin` names it as text, and the
  sort links carry no token (no page body shows the token). It reads existing tables only (`src/earbrief/listener_report.py`), in a fixed number of
  queries however many listeners there are. Windows are by `episode_date` and end on
  `/admin/metrics`' "today": 7 days is today minus 6 to today, 30 days today minus 29 to today.
  - **Listener:** `listeners.id` and name. **Status:** `users.status`, or `primary` for listener 1
    with no user, or `no account`; "(onboarding)" is added while `listeners.started_at` is empty.
    **Signed up:** `users.created_at`, else `listeners.created_at`.
  - **Topics:** names from `listener_topics`, alphabetical. **Last episode:** the date and title
    of the latest *published* episode (a newer failed one is not shown).
  - **Cost, 7 / 30 days:** the sum of `pipeline_runs.cost_cents`, in dollars. Click a cost header
    to sort by it (`sort=cost_7d` or `cost_30d`, descending, ties by id); the default is 30 days,
    and an unknown `sort` falls back to it.
  - **Rating rate (30 days):** rated story segments over story segments of the listener's
    published episodes (the `/admin/metrics` definition); "—" when there are none.
  - **Failed runs:** `pipeline_runs` whose `outcome` is not `published`.
  - **Footer:** "Deleted accounts" is `retired_spend` priced with `SpendConfig` (a deleted
    listener's usage, design 18.9); "All listeners" is the listed rows plus that line.
  `uv run pytest tests/test_listener_report.py`
- **`GET /feedback?e=<episode id>&t=<token>`** is the feedback page for one
  published episode. It has a text box for changes in plain English, "More
  like this" / "Less like this" for each story, and what the listener has typed so
  far, each setting in the same words and with the same switch as on Your mix. It is guarded by **`FEED_TOKEN`**, not
  `ADMIN_TOKEN`: the link belongs in the episode notes, which only someone who
  holds the feed token can see.
  - **Saving.** The typed text goes into `preferences.text_raw` exactly as
    typed. A small model call (`PREFERENCES_MODEL`, through `LLM_PROVIDER`)
    turns it into rules in `parsed_rules`. Every rule is validated in code, and
    anything malformed or out of bounds is dropped. If there is no provider, or
    the call fails, the text is still saved, with no rules.
  - **Where rules apply.** `exclude`, `multiply_score` and `add_score` rules
    apply at selection, and the adjusted score is what `predicted_score`
    records. Active `style` rules go into the script prompt.
  - **Thumbs** go into `segment_ratings`, one row per segment, where the latest
    press wins. They are what the profile learns from (below).
  - **Offline.** With `LLM_PROVIDER=fake` the page works end to end with no
    provider: "less X", "more X" and "no X" each become a rule, and anything
    else becomes a style note.

  `uv run pytest tests/test_preferences.py`
- **`GET /listen/<episode id>?t=<token>`** is the web player for one published
  episode, and the same player `/account` shows (spec `docs/specs/today-page.md`).
  It plays `/audio/<id>.mp3`. The heading names the day ("Thursday's episode" for
  the last seven days in the listener's zone, else "Episode for December 3").
  "In this episode" lists the stories (not the open or the sign-off), each a
  `<details>` row with its length; pressing one plays it and opens it. With script
  there is a large Play button, a scrubber with one part per story, "Next story",
  a speed button (1, 1.25, 1.5, 2) and one "More like this" / "Less like this"
  pair for the story playing. A press posts with `fetch` to
  `POST /listen/<id>/rate`, which writes `segment_ratings` through the same
  function as `POST /feedback/rate`, without stopping playback. Without script the
  browser's own audio controls show and each row has its own rating buttons, which
  post and redirect back to the player. Like the feedback page, it is guarded by
  the feed token and opens only that listener's episodes, and the two pages link to
  each other. Audio played here is logged like any other `/audio` request; the
  player sends no play or skip events of its own.
  An open row gives the main reasons the story was chosen in plain words, "Backed
  by N independent sources" ("Backed by 1 source" for one, no line for none), and
  the outlets that reported it, as links (`rel="noopener noreferrer"`; a URL that
  is not http or https is plain text). Outlets are the story's items this listener
  can see, so another listener's private newsletter never shows (EI-4); an episode
  made before the reasons were recorded says so. No raw scores are shown, and no
  URL or reason is logged.
  `uv run pytest tests/test_today_page.py tests/test_why.py tests/test_player.py`
- **`python -m earbrief.profile update`** is the nightly profile update. It
  learns from thumbs and, for listeners who use the app, the app player's
  events (never from podcast-app downloads, which fetch the whole episode up
  front). Per story segment `earbrief.signals` gives one signal: a thumb if
  there is one, else the latest `complete` (up) or `skip` (down) in
  `app_listen_events`; `start` and `stop` give nothing. Replay cutoffs filter
  events by `received_at`. With no events it is the thumbs-only update. The
  same signals feed the bandit and `follow_up_bonus` (a parent that was up,
  or completed with no thumb, earns it; a thumbs-down blocks it), and the log
  line gains a `from app` count. The daily run runs it first, after
  sessionize, best-effort: if it fails, the run goes on with yesterday's
  profile. Over story segments rated in the last 60 days, each weighted by a
  21-day half-life on when it was rated, it sets:
  - **`profile.learned_embedding`** to
    `normalize(mean(up) − 0.5 · mean(down))` of their story vectors.
  - **`profile.topic_weights`** to each rated topic's thumbs-up rate under a
    `Beta(1, 1)` prior, as readable JSON. Only topics rated in the window are
    rewritten, so a key you set by hand on any other topic stays.
  - **`profile.embedding`** to the blend of the seed and that learned vector.
    The seed fades out over 60 rated segments, counting every rating ever made.
  - **Each bandit arm** to its setup prior plus every thumb on an
    *exploration* segment of its topic (up is alpha + 1, down is beta + 1). A
    thumb on a normal slot reaches the profile through the two lines above,
    not the arm.
  - **`bandit_arms.graduated_at`** on an arm with 8 or more such trials whose
    posterior mean beats the median topic weight. The topic joins
    `topic_weights` (at its posterior mean if the thumbs gave it no weight)
    and is never explored again.

  A segment with no signal counts for nothing. The seed vector and the typed rules
  are never touched, and re-running it writes the same profile.
  `uv run pytest tests/test_signals.py tests/test_profile.py`
- **Exploration** (`earbrief.bandit`). Once setup has run, the script stage
  orders the arms by one Thompson draw each (seeded by the episode date, so a
  re-run draws the same) and swaps its lowest-ranked stories for the best
  eligible story in the first topics it can air and does not already cover.
  It asks for 3 slots on days 1-3 after setup, 2 on days 4-13 and 1 from day
  14. The picks go at story position 4 onward and never last, so a six-story
  episode explores at most two. Disabled (excluded) and graduated arms are
  never drawn. A topic in the window without an arm gets one at `Beta(1, 3)`
  first. Those segments are written with `was_exploration`.
  `uv run pytest tests/test_bandit.py`
- **`GET /privacy` and `GET /terms`** are the legal pages (EAR-62, EAR-63): public,
  no credential, rendered from templates and `LEGAL_CONTACT_EMAIL` only, so they
  read no listener data. Each opens with a fixed "Last updated" date. Every HTML page includes `_footer.html`, which
  links both. Specs: `docs/specs/legal-pages.md`.
  `uv run pytest tests/test_legal_pages.py`
- **`GET /`** is the public product page (EAR-B43; spec `docs/specs/home-page.md`, decision
  `docs/decisions/0014-public-site.md`), in five blocks: what Earbrief is, with the waitlist form
  (one email field posting to `/waitlist`) and "Already invited? Sign in" when sign-in is on, or a
  line saying it is not open to new listeners yet when it is off; the sample episode's running
  order; how news stories are checked; example switches (they send and save nothing); and the
  podcast apps. The running order is one button per story, coloured by section and taller the longer
  it runs, driving the one `<audio>` (`preload="none"`). Without JavaScript the browser's own
  controls show and the rows are a list. A chapter whose `section` or `short_title` is missing or
  unknown is a neutral row under its full title; an unreadable sample is no sample. No token is
  needed and it is indexable.
  `uv run pytest tests/test_home_page.py tests/test_public_site_claims.py`
- **`GET /how-it-works`** is the engineering write-up that used to be on `/`: the architecture
  diagram, how listeners join, and the stages. Public and indexable. Both pages read only the sample's
  files, the sign-in switch, `PUBLIC_BASE_URL` and (`/how-it-works`'s first-episode sentence)
  `FIRST_EPISODE_JOBS` and `DELIVERY_BY_TIME_ZONE` (the run's start time in its diagram), all config: never the database or listener data (EI-5). The
  public header has a short nav (How it works; Sign in only with sign-in on) and the footer links
  How it’s built, Privacy and Terms. The sample is served from `/static/sample/` and is not logged as a
  listen.
  - **Sharing.** Both pages carry Open Graph and Twitter tags. `og:url` and the `og:image` tags are
    absolute, so they need `PUBLIC_BASE_URL`; unset, they are left out and the pages still render.
    The image is `static/og/earbrief-og.png` (1200x630), made from `static/og/earbrief-og.svg`; remake
    it with headless Chrome (the command is in the SVG's metadata):

    ```sh
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless --disable-gpu \
        --allow-file-access-from-files --hide-scrollbars --window-size=1200,630 \
        --screenshot=src/earbrief/web/static/og/earbrief-og.png \
        file://$PWD/src/earbrief/web/static/og/earbrief-og.svg
    ```

    Lighthouse is not in the repo: tests hold page weight (under 40 KB), `preload="none"`, no
    external request and labelled controls; the mobile score is checked on production after merge.
  `uv run pytest tests/test_public_site.py tests/test_web.py -k "public or demo or home or how_it_works"`
  - **Installing the sample.** Use an episode made for a non-primary listener,
    never the primary's: the primary's can include `primary_only` sources, which
    nobody else may hear. Listen to the episode first, because what is
    spoken cannot be removed, though a whole segment can be. Then run:

    ```sh
    uv run python -m earbrief.web.sample install var/audio/episodes/<id>.mp3 \
        --drop-chapter "Traffic and weather"
    ```

    This copies the audio byte for byte with every tag but the chapters
    dropped, and writes `episode.json` with the chapter list the page shows.
    Then add each story chapter's `"section"` (a key in `config/sections.yaml`)
    and `"short_title"` to that file by hand; the command does not write them.
    `--drop-chapter TITLE` (repeatable, exact title) cuts that segment's audio
    out first and moves the later chapters up; drop the traffic and weather
    segment, which says where the listener lives. The cut is a stream copy, so
    kept segments are unchanged and only the joins move, by at most a frame.
    The checked-in sample is the 25 November 2026 episode (box episode 5)
    without that segment.

  `uv run pytest tests/test_sample.py`

- **Accounts and sign-in** (EAR-54; spec `docs/specs/accounts.md`, decision
  `docs/decisions/0006-accounts-and-sessions.md`). People can have an account and sign in by
  an emailed single-use link; nothing else uses the session yet.
  - `GET /signin` shows the email form; `POST /signin` mails a link
    `{PUBLIC_BASE_URL}/signin/confirm?t=<token>` to an `active` or `invited` user and always
    answers the same "check your email" page, so it never shows whether an address has an
    account. It is limited to 5 per hour per email and 20 per hour per client address (429),
    counted in Postgres (`rate_events`, keyed hashes under `LISTEN_SALT`) so a deploy does not
    reset them. An address that is not an email is a 400.
  - `GET /signin/confirm?t=` only shows a button: mail scanners fetch links, so only
    `POST /signin/confirm` spends the link (15 minutes, once). Success sets the
    `earbrief_session` cookie (`HttpOnly`, `Secure`, `SameSite=Lax`, 30 days, renewed when used
    more than an hour after the last use) and redirects to `/account` (or to onboarding, below, for a user whose listener is not started); a bad, used or expired
    link is a 400. `POST /signout` ends the session. `GET /account` is today's episode (below); it sends an
    unstarted user to onboarding and is a 404 without a valid session.
  - Link and session tokens are stored only as SHA-256 hashes. The session cookie opens no feed,
    audio or admin route; those keep their tokens. `/feedback` and `/listen` take either a
    token or the session (see Account pages).
  - **Unset means off.** Sign-in is on only when `SMTP_HOST`, `SMTP_USERNAME`, `SMTP_PASSWORD`,
    `MAIL_FROM`, `LISTEN_SALT` and `PUBLIC_BASE_URL` are all set. Otherwise `/signin` says
    sign-in is not open yet, the other routes are 404, and nothing else changes.
  - `uv run python -m earbrief.admin add-user [--admin] [--listener primary|ID]` adds an active
    user. The email is typed at a prompt, never an argument, so it stays out of shell history.
    `--listener primary` links listener 1. It exits 2 with one line for a bad or taken email, a
    missing listener, or one that already has a user.

  - **Waitlist, invites and the cap** (EAR-55; spec `docs/specs/waitlist.md`, decision
    `docs/decisions/0007-waitlist-and-invites.md`), on only when sign-in is on (`/waitlist` is a
    404 and `/admin` has no waitlist section otherwise).
    - `GET/POST /waitlist` takes an email and optional topics (enabled, non-beta ones only; the
      rest are dropped). Every email, new or already on file in any status, gets the same "you're
      on the list" page, and **joining sends no mail**, so the form cannot be used to mail an
      address someone types. Limits: 3 per hour per email, 20 per hour per client address (429).
    - `/admin?t=` shows the slots line, topic demand, and the waitlist ("Waiting (N)", the first
      200 in invite order); `POST /admin/invite?t=`
      invites the next N (1 to 100): never-invited people first, oldest first, lapsed ones after.
      The invite mail goes out after the commit; a mail failure is logged by user id and the
      invite stands.
    - **The cap** counts active users that have a listener, plus live invites; an admin with no
      listener and `add-listener` listeners are outside it. It is `MAX_ACTIVE_LISTENERS`. Two
      admins inviting at once cannot pass it (an advisory lock).
    - **Lapse:** an invite is live for 14 days. After that the link and the user's sign-in stop
      working and the slot is free at once; `lapse_invites` later rewrites the row to
      `waitlisted`, keeping `invited_at`. Nothing depends on a timer.
    - **Activation:** using the invite link, or a sign-in link, makes the user `active` with a
      new listener `listener-<id>` and a profile row. That listener is **unstarted**
      (`listeners.started_at` NULL): the morning run (`all_listeners`) skips it until onboarding
      (EAR-58) starts it. Existing listeners and `add-listener` ones are started.

  - **Onboarding** (EAR-58; spec `docs/specs/onboarding.md`, decision
    `docs/decisions/0010-onboarding.md`), for a signed-in user whose listener is unstarted.
    Two pages. `/onboarding/topics` is one form: topic cards (catalog topics, beta and `local`
    ones left out, region topics in their own fieldset and never pre-checked), optional typed
    words, a time zone and a preview that a script fills as boxes change. "Make my episode" saves
    the topics, seeds the profile, sets the zone, starts the listener, issues the feed token,
    queues the first episode (below) and shows step 2; 5 submits an hour per user, then 429 and
    no model call. Each card's short text and colour are `about` and `section` in
    `config/topics.yaml`, read from the file; a missing or unreadable file gives plain cards.
    The typed text is seeded through the same parse and embed path as `/setup`, for the user's
    own listener, by `onboarding.submit_about`, which the JSON API also calls (OPML is accepted
    there and at `/setup`, not on this page); a model failure never blocks. Step 2,
    `/onboarding/subscribe`, has one-tap links for Apple Podcasts, Overcast and Pocket Casts and
    the private link with a copy button, shown once, in the response that creates it
    (`no-store`); a later visit shows no URL, and `POST /onboarding/feed-link` issues a new one
    (the old link keeps working for seven days, `feed_tokens.GRACE`). With podcast links
    switched off, step 2 says so and offers no new link. `/onboarding/about`, the
    old middle step, only redirects. Chosen topics are stored in `listener_topics`; the ranking does not
    read the table (see "Topic changes" below). Every route is a 404 without a session or without a listener, and a started
    user is sent to `/account` from step 1.
    Finishing is safe to submit twice (the listener row is locked, one setup row, one job) and
    the button disables on submit. With `FIRST_EPISODE_JOBS=1` it queues the first-episode job
    (above); the subscribe page shows its state in a `role="status"` notice and polls
    `GET /onboarding/first-episode` (JSON `state` and `message`, `no-store`, the session user's
    own job only) every 10 seconds for up to 15 minutes, or offers "Check again" without
    JavaScript. `uv run pytest tests/test_jobs.py` covers it.
    **Time zone** (EAR-B32a; spec `docs/specs/time-zone-delivery.md`, decision
    `docs/decisions/0015-time-zone-delivery.md`): onboarding step 1 asks for one
    (`listeners.time_zone`, an IANA name, default `America/New_York`; a script preselects the
    browser's zone; a missing field means ET, an unknown name is a 400 and saves nothing). It is
    changed on `/account/mix` (`POST /account/time-zone`; a missing field is a 400 and changes
    nothing). With `DELIVERY_BY_TIME_ZONE` on, the hourly tick and check schedule by it (see
    "Delivery by time zone" under "Alarms"); with it unset nothing does and the run, the check and
    the feed are unchanged.

  - **Account pages** (EAR-60; spec `docs/specs/account-pages.md`, decision
    `docs/decisions/0012-account-pages.md`; logic in `src/earbrief/account.py`), for a signed-in,
    started user, with a header nav (Today, Your mix, Account). `/account` is "Today": the latest
    published episode in the player (see `/listen`) with a link to add it to a podcast app, or
    the first-episode state. `/account/settings` says who is signed in and links to the podcast
    app page, sign out and account deletion. `/account/mix` is "Your mix" (EAR-B46; spec
    `docs/specs/your-mix.md`): the saved topics (beta ones left out, none gives 400); changes in
    your own words (a model call, 5 an hour, then 429; empty text makes no call), newest first,
    each with a plain sentence and an on/off switch per setting; importing the OPML file a podcast
    app exports (`POST /account/mix/shows`, 5 an hour: one embeddings call that adds the shows to
    the listener's interests, at most 300 in all, and touches no rules, topics or ratings; a
    failure stores nothing. No transaction is open during the call, and two files imported at
    once both keep their shows, the second one's profile vector being an estimate until the next
    import (EAR-B57, `docs/decisions/0037-import-transactions.md`;
    `uv run pytest tests/test_import_transactions.py`). A DOCTYPE is refused in every encoding);
    and the time zone. No script is needed. The old `/account/topics`
    and `/account/rules` pages redirect to it.
    **Topic changes** (EAR-B55; spec `docs/specs/topic-changes.md`, decision
    `docs/decisions/0035-topic-changes-count.md`): topics turned on or off after sign-up, here or with
    `PUT /api/v1/topics`, count from the next episode. A save records only the difference
    (`topic_changes`) and calls no model; turning a topic back before anything is rated undoes the
    change, restoring any earlier one. Before the listener's script, the worker embeds the
    changed catalog topics if needed (one call, shared by all listeners in `topic_vectors`,
    counted in `daily_spend`, skipped when it would eat into the script and TTS reserve). The
    similarity part of ranking is then nudged toward added topics, fading over 60 ratings, and
    away from removed ones; an exploration arm that belongs to a removed topic is sampled as
    "everything else". Profile, rules, arms and ratings are not changed. The primary listener is
    left out, and if anything fails the episode uses the old mix and the next run tries again.
    `uv run pytest tests/test_topic_mix.py` covers it. `/account/feed` ("Your podcast app") explains that the private
    link cannot be shown
    again; `POST /account/feed-link` issues a new one, shown once with `no-store` beside the same podcast
    app buttons as sign-up step 2, and the old
    link keeps working for seven days. With the feed off there is no form. Every page is a 404
    without a session or with sign-in off, and a redirect to onboarding for an unstarted user.
    A session POST whose `Origin` header is present and not the site's gets 403 and changes
    nothing. One exception: `Origin: null`, which browsers send for our own forms because of
    `no-referrer`, is accepted only with `Sec-Fetch-Site: same-origin` (decision
    `docs/decisions/0032-null-origin-on-our-own-forms.md`).
    `uv run pytest tests/test_same_origin.py`
  - **Account deletion** (EAR-60b; spec `docs/specs/account-deletion.md`, decision
    `docs/decisions/0013-account-deletion.md`; `account.delete_account`). `/account/delete`, linked from `/account/settings`, asks
    the user to type "delete", then removes in one transaction every row keyed by their listener
    or user (episodes, segments, ratings, listen events, rules, topics, profile, feed tokens,
    sign-ins, sessions, jobs). The `users` row stays as `deleted` with a placeholder email, so the
    address can sign up again. The admin and the primary listener cannot delete (404), and a
    deletion during an episode build is refused (409, try again in an hour). Their spend moves
    into `retired_spend`, which the global daily cap still counts, so deleting never lowers the
    day's total. Old session, feed link and audio URLs are 404 at once. Nothing is emailed.
    The web mount of audio is read-only, so deleted episode ids go in the `audio_deletions`
    queue. The worker removes `episodes/<id>.mp3` and `segments/<id>/` at the start of each
    `jobs run-next` tick and at the end of every morning run, whether or not `AUDIO_CLEANUP` is
    set (best effort, never fails the run). The cache holds the voiced texts under a hash of
    each, so the same transaction queues those hashes, never the text, in `cache_deletions`
    (migration 0033) before the segments go. The same drain removes `cache/<key>.mp3` unless
    another remaining segment has that key. If web's voice settings are unreadable the account is
    still deleted, one line is logged, and the 7-day cleanup (see Cleanup) removes the clips, as
    it does clips no segment holds any more. S3 copies go only after Peter applies
    `docs/checklists/apps-infra/EAR-60b.md` (adds `--delete` to the sync); until then the EAR-65
    lifecycle rule expires them.
    `uv run pytest tests/test_account_deletion.py`
  - **Session or token for `/feedback` and `/listen`.** With a `t` in the URL the token decides,
    as before, and an invalid one is a 404 even with a session. With no `t`, the session user's
    own listener is used. Forms on a session-reached page carry no `t`. Show notes keep their
    `?t=` links.
    `uv run pytest tests/test_account_pages.py tests/test_web_layout.py`

  `uv run pytest tests/test_onboarding.py tests/test_web_layout.py`

  `uv run pytest tests/test_accounts.py tests/test_accounts_probes.py tests/test_admin.py tests/test_waitlist.py tests/test_waitlist_probes.py`

| Variable | Default | Meaning |
|---|---|---|
| `FEED_TOKEN` | *(none: no feed)* | The feed's secret, 32 random bytes |
| `PUBLIC_BASE_URL` | *(none: no feed)* | e.g. `https://earbrief.peterho.dev` |
| `AUDIO_DIR` | `var/audio` | Where published episodes live |
| `LISTEN_SALT` | *(none: no listen logging)* | Key for hashing IP and user agent, 32 random bytes. Changing it splits every listener's history in two |
| `LEGAL_CONTACT_EMAIL` | *(none: pages say a contact address will be added)* | Address shown on `/privacy` and `/terms` for questions and deletion requests. Not secret |
| `MEDIA_SIGNING_KEY` | *(none: audio and chapters URLs unsigned)* | Signs those URLs per listener and episode, 32 random bytes. Changing it changes every URL, so podcast apps must re-fetch the feed |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1,::1` | Read by uvicorn. Set it to the platform router's address (or `*` if only the router can reach the app), or every listener gets the router's IP. The address is used only for hashing in `listen_events`; the access log never writes it |
| `MAX_ACTIVE_LISTENERS` | `10` | Active listeners plus live invites allowed. Unset or not a non-negative integer means 10 (a bad value logs a warning); 0 invites no one. Needs sign-in on |
| `ADMIN_TOKEN` | *(none: no admin)* | The admin page's secret, 32 random bytes. Separate from `FEED_TOKEN` |
| `LLM_PROVIDER` | *(none: feedback saved without rules)* | Parses typed feedback. `fake` runs the offline parser |
| `PREFERENCES_MODEL` | `small` | The model that turns typed feedback into rules. Live: `gpt-4.1-mini` |
| `EMAIL_IN_SECRET` | *(none: no `/email-in`)* | The bearer secret the email Worker posts with, 32 random bytes. SSM `/earbrief/EMAIL_IN_SECRET` and the Worker secret of the same name |
| `SMTP_HOST` | *(none: sign-in off)* | The SES SMTP endpoint. Not secret |
| `SMTP_PORT` | `587` | STARTTLS port |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | *(none: sign-in off)* | SES SMTP credentials. SSM `/earbrief/SMTP_USERNAME` and `/earbrief/SMTP_PASSWORD` |
| `MAIL_FROM` | *(none: sign-in off)* | The From address, an SES-verified identity. Not secret |
| `EMAIL_IN_SOURCE` | `Forwarded newsletters` | The enabled `email` source forwarded newsletters are stored under |
| `APPLE_BUNDLE_ID` | *(unset: Sign in with Apple off)* | Web service. The `aud` Apple identity tokens must carry, the iOS app's bundle id. Unset: `/api/v1/session/apple` and `/api/v1/me/apple` answer 404 and everything else works. Not secret; deliberately not in `box/docker-compose.box.yml` until the app exists |

### The JSON API (EAR-B26)

The iOS app talks to `/api/v1` (`src/earbrief/web/api.py`; `docs/specs/api.md`, decision 0016). It
is built in three parts: signing in, `me` and account deletion (B26a); topics, rules, episodes,
ratings and the feed link (B26b); onboarding (B26c). All use the same router and auth.

- **Auth is `Authorization: Bearer <token>` and nothing else.** The token comes from
  `POST /api/v1/session` (an emailed link's token) or `POST /api/v1/session/apple`. It is a session
  of kind `api`: 30 days, renewed on use, stored only as a hash. Cookies are never read under
  `/api/v1`, so there is no CSRF to guard, and an `api` token sent as the web cookie opens no page
  (and a `web` cookie is no bearer token).
- **A missing, malformed, over-long, unknown, expired or ended token, a `web` cookie used as a
  bearer token, and a user who is not active all answer 401** `{"error": "unauthenticated"}` with
  `WWW-Authenticate: Bearer` (EI-4 as amended 2026-12-06, `/api/v1` only; EAR-B26d). The app signs
  out on that code and on no other. The other 401s mean the *submitted* token failed, not the
  session: `invalid_token` (a bad Apple identity token) and `invalid_link` (a bad link token).
  Every bearer route can answer the 401, so the table below does not repeat it. A 404 there means
  not found, not this listener's, or no listener; a valid token learns nothing about another
  listener's ids, and that 404 has no `WWW-Authenticate`. With sign-in off (the web's switch), the
  whole API is 404, before any bearer check. Web pages keep 404. Test:
  `scripts/test.sh tests/test_api.py tests/test_api_listener_isolation.py`.
- **Routes so far.** Errors are `{"error": "<code>"}`.

  | Route | Reply | Errors |
  |---|---|---|
  | `POST /signin-link` `{email}` | 202 `{}` always; mails the same link as `/signin`, same limits | 429 |
  | `POST /session` `{link_token}` | 201 `{token, expires_at}`; an invited user is activated | 401 `invalid_link`, 429 |
  | `POST /session/apple` `{identity_token, nonce}` | 201 `{token, expires_at}` | 404 (Apple off), 401 `invalid_token`, 403 `not_invited`, 409 `apple_conflict`, 429 |
  | `DELETE /session` | 204, ends this token | 404 |
  | `GET /me` | `{email, status, apple_linked, listener: {name, started, time_zone, delivery} or null}` | 404 |
  | `POST /me/apple` `{identity_token, nonce}` | 204, links Apple to this account | 404 (Apple off), 401 `unauthenticated` (a bad bearer), 401 `invalid_token` (a bad identity token), 409 `apple_conflict` |
  | `DELETE /me` | 204, deletes the account as `/account/delete` does | 404, 403 `admin`, 409 `busy` |

  **Listener routes (B26b).** Each needs a bearer and the user's listener (none: 404), and works
  whether or not onboarding is finished. Each calls the function the web page calls, so a page and
  the app cannot disagree: `onboarding`, `account` and the new `src/earbrief/episodes.py` (the list,
  an episode's chapters with each story's thumb and lead source, and rating, moved out of
  `app.py`).

  | Route | Reply | Errors |
  |---|---|---|
  | `GET /topics` | `{topics: [{key, name, description, region, region_name, chosen}]}` in catalog order | 404 |
  | `PUT /topics` `{keys}` | 200 `{keys}`; unknown keys are dropped | 404, 422 `no_topics` |
  | `GET /rules` | `{groups: [{id, text, created_at, from_signup, rules: [{index, text, active}]}]}`, newest first | 404 |
  | `POST /rules` `{text}` | 201 `{status, preference_id, rule_count}`; one model call | 404, 422 `empty` / `too_long`, 429 (5 an hour per user, checked before the call) |
  | `PATCH /rules/{preference_id}/{index}` `{active}` | 204 | 404 (not this listener's, or not digits) |
  | `GET /episodes` | `{episodes: [{id, date, title, duration_s}]}`, newest first, at most 50 | 404 |
  | `GET /episodes/{id}` | the episode with `audio_url`, `chapters_url` and `segments` (`segment_id`, `title`, `start_s`, `end_s`, `rating`, `source: {title, url}`, `why: {outlets: [{name, url or null}], independent_sources, exploration, reasons: [text], recorded}`; `segment_id`, `rating`, `source` and `why` are null for the open and sign-off) | 404 (missing, unpublished, no audio, another listener's, or not digits) |
  | `PUT /episodes/{id}/segments/{segment_id}/rating` `{rating: 1 or -1}` | 200 `{segment_id, rating}`; the latest press wins | 404, 422 |
  | `POST /me/feed-link` | 201 `{feed_url}`, shown once and never logged; the old link keeps its grace period | 404 (feed off or no listener) |
  | `PUT /me/time-zone` `{time_zone}` | 200 `{time_zone, delivery}`; this listener only | 404, 422 `time_zone` |
  | `POST /me/shows` `{opml}` | 200 `{added}`; one model call, no transaction open during it | 404 (not started), 422 `opml` / `no_shows`, 429 (5 an hour per user), 503 `unavailable` |

  `audio_url` and `chapters_url` are signed (`?s=`) when `MEDIA_SIGNING_KEY` is set, and absolute
  when `PUBLIC_BASE_URL` is set. With it unset they are the relative path (starting `/`) and the
  route still answers, so a missing setting breaks nothing (EI-11); the app resolves a relative URL
  against its API base. Another listener's episode, segment or rule is 404, as one that does not
  exist (EI-4).

  **Onboarding routes (B26c).** Both call the service the web page calls
  (`onboarding.submit_about`, `onboarding.interpret_setup`), so the page and the app cannot disagree.
  The chosen topics come first (`PUT /topics`).

  | Route | Reply | Errors |
  |---|---|---|
  | `POST /onboarding/about` `{want, dont_want, opml, time_zone}` | 201 `{feed_url}`, `no-store`; `feed_url` is null when the feed is off, and the listener still starts. `want` and `dont_want` are at most 2000 characters, `opml` is the export's text (at most 1 MB), a null `time_zone` is `America/New_York` | 404, 409 `already_started` / `topics_needed`, 422 `time_zone` / `opml` / a field over its limit, 429 (5 an hour per user, checked after the zone and before any model call) |
  | `GET /onboarding/first-episode` | 200 `{state, message}`, `no-store`, the bearer's own job only | 404 |

  A bad zone costs no try; a bad OPML does, as on the web. A model failure never blocks: the text
  is kept with no rules. With `FIRST_EPISODE_JOBS=1` one job is queued; two racing submits write
  one setup row and one job and both get 201 (the second gets a fresh token). Neither the typed
  text nor the OPML is logged. `uv run pytest tests/test_api_onboarding.py`.

  **Listening events (B28a; `docs/specs/listen-events.md`, decision 0018).**
  `POST /listen-events` `{events: [{id, episode_id, chapter, kind, position_ms, occurred_at}]}`
  (1 to 100; `kind` is `start`, `complete`, `skip` or `stop`; `chapter` is the index in the
  episode's `segments`; `occurred_at` carries an offset; integers are strict) answers 200
  `{accepted, duplicates, rejected}`, 404, 422, or 429 (60 batches an hour per user, checked first).
  Events go to `app_listen_events` (migration 0031), de-duplicated per listener by `id`. The server
  sets `segment_id` from the chapter index and refuses, one by one, an episode that is not the
  listener's published one (the same answer as a missing one, EI-4), a chapter out of range, and an
  `occurred_at` over 5 minutes ahead or 30 days old. No device data is stored and the one log line
  per call holds counts and the listener id. The profile update, the bandit and `follow_up_bonus`
  read it (EAR-B29), and `/admin/metrics` shows an "App listening (last 30 days)" table: per
  story position, chapters started and the share completed and skipped (latest complete or skip,
  every listener, thumbs ignored; a sentence instead when there are none). Account deletion removes
  the rows. `uv run pytest tests/test_listen_events.py`.

  The emailed link is the web's (`/signin/confirm?t=...`); the app takes its `t` and posts it to
  `/api/v1/session`. Opening it in the app needs universal links, which is Peter's signing work
  (`docs/checklists/after-merge.md`); until then a listener pastes the link in.
- **Sign in with Apple (`src/earbrief/apple.py`).** On `APPLE_BUNDLE_ID` only. The identity token's
  signature is checked against Apple's published keys (RS256 only, fetched with `httpx`, cached,
  refetched for an unknown `kid` at most once a minute), then the audience, issuer, expiry (60 s
  leeway) and nonce: the app sends the raw nonce and the token must carry its SHA-256. **Apple never
  creates an account** (the product is invite-only). A `sub` already linked signs in; otherwise a
  verified email that is not a private relay address and matches an active or invited user is linked
  (`users.apple_sub`, migration 0030) and signs in, activating an invited user as a used invite link
  does. Anything else is 403 `not_invited` and nothing is stored. A private relay user signs in by
  link, then links Apple with `POST /me/apple`. A different `sub` on an already linked account, or
  a `sub` held by another user, is 409. Deleting the account clears `apple_sub`.
- **Limits and logs.** Session and Apple sign-ins: 20 an hour per client address (keyed hash).
  No identity token, bearer token, link token or email is logged, and the access log writes no
  headers (EI-8).
- **Sections and story lengths (EAR-B42).** Each segment of `GET /api/v1/episodes/{id}` has
  `section` (`{"key", "label"}`, null for the open, sign-off, local segment and unlisted topics).
  Each episode in `GET /api/v1/episodes` has `stories` (`[{"section", "duration_s"}]`, the story
  chapters in order with the detail's lengths), null when no story is timed. Both are optional, so
  installed apps ignore them. `uv run pytest tests/test_story_sections.py`
- **Missed days and topic sections (EAR-B50).** `GET /api/v1/episodes` has `missed`: a date when the
  daily run for it finished and this listener has no published episode for it, else null. Each topic
  in `GET /api/v1/topics` has `section` (`{"key", "label"}` from `config/topics.yaml` and
  `config/sections.yaml`, null when it has none). Both are optional. `uv run pytest tests/test_api_b50.py`
- **The schema** is served at `GET /api/v1/openapi.json` (only `/api/v1` routes; the framework's
  `/openapi.json`, `/docs` and `/redoc` are off) and committed at `docs/api/openapi.json`. A test
  fails when they differ. After changing a route, regenerate the copy:
  `uv run python -m earbrief.web.api --write-schema`.

  `uv run pytest tests/test_api.py tests/test_api_listener.py tests/test_episodes.py tests/test_apple.py`

### The iOS app (EAR-B27)

The app is in `ios/`: SwiftUI, iOS 17 or later, no packages (`docs/specs/ios-app.md`, decision
0017). It talks only to `/api/v1`. It has the API client for every route, sign-in by emailed link or
Apple, the token in the Keychain, onboarding as on the web (topics, your own words with an optional
OPML file, subscribe links, first-episode state), and three tabs (EAR-B49, decision 0038): Today
(EAR-B50: today's episode with its stories as blocks in their section colours, a tap playing from
that story; or "Making your first episode", "No episode today" or the offline screen), Earlier (the
other episodes by week, marked "On this phone" when downloaded) and Your mix (Topics, "In your own words" and
Settings: new feed link, sign out, link Apple, delete account). Opening an episode shows Now playing
over the tabs (B28b); closing it or changing tab keeps it playing, with a mini player above the tab
bar. After a stream fails, the next play fetches the episode again, because the signed audio URL may
have expired, and carries on from the same place. It has:
chapters, background and lock-screen audio, downloads for offline listening, thumbs, and start,
complete, skip and stop events per chapter, queued on disk while offline and sent to
`POST /api/v1/listen-events`. Each story chapter has an info button (`info.circle`, "Sources and why: <title>") that opens the sources-and-why sheet (`SegmentWhyView`, text from `WhyContent`): the reasons, the source count and the outlets as links, from the `why` already in the episode reply, with no network call and no change to playback. The unit tests cover the tracker, queue, model and downloads; playback
on a device is checked after merge.

- **Offline (EAR-B50, decision 0039).** The app keeps who is signed in, the episode list and the
  details of the newest and downloaded episodes, without signed links, so it opens and plays a
  download with no network. It reloads on coming to the front and when the network returns, and the
  copy is deleted whenever the login ends.
- **A dead session signs out from any call.** When a call that sent a bearer gets 401
  `unauthenticated`, `APIClient` clears the Keychain token and fires one hook
  (`UnauthenticatedHook`); `AuthModel` subscribes and moves to the sign-in screen, with no message.
  The call still throws. `invalid_token` and `invalid_link` do not sign out. A 404 from `me()` at
  launch still clears the token (sign-in off).

- **Tests:** `scripts/ios-test.sh` generates the Xcode project from `ios/project.yml` (XcodeGen),
  builds the app and runs the unit tests on the first available iPhone simulator, with no signing.
  It ends with `== ios checks passed`.
- **Look:** colours, type and spacing are in `ios/Earbrief/Views/Theme.swift`, matched to the web's
  `earbrief.css` by a test. `scripts/ios-screens.sh` saves screenshots of made-up sample screens,
  which exist only in Debug builds.
- **CI does not build it**, and neither does `scripts/test.sh`: macOS runners cost money. Run the
  script before merging a change under `ios/`.
- **The schema check:** the tests read `docs/api/openapi.json` and fail if a route the client calls
  is renamed or removed, or a new route has no client method.
- The generated `ios/Earbrief.xcodeproj` and `ios/build/` are git-ignored; `ios/` is in
  `.dockerignore`. See `ios/README.md` for pointing a Debug build at a local server.

### Alarms: spend cap and missed publish

`src/earbrief/guards.py` holds both alarms from design section 11.

Before each paid stage (normalize, script, TTS) the run adds that stage's estimate
to the day's spend so far. If the total is over the cap, the run stops before the
stage, exits 1 and sends a push notification. The day's usage is stored in
`daily_spend`, so retries count against the same cap, and the total is written to
`episodes.cost_cents` at publish.

The missed-publish check needs a scheduler entry at 06:00 alongside the run:

```sh
python -m earbrief.guards check-published   # --date YYYY-MM-DD, default today (UTC)
```

It sends one notification unless the day's episode is `published`. It exits 0 when
it ran, 1 when the alert could not be delivered or the database could not be read,
and 2 when `NTFY_TOPIC` is unset.

| Variable | Default | Meaning |
|---|---|---|
| `DAILY_SPEND_CAP_CENTS` | `33` | The most one episode date may spend |
| `GLOBAL_DAILY_SPEND_CENTS` | *(none: no global cap)* | The most one episode date may spend across all listeners; no new listener episode starts past it. A positive integer: 0, a negative number or text logs a warning and means no cap. The box sets 300 once, in the shared settings, so every service that builds an episode (`worker`, `tick`, `jobs`) has it (Peter, 2026-12-10) |
| `FIRST_EPISODE_JOBS` | *(unset)* | Web service. `1`: finishing onboarding queues a first-episode job. Anything else: none is queued and the subscribe page says the first episode comes from the next daily run (`delivery_words.first_episode`). The box sets `1` on `web` (EAR-67) |
| `LISTENER_CONCURRENCY` | `1` | How many listener episodes after the primary's run at once. An integer from 1 to 8: anything else logs a warning and means 1. The box sets `2` |
| `LLM_CENTS_PER_MILLION_TOKENS` | `200` | One blended rate for every model. About twice the real gpt-4.1-mini + gpt-4.1 mix (~100), so the cap trips early. The box sets `100`: at 200 an ordinary day of 100-120k tokens trips the default cap |
| `TTS_CENTS_PER_THOUSAND_CHARACTERS` | `3` | Set `1.5` for `tts-1` ($15 per million characters) |
| `NTFY_TOPIC` | *(none)* | The ntfy topic. Anyone who knows it can read and post, so treat it as a secret |
| `NTFY_SERVER` | `https://ntfy.sh` | The ntfy server |

Ingest sends the same kind of notification when it auto-disables a source after
five consecutive failures: the source's id and name and its last error, one per
source, best effort (`NTFY_TOPIC` unset or ntfy down is logged and ingest carries
on). Tests: `tests/test_ingest.py -k disable`.

To receive alerts, install the ntfy app and subscribe to the topic.

### Measured cost and run time (EAR-47)

`eval/run_costs.py` aggregates `pipeline_runs` on a restore of production (read-only, through the
same `_snapshot` guard as `eval/cluster_threshold.py`; only aggregates are printed):

```
uv run python -m eval.run_costs --snapshot-url postgresql+psycopg://earbrief:earbrief@localhost:5433/earbrief_snapshot
uv run pytest tests/test_run_costs.py
```

**What was measured** (snapshot of 2026-12-09: 10 days, 2026-11-30 to 2026-12-09, 10 runs, all
`published`, one listener, one run per day). Seconds unless stated; median / p90 / max:

| | Median | p90 | Max |
|---|---|---|---|
| ingest (shared) | 2.9 | 3.1 | 3.4 |
| normalize (shared) | 653 | 727 | 913 |
| cluster (shared) | 4.6 | 4.9 | 4.9 |
| shared stages, summed | 661 | 734 | 921 |
| script | 25 | 33 | 60 |
| tts | 29 | 32 | 34 |
| publish | 22 | 25 | 26 |
| per-listener stages, summed (script, tts, publish, local, sessionize, profile; no run recorded a `rank` stage) | 79 | 87 | 117 |
| whole run, start to finish | 740 | 820 | 1,038 |
| tokens per run | 114,676 | 122,255 | 127,035 |
| TTS characters per run | 6,191 | 6,750 | 6,869 |
| cost per run, cents | 19.86 | 22.35 | 23.01 |

Run time splits cleanly into shared and per-listener stages, because `stage_ms` is recorded per
stage. Normalize is about 88% of the run. **Cost does not split**: tokens, characters and cost are
one total per run, and with one listener every run built the shared stories, so the shared cost per
day and the per-listener cost (script, judge, TTS) cannot be told apart. The 19.86 cents is the
shared day plus one listener. Cost is priced at the rates in force when the run was recorded.

**The gap.** The story's bar is 7 days with a second listener on at least 3 of them. The snapshot
has 10 days and no day with a second listener. Not measured: the marginal cost and run time of a
second listener, whether a listener who reuses the day's stories really skips normalize, and any
effect of `LISTENER_CONCURRENCY` above 1 (database, provider rate limits). To fill it: add a test
listener on the box (`python -m earbrief.admin add-listener`), take a new snapshot after 3 mornings
and rerun the command.

**Defaults the numbers imply** (implied by one-listener data; none is measured with two):

- `MAX_ACTIVE_LISTENERS`: keep 10 in code; the box sets 6 for launch, Peter plus five (EAR-67). The
  cap counts the primary only once a user is linked to it. If none is, ten capped listeners mean at
  least eleven runs (`add-listener` listeners come on top). The primary's run ends by 1,038 s at
  worst; each further listener added at most 117 s of their own stages on the measured days (and no
  shared stages, once the day's stories are built). The primary plus ten listeners at concurrency 1
  end by about 1,038 + 10 x 117 = 2,210 s, inside the 3,600 s between 05:00 and 06:00, with about
  39% to spare. The 117 s sums every per-listener stage, including `local`, which only the primary
  runs, so it likely overstates a later listener. Concurrency 2 would roughly halve the listener part.
- `LISTENER_CONCURRENCY`: keep 1 in code and 2 on the box. At 117 s per listener, even concurrency 1
  fits about 20 listeners before 06:00, so 2 is headroom, not need. A higher value is unmeasured.
- `GLOBAL_DAILY_SPEND_CENTS`: set to 300 on the box, once for every service that builds an episode (Peter, 2026-12-10); unset in code (no cap). Eleven runs at the whole-run median of 19.9 cents is about 218 cents, and at the most
  expensive measured day (23.0) about 253; this is an upper estimate because each listener after the
  first does not repeat the shared cost. 300 covers eleven runs at the measured maximum with about
  15% headroom. Under decision 0008 a day can still pass the cap by up to `LISTENER_CONCURRENCY`
  per-listener caps (2 x 33 cents on the box), since episodes already running finish. Revisit once
  the gap is filled.

No code default was changed: the implied values are not more conservative than today's.

### Delivery by time zone (EAR-B32b)

Spec `docs/specs/time-zone-delivery.md` Part B, decision `docs/decisions/0015-time-zone-delivery.md`
(`src/earbrief/delivery.py`). With `DELIVERY_BY_TIME_ZONE` on, each listener's episode is built at
05:00 in their own zone, dated by their local date, and missed at 06:00 local.

**What pages and apps say about delivery (EAR-B56, `docs/specs/delivery-words.md`).**
`src/earbrief/delivery_words.py` is the only place that writes a delivery time: with the flag off,
"5am New York time" (when the one daily run starts; never converted, and no finish time is
promised); with it on, "usually ready by 6am in your time zone". Sign-up, Your mix, Today, the
subscribe page, `/how-it-works`, the first-episode reply and `listener.delivery` on `GET /api/v1/me`
use it, and a test fails on a time written anywhere else.
`uv run pytest tests/test_delivery_words.py`

| Variable | Default | Meaning |
|---|---|---|
| `DELIVERY_BY_TIME_ZONE` | *(unset: off)* | `1` or `true` turns it on; anything else is off, and every command behaves as before. Set on the box by Peter after merge, not in compose. `web` reads it too, through the same `DeliveryConfig`, for wording only |
| `SHARED_REFRESH_MINUTES` | `180` | How long a tick reuses the shared stages (ingest, normalize, cluster) built by an earlier tick. Clamped to 30-1440; text means 180. Read only with the flag on |

| Command | Flag off | Flag on |
|---|---|---|
| `worker` | UTC date, every started listener (as before) | a tick at the current time |
| `worker --tick` | logs "delivery by time zone is off", exits 0, builds nothing | a tick |
| `worker --date D` | the dated run | still the dated run (every started listener, date `D`); not a tick |
| `check-published` | as before (`--date`, default today UTC) | a tick check |
| `check-published --tick` | sends nothing, exits 0 | a tick check |

A **tick** builds each started listener whose local time is in [05:00, 06:00) and who has no
published episode for their local date. Two listeners due in one tick can carry different dates
(Pacific/Kiritimati and Pacific/Honolulu). The primary is built first, then whoever has waited
longest, each judged by their own local date (see "Who builds first"). A failure choosing a listener
is logged by id and skipped, and a crash while building one costs only that listener (see "With more
than one listener"), so neither costs another's episode.
A `time_zone` outside the list counts as `America/New_York`, logged once per tick. A rerun is
idempotent per (listener, date): a published episode is left alone and a failed one resumes (EI-6).
Ticks run on the hour in UTC, so a zone on the :30 or :45 (Asia/Kolkata, Asia/Kathmandu) is built
at 05:30 or 05:45 local, not at 05:00, and a tick the
box misses is not caught up: that hour's listeners get no episode until their next day (the check
names them).

The shared stages run when the primary is due (05:00 ET) and are reused by later ticks within
`SHARED_REFRESH_MINUTES`; a tick finding them older runs them again. When they last finished is
kept in `shared_stage_runs`, apart from `morning_runs`, which stays the primary's morning run: a
tick without the primary never ends the first-episode jobs' quiet window (04:45-08:00 ET) and
`latest_built_date` still names a date with stories. The story window keeps its 48 hours and ends
at the tick's time (plus a 30-minute allowance for stories with no publication time, which are
dated by when they were fetched).

The **tick check** (`check-published --tick`, hourly) sends one push naming every listener (by
name, as today's check does) whose local time is in [06:00, 07:00), who started before 05:00 local and has no published
episode for their local date. One who started later is the first-episode job's. An unreachable
database alerts as before. First-episode jobs, flag on, build yesterday's local date before 05:00
local and today's from 05:00 local. Tests: `tests/test_delivery_tick.py`.

### Production database (RDS)

Production runs on Postgres 18 on RDS. The app's own login cannot
`CREATE EXTENSION`, so **before the first migration, the RDS master user
enables pgvector once** on the earbrief database:

```sh
psql "postgresql://<master>@<rds-host>/earbrief" -c 'CREATE EXTENSION IF NOT EXISTS vector;'
DATABASE_URL=postgresql+psycopg://<app-login>@<rds-host>/earbrief uv run alembic upgrade head
```

Migration 0001 also says `CREATE EXTENSION IF NOT EXISTS vector`. Once the
extension exists, that is a no-op for the app login, because Postgres checks
for the extension before it checks privileges.

Two entry points ship from the one package:

```sh
uv run worker    # the nightly pipeline
uv run web       # the RSS/audio service, on $PORT (default 8000)
```

Provider code sits behind `LLMClient` (`src/earbrief/llm.py`) and `TTSClient`
(`src/earbrief/tts.py`). Tests bind the fakes in those modules, so the suite
never makes a paid API call.
