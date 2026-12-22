# Permission requests (EAR-72)

Two requests cover the four sports topics that are one public outlet short: NFL, NBA, Soccer (The
Guardian) and NHL (Daily Faceoff). Drafted 2026-12-21; Peter sends them. Both sources stay
`primary_only` until a yes arrives.

## 1. The Guardian (NFL, NBA, Soccer)

- [x] Send through the licensing form at <https://syndication.theguardian.com/>. The form was not
      opened while drafting: automated fetches of theguardian.com are refused. A web search named
      this form as the route for reuse requests. It also gave `syndication@theguardian.com`, but
      for API quota requests, so use that only if the form does not fit.
- [x] Date sent: 2026-12-21

Subject: Permission request: short AI summaries of Guardian RSS items in a free, invite-only podcast

> Hello,
>
> I'm asking for permission to use items from four Guardian RSS feeds in a small personal project,
> and would like to know if that is possible and on what terms.
>
> The project, earbrief (https://earbrief.peterho.dev), makes a private daily news podcast for each
> listener. It is free and invite-only, with about ten listeners at most and no advertising or
> subscriptions.
>
> How it would use your content:
>
> - It reads only the text in the RSS feed. It does not fetch the full articles.
> - An AI model (OpenAI's, through its API) writes a short summary, which is read aloud by an AI
>   voice. Each episode says at the start that it is AI-generated.
> - The episode notes link to every original article.
> - It does not republish full articles or images.
>
> The feeds are NFL (theguardian.com/sport/nfl/rss), NBA (theguardian.com/sport/nba/rss), football
> (theguardian.com/football/rss) and world news (theguardian.com/world/rss).
>
> I already use these feeds for my own episode. I would like your permission before including the
> sports feeds in other listeners' episodes, and to confirm that the world news feed may be
> included too.
>
> If you need particular attribution wording, or a limit on length or number of listeners, I'm
> happy to follow it. If the answer is no, I will keep these feeds out of other listeners' episodes.
>
> Thank you,
> Peter Ho

## 2. Daily Faceoff (NHL)

- [x] Send through the contact form at <https://www.dailyfaceoff.com/contact-us>. No permissions
      address was found. Fallback: the Contact option of its parent, The Nation Network
      (<https://thenationnetwork.com/>).
- [x] Date sent: 2026-12-21

Subject or reason: Permission request: short AI summaries of your RSS items in a free, invite-only podcast

> Hello,
>
> Could you pass this to whoever handles content permissions?
>
> I'm asking for permission to use items from the Daily Faceoff RSS feed (dailyfaceoff.com/feed) in
> a small personal project, earbrief (https://earbrief.peterho.dev). It makes a private daily news
> podcast for each listener. It is free and invite-only, with about ten listeners at most and no
> advertising or subscriptions.
>
> It reads only the text in the RSS feed, not the full articles. An AI model (OpenAI's, through its
> API) writes a short summary, which is read aloud by an AI voice, and each episode says at the
> start that it is AI-generated. The episode notes link to every original article. It does not
> republish full articles or images.
>
> I already use the feed for my own episode, and would like your permission before including it in
> other listeners' episodes. I'm happy to follow any attribution wording or limits you need. If the
> answer is no, I will keep the feed out of other listeners' episodes.
>
> Thank you,
> Peter Ho

## When an answer arrives

- **Yes:** record the date and any conditions in `docs/source-terms.md`, delete the source's
  `primary_only` mark in `config/sources.yaml`, unhide its topic in `config/topics.yaml`, rerun the
  recount and run `scripts/test.sh`.
- **No:** record it in `docs/source-terms.md`; the topic stays hidden. A Guardian no that covers
  world news also means marking The Guardian World `primary_only`. World news keeps NPR and BBC.
- **No reply:** the topic stays hidden. Launch does not wait.
