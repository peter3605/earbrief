# 0028: The listener who has waited longest builds first

Story: EAR-B39. Date: 2026-12-24.

## Decision
After the primary, a run builds listeners by the date of their last published episode, oldest first.
A listener with no episode waits from the day they started. Ties are broken by a hash of the date
and the listener's id. The contract is in `docs/specs/run-concurrency.md`, "Who goes first".

## Why
Order by id means that when the global cap runs out, the same newest listeners lose every day.
Oldest wait first is a queue: whoever is left out today is ahead tomorrow. With a cap that fits half
of the listeners, everyone has an episode within two days.

- **The hash, not a position that rotates:** a position shifts for everyone when a listener joins or
  leaves between a run and its rerun. The hash of one listener's id and date does not.
- **Episodes from the run's own date are ignored** so a rerun keeps the order (EI-6).
- **Started date, not "never" as oldest:** otherwise each day's new listeners would go ahead of
  people who have already missed a day.

## Cost
A listener whose build fails every day stays near the front and spends first. Their per-run cap
bounds that, and the failure is on the last line of the log each morning. No limit is changed.
