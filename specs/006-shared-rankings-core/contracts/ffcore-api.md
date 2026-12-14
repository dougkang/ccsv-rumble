# Contract: `ffcore` public API

The interface both repositories code against. Anything not listed here is internal to `ffcore` and
may change in any release. A breaking change to anything listed here is a MAJOR version bump.

Shapes are defined in [../data-model.md](../data-model.md). All functions in the **pure core** take
and return in-memory values, perform no I/O, use the standard library only, and are deterministic
(FR-004, FR-004a, research R2).

## Pure core (`ffcore`, no extras)

### `ffcore.scoring`

```python
NINE_CAT_EACH: ScoringFormat          # this league: standings="category"
NINE_CAT_MOST: ScoringFormat          # same categories, standings="matchup"

def compare(a: CategoryLine, b: CategoryLine, category: Category) -> float
    # 1.0 / 0.5 / 0.0 from a's side. Direction, ratio-from-totals, and the zero-attempt rule (R4).

def category_results(a: CategoryLine, b: CategoryLine, fmt: ScoringFormat) -> tuple[CategoryResult, ...]
    # One W/L/T per category, canonical order.

def matchup_standing(a: CategoryLine, b: CategoryLine, fmt: ScoringFormat) -> tuple[float, float, float]
    # (wins, losses, ties) this matchup adds to a's standings under fmt.standings:
    # "category" -> counts over nine categories; "matchup" -> one W, L or T.

def all_play(totals: Mapping[TeamId, CategoryLine], fmt: ScoringFormat) -> dict[TeamId, float]
    # Category all-play win rate: comparisons won against every other team, ties 1/2, / (cats x (N-1)).
```

### `ffcore.strength`

```python
def phi(x: float) -> float
    # Standard normal CDF. Same approximation in pure and vectorized forms (conformance-tested).

def team_totals(rosters: Mapping[TeamId, Sequence[RosterEntry]], projections: ProjectionSet,
                fmt: ScoringFormat) -> dict[TeamId, TeamProjection]
    # Per-period projected base-stat totals over ACTIVE slots; unprojected players counted, not zeroed.

def strength(team_totals: Mapping[TeamId, TeamProjection], projections: ProjectionSet,
             fmt: ScoringFormat) -> dict[TeamId, TeamStrength]
    # Closed-form expected category wins against every other team (research R5, FR-021).

def coverage(team_totals: Mapping[TeamId, TeamProjection]) -> CoverageVerdict
    # Same floors as today's projected-grid check (FR-017).
```

### `ffcore.contract`

```python
def parse_rosters(text: str) -> RosterCapture
def parse_matchups(text: str, *, source: str) -> tuple[MatchupRow, ...]
def validate_week(rows: Sequence[MatchupRow], week: int, fmt: ScoringFormat,
                  *, now: datetime) -> WeekVerdict          # shared FR-019 checks
def parse_draft_results(text: str) -> DraftResults
def parse_projection_set(text: str) -> ProjectionSet        # see projection-set.md
def is_stale(projections: ProjectionSet, *, captured_at: datetime) -> bool   # > 7 days (FR-016a)
    # captured_at: the week's matchup capture time; at week 0, the run's archived acquired_at.

class CaptureError(ValueError): ...   # every parse/validation failure; message names the defect
```

Errors are values the caller turns into its own failure path: this repo maps `CaptureError` to a
Principle II failure (publish nothing, notify); xlift reports it from the loader.

**One implementation in the ranking path.** `ffcore.scoring` and `ffcore.strength` always run
their stdlib code. Installing `[fit]` never switches them to numpy, so a development machine with
the extra and the scheduled run without it rank identically. Vectorized code lives only in
`ffcore.fit`, for xlift's simulations and xLift sweeps.

## `ffcore[fit]` (numpy)

```python
def fit_projections(game_logs: Mapping[str, GameWindow], availability: Mapping[str, float],
                    fmt: ScoringFormat, *, params: FitParams, as_of: date) -> dict[str, PlayerProjection]
    # Uses only games before as_of (research R9: as-of fits for the before/after comparison).
def weekly_spread(rosters, projections, fmt, *, seed: int, iterations: int) -> tuple[float, ...]
def build_projection_set(projections, spread, *, params, produced_at, seed, iterations) -> ProjectionSet
def dump_projection_set(ps: ProjectionSet) -> str            # canonical JSON, sorted keys
def simulate_team(...)                                       # xlift's Monte Carlo, unchanged in behavior
vectorized: VectorizedFormat                                 # numpy compare/category_values for fmt,
                                                             # generated from the same Category declarations
```

Inputs are in memory: xlift's data layer reads game logs, availability and the Yahoo→NBA mapping
from its database and passes them in (FR-004a, research R12).

## `ffcore[capture]`

Command line only; no importable API is promised.

```text
ffcore capture rosters  --out <ccsv-rumble>/data
ffcore capture matchups --out <ccsv-rumble>/data [--week N]
ffcore capture draft    --out <ccsv-rumble>/data
ffcore capture daily    --out <ccsv-rumble>/data      # rosters + matchups, then fit (via xlift)
ffcore fit --out <ccsv-rumble>/data/projection-set.json [--as-of YYYY-MM-DD]
                                                      # run from xlift, which supplies game logs and
                                                      # the Yahoo->NBA mapping; --as-of for research R9
```

Output files follow [capture-formats.md](capture-formats.md).

## Conformance suite

`ffcore` ships `ffcore.conformance` with a case table and a runner. Each consumer runs it in its own
test suite against the version it pins:

```python
from ffcore.conformance import run_all
def test_ffcore_conformance(): run_all()        # fails with the first disagreeing case
```

Cases: each category's direction; exact ties; equal percentages from different attempts; zero
attempts on one side and both; category results and standings under both formats; all-play counts;
`phi` against reference values. When `[fit]` is installed, also: scalar `compare` vs vectorized
compare (exact), stdlib strength vs vectorized strength (within 1e-9), and closed-form strength vs
seeded Monte Carlo (within simulation tolerance).
