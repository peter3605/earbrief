# How the sample was labelled (EAR-44)

No item text is kept here; the pairs are in `pairs.csv`.

## Procedure

- `sample` wrote a blind worksheet with no similarity and no bin, in shuffled order.
- Two agent labellers each read both items' headlines and summaries and labelled every pair
  independently. No model API calls were made.
- The orchestrator settled every disagreement by reading the pair, and wrote the final label to
  `pairs.csv`.

## Label rule

- `same`: both items report the same specific real-world event: the same incident, announcement,
  release, filing, game or decision, so that one outlet's item corroborates the other's. Different
  angles, quotes or levels of detail on that one event are still `same`.
- `different`: anything else, including the same topic or company on different events, a
  follow-up with a new development (a parent story), a preview versus a result, analysis or a
  distinct follow-up beside a news report, and two unrelated items that share words.

## Result

- 198 pairs; the labellers agreed on 193 (97.5%).
- 5 disagreements settled: 4 to `different`, 1 to `same`.
- Final labels: 135 `same`, 63 `different`.
