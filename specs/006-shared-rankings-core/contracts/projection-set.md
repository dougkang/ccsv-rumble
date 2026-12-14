# Contract: `data/projection-set.json`

Written by `ffcore fit` (run from xlift during the attended capture); read by this repo's
scheduled run and by xlift. Replaces `data/projections.csv` as the ranking's projection input
(FR-014). Parsed only by `ffcore.contract.parse_projection_set`.

## Shape

UTF-8 JSON, keys sorted, written by `ffcore.fit.dump_projection_set` so the same set always
serializes to the same bytes.

```json
{
  "schema_version": 1,
  "source": "ffcore-fit",
  "ffcore_version": "0.1.0",
  "produced_at": "2026-11-02T08:41:10-08:00",
  "base_stats": ["pts","reb","ast","stl","blk","tpm","to","fgm","fga","ftm","fta"],
  "categories": ["pts","reb","ast","stl","blk","tpm","to","fg_pct","ft_pct"],
  "fit": {"half_life_games": 40.0, "season_weight": 0.25, "shrink_k": 5,
          "games_per_period": 3, "fragility": "dab_tag"},
  "weekly_spread": [41.2, 15.8, 10.1, 3.9, 3.1, 6.0, 6.4, 0.031, 0.052],
  "spread_seed": 20261024,
  "spread_iterations": 4000,
  "players": [
    {"player_id": "nba.p.5473", "mean": [26.5, 4.2, 6.7, 0.9, 0.3, 2.2, 2.9, 8.9, 19.1, 6.4, 7.2],
     "chol": [[...], ...], "availability": 0.91, "expected_games": 2.73, "games_found": 62}
  ]
}
```

(Values above are illustrative.)

## Rules

| Rule | Failure |
|---|---|
| `schema_version` is a known version | `CaptureError` |
| `base_stats` and `categories` equal the format's, in order | `CaptureError` |
| `weekly_spread` has one value per category, each > 0 | `CaptureError` |
| `produced_at` has a UTC offset | `CaptureError` |
| `player_id` unique, Yahoo form `nba.p.<n>` | `CaptureError` |
| `mean` has one value per base stat, none negative | `CaptureError` |
| `chol` is lower-triangular, base-stat sized, or `null` | `CaptureError` |
| `0 ≤ availability ≤ 1`, `expected_games ≥ 0` | `CaptureError` |

A rostered player missing from `players` is **not** an error: it is an unprojected player (FR-025).

## Reader obligations (this repo)

1. Archive the file **verbatim** as `raw-projection-set.json` in the week's entry before parsing
   (Principle III), and the parsed set as `projections.json`.
2. Check staleness against the week's matchup `captured_at` (week 0: the run's archived
   `acquired_at`), never the wall clock (FR-016a).
3. Missing, invalid or stale: week 0 → publish nothing, exit non-zero, notify. In season → rank
   without a roster prior, publish, notify with the reason and the set's age.

## Writer obligations (`ffcore fit`)

1. Key every player by Yahoo id, resolved through xlift's Yahoo→NBA mapping. Omit, don't zero,
   players with no mapping or no fit.
2. Compute `weekly_spread` from the same day's rosters with the recorded seed and iterations.
3. Write atomically (temporary file, then rename), so a reader never sees half a file.
