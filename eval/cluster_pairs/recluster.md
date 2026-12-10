# Re-clustering in memory

Episode dates 2026-11-24 to 2026-12-10 (exclusive), greedy stage only, parent links not simulated.

| | old (0.82) | new (0.92) |
|---|---|---|
| stories | 3518 | 3775 |
| multi-source stories (count >= 2) | 154 | 47 |
| mean source count | 1.06 | 1.01 |
| `same` pairs in one story | 73 | 0 |
| `different` pairs in one story | 8 | 0 |

Moving 0.82 to 0.92 (raising the threshold) changes co-clustered `same` pairs by -73 and co-clustered `different` pairs by -8; multi-source stories by -107.
