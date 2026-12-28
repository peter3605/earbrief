# 0036: What we say about delivery times

Date: 2026-12-28. Story: EAR-B56. Spec: `docs/specs/delivery-words.md`.

## Decision

- **Say the real start, in New York time, while delivery by time zone is off.** Not converted: the zone picker changes
  without a reload, and a converted time is wrong again whenever one country changes its clocks before the other.
- **Say when we start, never when we finish.** The code guarantees no finish. With the flag on, "usually ready by 6am".
- **One module writes the words and reads the flag through the worker's own `DeliveryConfig`.** Both ways of
  setting the flag (the shared `*settings` block, or SSM into `.env`) already reach the web service, so compose does
  not change and web and worker cannot differ after a deploy.
- **The API sends the sentence** (`listener.delivery` on `/me`), so the iPhone app never writes its own.
- **The home page headline "made for you each morning" stays.** It is Peter's approved headline, describes the show and names no
  time. It is loose for someone in Asia, where the run falls in the evening; that is under "Needs Peter".

## Rejected

- Converting to the listener's zone, for the reasons above.
- Removing any mention of time: people reasonably ask, and the real answer is short.
