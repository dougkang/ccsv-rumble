# Data Model: Shared Rankings Core

In-memory shapes the shared package (`ffcore`) accepts and returns (FR-004a), plus what this repo
archives. All are immutable values. Field types are given in Python terms because both consumers are
Python; the authoritative signatures are in [contracts/ffcore-api.md](contracts/ffcore-api.md).

## Scoring

### Category

| Field | Type | Rule |
|---|---|---|
| `key` | str | `pts`, `reb`, `ast`, `stl`, `blk`, `tpm`, `to`, `fg_pct`, `ft_pct` |
| `kind` | `"additive"` \| `"ratio"` | ratio requires `numerator` and `denominator` |
| `stat` | str \| None | base stat for an additive category |
| `numerator`, `denominator` | str \| None | base stats for a ratio (`fgm`/`fga`, `ftm`/`fta`) |
| `higher_is_better` | bool | `False` only for `to` |

### ScoringFormat

| Field | Type | Rule |
|---|---|---|
| `id` | str | e.g. `nine-cat-each` |
| `categories` | tuple[Category, ...] | order is the canonical category order everywhere |
| `base_stats` | tuple[str, ...] | `pts reb ast stl blk tpm to fgm fga ftm fta` |
| `standings` | `"category"` \| `"matchup"` | `"category"` = H2H Each Category (this league) |
| `zero_attempts` | fixed rule | zero attempts loses to any attempts, ties zero (research R4) |

### CategoryResult

`"W"`, `"L"` or `"T"`, from one team's side, for one category of one matchup. A tie is worth ½
wherever results are summed.

### CategoryLine (weekly totals)

Integer base-stat totals for one team for one week: the 11 `base_stats`. No percentage is stored;
ratios are computed at comparison time from makes and attempts. Same shape as this repo's existing
`CategoryLine`.

## League data (capture contract)

### RosterEntry

| Field | Type | Rule |
|---|---|---|
| `team_id` | str | `t.01`–`t.18` |
| `player_id` | str | Yahoo id, `nba.p.<n>` |
| `name` | str | display only; matching is by id |
| `positions` | tuple[str, ...] | raw eligibility |
| `status` | str | `IL`, `IL+`, `NA` bar an active slot |

### MatchupRow

One team's side of one matchup in one week: `week`, `matchup`, `team_id`, `team_name`,
`opponent_id`, the 11 base-stat totals, `fg_pct_display`, `ft_pct_display`, `cat_wins`,
`captured_at`, `week_start`, `week_end`. Validation (shared, FR-019): every team present once per
week; pairs symmetric; totals integers; displayed percentages reconcile with makes/attempts;
`cat_wins` agrees with the totals under the format; capture after `week_end` for a final week.

### LeagueCapture

`rosters: dict[team_id, tuple[RosterEntry, ...]]`, `team_names`, `managers`, `matchups:
tuple[MatchupRow, ...]`, `format_version: int` (files without one are version 1, FR-020).

## Projections

### PlayerProjection

| Field | Type | Rule |
|---|---|---|
| `player_id` | str | Yahoo id |
| `mean` | tuple[float, ...] | per-game mean per base stat, `base_stats` order |
| `chol` | tuple[tuple[float, ...], ...] \| None | per-game covariance Cholesky factor; None if not fittable |
| `availability` | float | 0–1, under the default fragility penalty |
| `expected_games` | float | per period: games per period × availability |
| `games_found` | int | games the fit used (diagnostic) |

### ProjectionSet

| Field | Type | Rule |
|---|---|---|
| `players` | tuple[PlayerProjection, ...] | unique `player_id` |
| `weekly_spread` | tuple[float, ...] | *s_c* per category, canonical order, each > 0 |
| `spread_seed`, `spread_iterations` | int | FR-022 |
| `fit` | mapping | half-life, season weight, window, shrinkage K, games per period |
| `produced_at` | datetime (tz-aware) | for staleness (FR-016a) |
| `source` | str | e.g. `ffcore-fit` |
| `ffcore_version` | str | the version that produced it |
| `schema_version` | int | starts at 1 |

**Staleness**: stale when `captured_at − produced_at > 7 days`, where `captured_at` is the week's
matchup capture time (in season) or the run's archived `acquired_at` (week 0, which has no matchup
rows). Missing and stale are handled the same (FR-016a).

## Team strength

### TeamStrength

| Field | Type | Rule |
|---|---|---|
| `team_id` | str | |
| `keys` | tuple[float, ...] | per-period category keys, direction-adjusted |
| `expected_wins` | float | W(t) = Σ_c Σ_{u≠t} Φ((k_tc − k_uc)/s_c), 0–153 |
| `by_category` | tuple[float, ...] | expected wins per category, sums to `expected_wins` |
| `filled_slots` | int | active slots with a projected player |
| `unprojected_count` | int | rostered players absent from the projection set (FR-025) |

`prior = expected_wins / 153` (research R5).

## Ranking (this repo, v2)

### RankingEntry (internal, archived; never published)

`team_id`, `rank`, `power_score`, `performance` (recency-weighted CAW), `roster_prior`,
`performance_weight`, `luck` (actual category win rate − CAW), `luck_band`. Replaces v1's `emw` and
`caw` fields.

### Archived entry (per week)

Adds `raw-projection-set.json` (verbatim) next to the existing `projections.json` (parsed).
`internal.json` records `algorithm_version` (`v2`), `scoring_format`, and the `ffcore` version.

**Replay dispatch** (research R1): `algorithm_version == current` → recompute; older → render from
`publishable.json`.

## State transitions

```
capture (attended) ──► data/rosters/*.csv, data/matchups/*.csv
fit (attended)     ──► data/projection-set.json
scheduled run      ──► reads both, archives them, ranks (v2), renders, publishes
replay             ──► archive only; recompute if v2, render-from-report if v1
```
