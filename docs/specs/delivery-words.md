# What we say about when an episode arrives

Story: EAR-B56. Decision: 0036. Schedule: `docs/specs/time-zone-delivery.md`, decision 0015 (unchanged here).

## The facts

- `DELIVERY_BY_TIME_ZONE` off (production today): one run a day starts at 05:00 New York time, for everyone. That is 2am
  in Los Angeles, usually 10am in London (9am for the weeks the clocks are out of step) and 6pm or 7pm in Tokyo.
- On: each listener's build starts between 05:00 and 06:00 local. Usually ready by 6am; not guaranteed.
- Nothing guarantees a finish time, so no text gives one as a promise.

## The one place: `src/earbrief/delivery_words.py`

Pure functions; each takes `by_time_zone: bool`, the flag. No other module, template or app writes a delivery time or
says "morning" or "tomorrow" about when an episode comes.

| Function | Flag off | Flag on |
|---|---|---|
| `schedule(on)` | "We start making your episode at 5am New York time every day." | "Your episode is usually ready by 6am in your time zone." |
| `first_episode(on)` | "We’ll make your first episode in the next daily run, which starts at 5am New York time." | "Your first episode arrives in the morning, usually by 6am in your time zone." |
| `run_start(on)` | "05:00 ET" | "05:00 local" |

- The New York hour comes from one constant beside `delivery.BUILD_FROM` that says the timer itself lives in apps-infra.
- Times are not converted: the zone picker changes without a reload, and a converted time goes stale when clocks
  change. "New York time" is always right.
- The flag is read once per process with `delivery.DeliveryConfig.from_env()`: `WebConfig` gains
  `delivery_by_time_zone: bool = False`. It is never a second parser.

## Where the words appear

- `_time_zone_select.html` (sign-up step 1 and Your mix): the label is "Your time zone". `schedule` is a hint under the
  select, tied to it with `aria-describedby`.
- Sign-up step 1, yellow panel: with `first_episode_jobs`, "It’s usually ready within five minutes." as today; else
  `first_episode`.
- `jobs.MESSAGES` "none" and "later": `first_episode`. `MESSAGES` becomes a function of state and flag, used by
  Today, the subscribe page, its polling route and `GET /api/v1/first-episode` (or whatever that route is called).
- `/how-it-works`: `run_start` in the diagram; "Their first episode arrives the next morning." becomes "Their first
  episode is made in the next daily run."
- `GET /api/v1/me`: `listener` gains `delivery: str`, which is `schedule`. Additive.
- The iPhone app's empty list says "No episodes yet. Your first one will appear here when it’s ready."

Left as they are: "made for you each morning" on the home page and share card (decision 0036), `/setup` (the
primary's own page), "Until tomorrow." at the end of an episode, "tomorrow’s episode learns from it" on the
home page, and "builds every listener's episode each morning" on How it is built (it describes the worker).
