# Source terms of use

Compiled 2026-12-01. Research, not legal advice; Peter decides in EAR-49.

Use today: a private feed for one listener. Use next: AI-written summaries for a small, free,
invite-only public audience, with links back to the source. Terms that allow private reading may
not allow that second use.

`no terms found` means this research found no feed-specific terms. It does not mean none exist,
and where a page could not be fetched the row says so. Replacements are candidates only: none
has been fetched or checked for terms, a working feed or independence (EAR-51 does that after
Peter decides), except NASA, a candidate that EAR-51 added to the allowlist.

Replacement candidates must be publishers' own feeds, never aggregators or press-release re-runs
(DESIGN.md §3, "No aggregators").

`replace` is used where an outlet with its own reporting can stand in; `ask permission` where the
source is hard to replace.

## Decisions (EAR-49, 2026-12-21)

- Public-domain sources stay public: NASA, FDA, Federal Reserve, BLS, SEC.
- Forwarded newsletters stay private to the listener who forwarded them (EAR-50).
- Sources whose terms say personal use only feed the primary listener's episode only, never
  other listeners'. EAR-70 built the `primary_only` flag in
  `config/sources.yaml` and marked them; a test keeps the flag and the Decision column the same.
- On 2026-12-21 Peter made the 20 sources whose terms were not read public (EAR-71), without the
  terms being quoted here. EAR-48 records NPR's feed terms as personal and noncommercial, and BBC
  feeds were historically for personal use; any source can be flagged `primary_only` again.
- Permission is asked only where the recount leaves a sports topic without two public outlets
  (EAR-72). EAR-48's replacement candidates are not pursued: their terms are unchecked too.
- Nothing is dropped, so `config/sources.yaml` does not change in this story.
- EAR-73 (2026-12-21) added a second outlet for each of the six topics left hidden: Politico,
  The 51st, The Guardian NFL, NBA and Football, and Daily Faceoff (NHL). None of their terms could be
  read, so each is `primary_only` until Peter decides. To make one public, delete its mark in
  `config/sources.yaml`, set its Decision here, and drop `hidden` and the other `primary_only`
  names from its topic in `config/topics.yaml`.
- EAR-72 (2026-12-21): Peter sent permission requests to The Guardian (NFL, NBA, Football and World
  feeds) and Daily Faceoff (NHL); no answer yet. The sports feeds stay `primary_only` and their
  topics hidden until one arrives. The requests are in `docs/checklists/ear-72-permission.md`.

| Source | Terms link | Feed terms | Quote | Recommendation | Notes | Decision |
|---|---|---|---|---|---|---|
| NPR News | <https://www.npr.org/about-npr/179876898/terms-of-use> | no terms found | none | replace | npr.org's terms went unread (timed out on five attempts). The replace rests on the story's note that NPR's RSS terms are personal and noncommercial; Peter to confirm in EAR-49. Replace with: Al Jazeera English (aljazeera.com/xml/rss/all.xml), DW (rss.dw.com/rdf/rss-en-all). | keep (Peter, EAR-71, 2026-12-21) |
| BBC News World | <https://www.bbc.co.uk/usingthebbc/terms/can-i-share-bbc-content/> | no terms found | none | ask permission | Fetch refused for bbc.co.uk; not read. Feeds were historically for personal use (not verified). | keep (Peter, EAR-71, 2026-12-21) |
| The Guardian World | <https://www.theguardian.com/help/feeds> | no terms found | none | ask permission | Fetch refused for theguardian.com; not read. | keep (Peter, EAR-71, 2026-12-21) |
| PBS NewsHour Politics | <https://www.pbs.org/about/about-pbs/terms-of-use/> | personal use only | "use or exploit any Information for commercial purposes" | replace | Terms prohibit this (Section 1); podcasts are personal, noncommercial only (Section 7). RSS not mentioned. Replace with: The Hill (thehill.com/feed), Politico (rss.politico.com/politics-news.xml). | primary only |
| Politico | <https://www.politico.com/terms-of-service> | no terms found | none | ask permission | Fetch refused for politico.com; not read. Trust 0.80 proposed. | primary only until Peter decides (EAR-73) |
| NPR Science | <https://www.npr.org/about-npr/179876898/terms-of-use> | no terms found | none | replace | npr.org's terms went unread (timed out on five attempts); the replace rests on the story's note on NPR's personal, noncommercial RSS terms, to be confirmed by Peter in EAR-49. Replace with: no candidate yet. NASA is already on the allowlist (EAR-51). | keep (Peter, EAR-71, 2026-12-21) |
| NASA | <https://www.nasa.gov/nasa-brand-center/images-and-media/> | public domain | "generally are not subject to copyright in the United States." | keep | NASA asks to be acknowledged; its logos and third-party images are excepted. | keep |
| FDA press releases | <https://www.fda.gov/about-fda/about-website/website-policies> | public domain | "They are in the public domain and may be republished, reprinted" | keep | Page also says credit is appreciated, not required; "unless otherwise noted". | keep |
| WTOP Local | <https://wtop.com/terms-of-use/> | personal use only | "download, print or view individual pages at the Site for private, noncommercial use" | ask permission | No RSS terms; the page also bars reselling and systematic compiling without written permission. | primary only |
| WAMU | <https://wamu.org/terms-of-use/> | no terms found | none | ask permission | Page returned 403; not read. NPR member station per story notes; its terms may follow NPR's. | keep (Peter, EAR-71, 2026-12-21) |
| The 51st | <https://51st.news/about/> | no terms found | none | ask permission | No terms page found (/terms/ is 404; the home and About pages name none), so terms not read. Trust 0.80 proposed. | primary only until Peter decides (EAR-73) |
| ESPN NFL | <https://disneytermsofuse.com/english/> | personal use only | "for your personal, noncommercial use only," | replace | Disney terms (ESPN's owner); Quote is from Section 2A (Consumer License). Replace with: Pro Football Network (profootballnetwork.com/feed), Bleacher Report NFL (bleacherreport.com/articles/feed?tag_id=19); Pro Football Talk is already on the allowlist. | primary only |
| ESPN NBA | <https://disneytermsofuse.com/english/> | personal use only | "for your personal, noncommercial use only," | replace | As ESPN NFL (Section 2A). Replace with: no candidate yet. New York Post NBA is already on the allowlist. | primary only |
| ESPN MLB | <https://disneytermsofuse.com/english/> | personal use only | "for your personal, noncommercial use only," | replace | As ESPN NFL (Section 2A). Replace with: Sportsnet MLB (sportsnet.ca/baseball/feed); the Orioles feed is already on the allowlist. | primary only |
| ESPN NHL | <https://disneytermsofuse.com/english/> | personal use only | "for your personal, noncommercial use only," | replace | As ESPN NFL (Section 2A). Replace with: Sportsnet NHL (sportsnet.ca/hockey/feed), The Hockey News (thehockeynews.com/rss); New York Post NHL is already on the allowlist. | primary only |
| New York Post NFL | <https://nypost.com/terms-of-use/> | no terms found | none | ask permission | Fetch refused for nypost.com; not read. | keep (Peter, EAR-71, 2026-12-21) |
| New York Post NBA | <https://nypost.com/terms-of-use/> | no terms found | none | ask permission | As New York Post NFL. | keep (Peter, EAR-71, 2026-12-21) |
| New York Post NHL | <https://nypost.com/terms-of-use/> | no terms found | none | ask permission | As New York Post NFL. | keep (Peter, EAR-71, 2026-12-21) |
| The Guardian NFL | <https://www.theguardian.com/help/feeds> | no terms found | none | ask permission | As The Guardian World: fetch refused, not read. Staff reporting plus credited agency copy. Trust 0.80 proposed. | primary only until Peter decides (EAR-73) |
| The Guardian NBA | <https://www.theguardian.com/help/feeds> | no terms found | none | ask permission | As The Guardian World: fetch refused, not read. Staff reporting plus credited agency copy. Trust 0.80 proposed. | primary only until Peter decides (EAR-73) |
| Daily Faceoff | <https://www.dailyfaceoff.com/> | no terms found | none | ask permission | No terms page found (/terms-of-use is 404; the home page links none), so terms not read. NHL news, some fantasy and betting pieces. Trust 0.80 proposed. | primary only until Peter decides (EAR-73) |
| Pro Football Talk | <https://www.nbcuniversal.com/terms> | personal use only | "for your personal use, and only in accordance with these TOS." | ask permission | NBCUniversal general terms, Section 2.1 (licence to use the NBCUniversal Services, i.e. site content); no RSS mention. | primary only |
| Baltimore Ravens | <https://www.nfl.com/legal/terms> | personal use only | "solely for your own individual non-commercial and informational purposes only" | ask permission | NFL terms (Section 1.3); the Ravens site's own terms returned 404, so whether they apply is unverified. | primary only |
| Baltimore Orioles (MLB.com) | <https://www.mlb.com/official-information/terms-of-use> | no terms found | none | ask permission | Page returned 406; not read. | keep (Peter, EAR-71, 2026-12-21) |
| ESPN Soccer | <https://disneytermsofuse.com/english/> | personal use only | "for your personal, noncommercial use only," | replace | As ESPN NFL (Section 2A). Replace with: Sky Sports football (skysports.com/rss/12040), Football365 (football365.com/feed). | primary only |
| BBC Sport Football | <https://www.bbc.co.uk/usingthebbc/terms/can-i-share-bbc-content/> | no terms found | none | ask permission | As BBC News World: fetch refused. | keep (Peter, EAR-71, 2026-12-21) |
| The Guardian Football | <https://www.theguardian.com/help/feeds> | no terms found | none | ask permission | As The Guardian World: fetch refused, not read. Staff reporting plus credited agency copy. Trust 0.80 proposed. | primary only until Peter decides (EAR-73) |
| BBC Sport Tennis | <https://www.bbc.co.uk/usingthebbc/terms/can-i-share-bbc-content/> | no terms found | none | ask permission | As BBC News World: fetch refused. | keep (Peter, EAR-71, 2026-12-21) |
| BBC Sport Golf | <https://www.bbc.co.uk/usingthebbc/terms/can-i-share-bbc-content/> | no terms found | none | ask permission | As BBC News World: fetch refused. | keep (Peter, EAR-71, 2026-12-21) |
| Formula 1 | <https://account.formula1.com/#/en/terms> | no terms found | none | ask permission | Fetched page held only navigation, no terms text. | keep (Peter, EAR-71, 2026-12-21) |
| Ars Technica | <https://www.condenast.com/user-agreement> | no terms found | none | ask permission | Fetch refused for condenast.com; not read. | keep (Peter, EAR-71, 2026-12-21) |
| The Verge | <https://www.voxmedia.com/legal/terms-of-use> | no terms found | none | ask permission | Fetch refused for voxmedia.com; not read. | keep (Peter, EAR-71, 2026-12-21) |
| OpenAI News | <https://openai.com/policies/terms-of-use/> | no terms found | none | ask permission | Terms cover OpenAI's services, not its news feed; RSS not mentioned. | keep (Peter, EAR-71, 2026-12-21) |
| Google AI Blog | <https://policies.google.com/terms> | no terms found | none | ask permission | Google's terms cover its services; nothing about the blog feed. | keep (Peter, EAR-71, 2026-12-21) |
| AWS News Blog | <https://aws.amazon.com/terms/> | personal use only | "limited license to access and make personal use of the AWS Site" | ask permission | Site terms; the page also says the licence excludes resale or commercial use. Blogs not mentioned. | primary only |
| The GitHub Blog | <https://docs.github.com/en/site-policy/github-terms/github-terms-of-service> | no terms found | none | ask permission | Terms cover the service; nothing about the blog. | keep (Peter, EAR-71, 2026-12-21) |
| The Cloudflare Blog | <https://www.cloudflare.com/website-terms/> | no terms found | none | ask permission | General reservation only ("you may not make use of the Materials" without authorisation); no feed terms; bars automated scraping. | keep (Peter, EAR-71, 2026-12-21) |
| CNBC Top News | <https://www.nbcuniversal.com/terms> | personal use only | "for your personal use, and only in accordance with these TOS." | ask permission | NBCUniversal general terms, Section 2.1 (licence to use the NBCUniversal Services, i.e. site content); no mention of CNBC or RSS. | primary only |
| CNBC Earnings | <https://www.nbcuniversal.com/terms> | personal use only | "for your personal use, and only in accordance with these TOS." | ask permission | As CNBC Top News. | primary only |
| MarketWatch Top Stories | <https://www.dowjones.com/terms-of-use/> | no terms found | none | ask permission | Fetch refused for dowjones.com; not read. | keep (Peter, EAR-71, 2026-12-21) |
| Federal Reserve press releases | <https://www.federalreserve.gov/disclaimer.htm> | public domain | "is in the public domain and may be copied and distributed without permission" | keep | Board asks to be cited as source; third-party material excepted. | keep |
| BLS latest numbers | <https://www.bls.gov/opub/copyright-information.htm> | public domain | "You are free to use our public domain material without specific permission" | keep | Asks for citation; previously copyrighted photos excepted. | keep |
| SEC press releases | <https://www.sec.gov/about/privacy-information> | public domain | "is considered public information and may be copied or further distributed" | keep | Page says "public information", not "public domain"; asks for citation, not for logos. | keep |
| Forwarded newsletters | n/a | no terms found | none | ask permission | Not a website: content is whatever a listener forwards, under the sender's own terms. Scoping to the forwarding listener is EAR-50. | keep (forwarder only, EAR-50) |

## Topic recount (EAR-70, rerun for EAR-71 and EAR-73, 2026-12-21)

What `config/topics.yaml` offers once a `primary_only` source can no longer be an outlet. Public
outlets are counted by publisher. Public needs two; beta is one primary source at trust 0.85 or
more, and is not offered at onboarding; hidden is offered to nobody. The 20 sources EAR-71 made
public are counted. The six EAR-73 added are not, being `primary_only`, so no status changed; if
Peter makes one public, its topic has two public outlets.

| Topic | Public outlets | Status |
|---|---|---|
| World news | NPR News, BBC News World, The Guardian World | public |
| US politics and policy | NPR News | hidden |
| Business and markets | MarketWatch Top Stories, Federal Reserve press releases, BLS latest numbers, SEC press releases | public |
| Technology | Ars Technica, The Verge | public |
| Artificial intelligence | OpenAI News, Google AI Blog, Ars Technica, The Verge | public |
| Software and cloud | The GitHub Blog, The Cloudflare Blog, Ars Technica | public |
| Science | NPR Science, NASA | public |
| Health and medicine | FDA press releases | beta |
| NFL | New York Post NFL | hidden |
| NBA | New York Post NBA | hidden |
| MLB | Baltimore Orioles (MLB.com) | beta |
| NHL | New York Post NHL | hidden |
| Soccer | BBC Sport Football | hidden |
| DC local news | WAMU | hidden |
| DC traffic and weather | none (live local data, no outlets) | public |

## Method

Each publisher's terms page was fetched with WebFetch on 2026-12-01 and the quotes copied from
the text it returned. The eleven quotes were checked word for word against the fetched pages.
One fetch per page, plus retries where noted.

- Fetched and quoted: PBS, WTOP, Disney (ESPN), NBCUniversal, NFL, AWS, Federal
  Reserve, BLS, SEC, NASA, FDA.
- Fetched, no usable feed terms: OpenAI, Google, GitHub, Cloudflare,
  Formula 1 (navigation only).
- Could not fetch: NPR (timed out on five attempts), WAMU (403), MLB (406), Ravens (404), BBC,
  Guardian, New York Post, Condé Nast, Vox, Dow Jones (tool refused the host); for EAR-73 on
  2026-12-21, Politico (tool refused the host), The 51st and Daily Faceoff (no terms page). These
  rows say `no terms found`, which means not read; do not take it as "no terms".
- Uncertain: whether NFL terms cover the Ravens site; whether NBCUniversal's general terms govern
  CNBC and PFT feeds; every replacement candidate.
- NASA and FDA rows were added 2026-12-02 (EAR-51), each fetched once and quoted.
- Forwarded newsletters has no link (`n/a`): no publisher exists.
