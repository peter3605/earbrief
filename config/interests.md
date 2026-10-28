# Interests

Cold-start seed for the profile (DESIGN.md §9.0) and the brief for curating
sources (EAR-08). Interest statements are embedded as written, so they are
phrases, not keywords.

Location: Washington, DC metro area.

## What I want to hear most mornings

- the biggest world news overnight: what happened and a short explanation of why it matters
- US national politics and policy: decisions that were made and what they change, not campaign horse-race chatter
- Washington DC area news: local government, transit and what affects daily life in the region
- science and health research findings explained plainly, with what is actually established versus preliminary
- results from last night's NFL, NBA, MLB and NHL games, with a short take on what decided them
- how the Ravens, Orioles, Wizards, Capitals and D.C. United did, and what it means for their season
- soccer results from the major leagues and competitions, with brief match analysis
- tennis, golf and Formula 1 results and standings, with a quick read on what they mean
- AI models and products that actually shipped, and what they can really do
- big tech business: earnings, strategy and regulation at Apple, Google, Microsoft, Amazon, Meta and Nvidia
- software engineering, cloud infrastructure and open-source developments that matter to working developers
- how the stock market moved yesterday and the main reason why
- notable single-stock moves and major earnings reports, with the reason behind the move
- macroeconomic drivers: Federal Reserve decisions, interest rates, inflation and jobs data

## What I don't want

- celebrity and entertainment gossip
- rumors and "sources say" speculation, including sports transfer and trade rumors
- unconfirmed reports that only one outlet is carrying
- hot takes and opinion pieces presented as news

## Teams

Baltimore teams first; Washington where Baltimore has no team in that league.

- NFL: Baltimore Ravens
- MLB: Baltimore Orioles
- NBA: Washington Wizards
- NHL: Washington Capitals
- MLS: D.C. United

## Topics

- world news
- US national politics and policy
- Washington DC local news
- science and health
- US major-league sports: NFL, NBA, MLB, NHL
- soccer
- tennis, golf, Formula 1
- AI
- big tech business
- software engineering and cloud infrastructure
- stock market, earnings and macroeconomics
- DC-area traffic (see note below)
- DC-area weather (see note below)

## Outlets I trust

No current outlets. EAR-08 should propose an allowlist against the source
classes in DESIGN.md §3 and verify each feed resolves. Starting points:

- Wire: AP, Reuters
- National and world: NPR, BBC News
- DC local: WTOP, WAMU, Washington Post local section
- Sports: ESPN, official league sites
- Tech: Ars Technica, The Verge, company engineering blogs
- Markets: Reuters markets, Federal Reserve press releases, BLS data releases

## Not covered by the current pipeline

Traffic and weather are wanted every morning, but they are live local data,
not news stories, so the cluster-and-corroborate pipeline cannot produce them.
They need their own segment type and data sources (e.g. National Weather
Service Sterling office; DDOT, VDOT and WMATA alerts). Not yet on the backlog.
