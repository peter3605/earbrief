# Clustering threshold metrics

Pairs above 0.92 are not sampled and are assumed to merge under every candidate, so
weighted precision is a lower bound on precision over all pairs at or above t.

| t | n | false merges | P weighted | P unweighted | R weighted |
|---|---|---|---|---|---|
| 0.70 | 198 | 63 | 0.560 | 0.682 | 1.000 |
| 0.72 | 180 | 53 | 0.588 | 0.706 | 0.847 |
| 0.74 | 162 | 42 | 0.639 | 0.741 | 0.733 |
| 0.76 | 144 | 33 | 0.675 | 0.771 | 0.616 |
| 0.78 | 126 | 19 | 0.818 | 0.849 | 0.568 |
| 0.80 | 108 | 16 | 0.813 | 0.852 | 0.423 |
| 0.82 | 90 | 11 | 0.845 | 0.878 | 0.327 |
| 0.84 | 72 | 8 | 0.850 | 0.889 | 0.228 |
| 0.86 | 54 | 3 | 0.936 | 0.944 | 0.149 |
| 0.88 | 36 | 2 | 0.930 | 0.944 | 0.082 |
| 0.90 | 18 | 0 | 1.000 | 1.000 | 0.033 |

| bin | population | sampled | same | different |
|---|---|---|---|---|
| 0.70 | 389 | 18 | 8 | 10 |
| 0.72 | 331 | 18 | 7 | 11 |
| 0.74 | 262 | 18 | 9 | 9 |
| 0.76 | 248 | 18 | 4 | 14 |
| 0.78 | 196 | 18 | 15 | 3 |
| 0.80 | 150 | 18 | 13 | 5 |
| 0.82 | 134 | 18 | 15 | 3 |
| 0.84 | 122 | 18 | 13 | 5 |
| 0.86 | 80 | 18 | 17 | 1 |
| 0.88 | 63 | 18 | 16 | 2 |
| 0.90 | 37 | 18 | 18 | 0 |

## The 0.95 rule

Lowest threshold with weighted precision >= 0.95: 0.90

This is reported, not the choice. The threshold in use is `DEFAULT_THRESHOLD` = 0.86, Peter's decision, in `eval/cluster_pairs/README.md`, "Decision".
