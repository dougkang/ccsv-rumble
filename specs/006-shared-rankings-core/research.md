# Research: Shared Rankings Core

Decisions behind [plan.md](plan.md). Each one records what was chosen, why, and what was rejected.
Facts about the current code come from reading this repository at `origin/main` (`6a0e7c2`) and
xlift at `/Users/dhk/dev/ff-model` (`29c2264` plus uncommitted spec-010 work).

---

## R1. Replaying weeks published under an older algorithm

**Finding.** `cli._render_archived` re-ranks every archived week with today's code: it calls
`build_ranking` and `draft_score.score` on the archived snapshot, and `render_page` stamps the
current `config.ALGORITHM_VERSION` (`render/html.py:99`). Today that is correct: replaying week 0
on `main` matches the published `pages:week-00.html` byte for byte (verified 2026-10-29 with
`verify --week 0 --generated-at 2026-10-23`). After v2 lands it stops being correct, because the
new code ranks old weeks differently.

The same mechanism already threatens open PR #30, which changes `record_string` from `0-0` to
`0-0-0`. Its golden files were regenerated, which hides that a replay of the published week 0 and
week 1 pages would no longer match them.

**Decision.** Replay dispatches on the `algorithm_version` recorded in the week's archived
`internal.json`:

- **Same as the current version**: recompute, as today. Replay then proves both the ranking and
  the render.
- **Older version**: render from the archived `publishable.json`, which holds the complete report
  the page was rendered from (teams, ranks, records, luck bands, flags, events). The version stamp
  comes from the archive, not from `config`.

**Rationale.** Principle I needs a published page to be reproducible from its archive; the archived
report *is* archive content, so rendering from it satisfies Principle I and Principle III ("runnable
against an archived snapshot"). It also satisfies FR-002/SC-002: this repo keeps no frozen copy of
the v1 ranking or the v1 record format. What is lost is re-deriving an *old* ranking from raw data,
which a retired algorithm has no further use for; the v1→v2 before/after comparison (R9) is run
once, while v1 code still exists, and kept in the PR.

**Sequencing consequence.** This change must land before, or together with, PR #30. Otherwise
merging #30 breaks byte-identical replay of the two published pages.

**Alternatives rejected.**
- *Keep v1 frozen in this repo and dispatch to it.* Exact, but leaves a second copy of the category
  rules and ranking (violates FR-002, SC-002) that must still be maintained against model changes.
- *Re-render old weeks with the new algorithm.* Violates FR-012 and SC-005: published history would
  change after the fact.

---

## R2. What the scheduled run may depend on

**Finding.** This repo has three runtime dependencies (`httpx`, `anthropic`, `jinja2`) and no
numpy. xlift's scoring, simulation and xLift code are numpy-vectorized (`ScoringFormat.compare`,
`simulate_team`, `xlift._odds`).

The only numbers the ranking needs from xlift's model are, per team, its per-period category keys
(projected totals), and, per category, one league-level weekly difference spread *s_c*. With 18
teams × 17 opponents × 9 categories, the closed form
`W(t) = Σ_c Σ_{u≠t} Φ((k_tc − k_uc) / s_c)` is 2,754 normal-CDF evaluations: trivial in plain
Python.

**Decision.** The shared package splits into a **pure core** that uses the standard library only,
and **optional extras** that carry heavier dependencies:

| Part | Dependencies | Installed by |
|---|---|---|
| `ffcore` core: scoring format, category comparison, team strength, capture parsers, projection-set schema | stdlib only | both projects; the scheduled run |
| `ffcore[fit]`: projection fitting, Monte Carlo simulation, weekly spread, vectorized compare | numpy | xlift; the attended fit step |
| `ffcore[capture]`: browser-driven Yahoo capture, daily refresh | stdlib + browser scripts | the attended capture step |

The vectorized compare in `[fit]` is generated from the same category declarations as the scalar
one in the core, and the conformance suite (R4) asserts they agree on every case. That keeps one
definition of each rule (FR-002) while letting xlift stay vectorized.

**Rationale.** FR-006 and this repo's dependency restraint: the scheduled run gains exactly one
dependency, `ffcore` itself, justified by FR-001/FR-002, and nothing transitive. It also removes
any dependence on numpy's random streams staying stable across versions, since the run never draws
random numbers (R5).

**Alternatives rejected.**
- *numpy in the scheduled run.* Workable, but adds a large transitive dependency for 2,754 CDF
  evaluations, and puts a random-number generator inside the ranking path.
- *Monte Carlo in the scheduled run, seeded.* Reproducible only while numpy's generator is
  bit-stable; ranking-path randomness is exactly what Principle I asks to keep out.

---

## R3. Where the package lives and how it is pinned

**Decision.** A separate Python project at `core/` in the xlift repository, distribution and import
name `ffcore`, versioned independently of xlift's app. Releases are git tags `ffcore-vMAJOR.MINOR.PATCH`.

- **xlift** depends on it by path, as a uv workspace member, so its tools always use the core at
  the same commit.
- **ccsv-rumble** depends on a tag:
  `ffcore @ git+https://github.com/dougkang/xlift@ffcore-v0.1.0#subdirectory=core`. `uv.lock`
  pins the resolved commit. Upgrading is a one-line change to that tag, reviewed like any other.

**Rationale.** FR-003: a commit in xlift cannot reach the published page until this repo moves its
pin. The xlift repository is public, so installing needs no credential (Principle V).

**Alternatives rejected.** Publishing to PyPI (a release channel to maintain for one consumer); a
git submodule (pins well, but couples checkouts and the scheduled job's clone).

---

## R4. Category rules: the zero-attempt conflict

**Finding.** The two projects disagree today on a ratio category when one team has no attempts:

- **ccsv-rumble** (`rank/allplay.compare_category`, data-model.md §2 of spec 001): zero attempts
  **loses** to any team with attempts, and ties another team with none.
- **xlift** (`ScoringFormat.compare`, `xlift._odds`): a missing ratio is NaN, and NaN comparisons
  become a **tie** (a coin flip in the probability math).

**Decision.** The shared rule is ccsv-rumble's: zero attempts loses to any attempts, ties zero
attempts. In the probability math, a team with zero expected attempts has P(win) = 0 against a team
with any, and 0.5 against another with none.

**Rationale.** It is the rule the published pages have always used, so adopting it changes no
published result. It is also the rule a manager would expect: a team that took no free throws has
no free-throw percentage to win with. For xlift the change only matters for a team projected to
take no attempts in a period, which does not occur with a full roster.

**Needs maintainer confirmation before implementation:** whether Yahoo itself scores 0 FTA as a
loss or a tie. If Yahoo ties it, the shared rule follows Yahoo and published history is unaffected
anyway: no team has had zero FGA or FTA in any captured 2026-27 week (checked 2026-10-29 across
`data/matchups.csv` and the five daily files on the `data-week1-captures` branch).

**Conformance suite.** One table of cases, owned by `ffcore`, run by both projects: each
category's direction (TO lower wins), exact ties, ratio ties at equal percentages from different
attempt counts, zero attempts on one side and on both, all-play counts, and the scalar-vs-vectorized
agreement from R2.

---

## R5. Team strength: one definition

**Finding.** xlift has two team-strength computations: a seeded Monte Carlo expected record
(Impact Analysis's headline), and the closed-form W used by xLift. They agree only approximately.
SC-004 needs one.

**Decision.** Team strength is the closed form, with a per-category weekly spread:

- Per team, its **per-period projected totals**: for each active rostered player, per-game means ×
  expected games, summed in base stats (makes and attempts for ratios), then turned into category
  keys. Ratio keys are computed from summed makes and attempts, never averaged.
- Per category, the **weekly difference spread** *s_c*: √2 × the median over teams of one team's
  simulated per-period SD (xlift's `weekly_spread`). It is computed **at fit time** by the seeded
  simulation in `ffcore[fit]` and stored in the projection set, with the seed and iteration count
  (FR-022).
- **Expected category record** for team *t* against team *u* in category *c*: Φ((k_tc − k_uc) /
  s_c), so equal keys give exactly 0.5 (FR-021's ½·P(tie)). Summed over the other 17 teams and nine
  categories, it is W(t).
- The ranking's roster prior is **W(t) / (9 × 17)**: a per-comparison expected win rate.
- **Period = one matchup week.** xlift defines `GAMES_PER_PERIOD = 3` as "a typical strategic week:
  games per player per scoring period" (`core/sim/engine.py`), and spec 007 calls *s_c* the
  "week-to-week" noise. Keys and spread are therefore both weekly, which is what makes W(t)/153
  comparable with weekly CAW. (Team gaps scale with games and the spread with roughly √games, so
  a per-game or per-day period would not line up.)

xlift's Monte Carlo stays as a tool-level simulation (tactical mode, what-if moves) inside
`ffcore[fit]`. Its strategic expected record is no longer called "team strength"; the conformance
test asserts it agrees with the closed form within simulation error.

**Rationale.** The closed form is deterministic, needs no random numbers at run time (R2), and is
exactly what xLift is already backtested on. Dividing by 153 puts the prior on the same scale as
category all-play (R6), so the FR-010 blend combines like units.

---

## R6. The v2 ranking formula

**Decision.**

```
Performance(t) = recency-weighted mean over played weeks of CAW_week(t)
CAW_week(t)    = (category comparisons t wins against the other 17 teams, ties ½) / 153
RosterPrior(t) = W(t) / 153                                   (R5)
PowerScore(t)  = w · Performance(t) + (1 − w) · RosterPrior(t),  w = n / (n + SHRINKAGE_K)
```

`SHRINKAGE_K` (3) and `RECENCY_HALF_LIFE_WEEKS` (4) are unchanged. `EMW_WEIGHT` and `CAW_WEIGHT` are
removed: expected matchup wins are not an input under H2H Each Category (FR-008). The ranking
version becomes **v2**; the scoring format is recorded with it, so a Most Categories league keeps v1
semantics by declaring that format.

Week 0 ranks on `RosterPrior` alone, so the separate draft scorer (`rank/draft_score.py`,
`DRAFT_ALGORITHM_VERSION`) is replaced by the same strength model with `w = 0`. The 2026-27 week 0
page stays as published (R1).

---

## R7. Luck band recalibration

**Finding.** v1 luck is actual matchup win % − EMW, with thresholds ±0.08 / ±0.20. v2 luck is the
actual category win rate against real opponents − CAW over the same weeks (FR-008a). Category-level
gaps are much smaller: an opponent's schedule moves 9 coin flips a week, not one, so the gap's
spread shrinks roughly by √9. Unchanged thresholds would put almost every team in NEUTRAL.

**Decision.** Re-derive the thresholds for v2 by simulation rather than guessing them: replay a
full season of each-category matchups from xlift's backtest season, with schedules shuffled, and set
the four cut points at the same quantiles of the luck distribution that v1's thresholds occupy in
the matchup version. Record the method, seed and resulting values in `config.py` next to the
constants, and include the band assignment in the before/after comparison (R9).

**Rationale.** The band is published, so its meaning ("lucky" means about as unusual as before)
should survive the change of units.

---

## R8. Projection set: what replaces the ESPN file

**Finding.** Retiring `data/projections.csv` (assembled by `tools/merge_projections.py` from ESPN
plus `data/games.json`) removes two inputs, not one: per-player projections **and** per-player
expected games for the week. It also changes the player key: the ranking keys on Yahoo ids
(`nba.p.5473`); xlift's model keys on NBA ids, mapped through its git-ignored SQLite database by the
roster resolver (`ffm roster resolve`).

**Decision.**

- **Produced by** `ffcore fit` during the attended capture, run from xlift (which holds the NBA game
  logs and the Yahoo→NBA mapping), writing `data/projection-set.json` into this repo's `data/`
  (FR-018b).
- **Keyed by Yahoo player id.** The export resolves ids through xlift's mapping. A rostered player
  with no mapping or no fit is omitted, and becomes part of the existing unprojected count (FR-025)
  rather than a silent zero.
- **Expected games** come from the strategic model, as xLift uses them: games per period ×
  availability (the default fragility penalty, dAB × tag). The schedule-specific games from
  `games.json` are retired with the ESPN file. The roster prior measures roster strength for a
  typical week, which is what the ranking calls forward-looking; the one-week schedule quirk was
  never part of the ranking's stated definition.
- **Contents**: per player, per-game means and the per-game covariance factor for each base stat,
  availability and expected games; league-level weekly spreads *s_c*; fit parameters, seed and
  iterations; `produced_at`, `source`, and the `ffcore` version. Schema in
  [contracts/projection-set.md](contracts/projection-set.md).
- **Archived** verbatim into each week's entry as `raw-projection-set.json`, and parsed into the
  entry's `projections.json` as today (Principle III, FR-016).
- **Staleness** (FR-016a): `captured_at − projection_set.produced_at > 7 days`. `captured_at` is the
  week's matchup capture time (archived in `raw-matchups.csv`); week 0 has no matchup rows, so it
  uses the run's archived `acquired_at` (roster files carry no capture time). Capture time is the
  right anchor in season because capture and fit happen in the same attended session; a scheduled
  run that fires late must not turn a fresh set stale. Every value is archived, so replay reaches
  the same verdict.

**Alternatives rejected.** Fitting in the scheduled run (needs stats.nba.com, which blocks
data-center IPs, and the git-ignored database); keying by NBA id (pushes an id mapping into this
repo).

---

## R9. Before/after comparison

**Finding.** The archived weeks hold ESPN point projections (`projections.json`), with no
covariance or spread, so v2's roster prior cannot be computed from them; and at week 1 the prior
is 75% of the score. Using today's projection set instead would leak later games into earlier weeks.

**Decision.** Fit **as of each archived week's capture date**. xlift's projection builder already
takes `as_of` and cuts game logs and the prior pool at that date (`core/model/projection.py`,
`PRIOR_LOOKBACK`), so `ffcore fit` exposes it (`--as-of`, [contracts/ffcore-api.md](contracts/ffcore-api.md)).
Each as-of set is written beside the comparison, not into the archive, which stays append-only and
untouched.

A one-off script under `specs/006-shared-rankings-core/` ranks every archived 2026-27 week under v1
(archived ESPN projections) and v2 (the as-of set), and writes a table per week: team, v1 rank,
v2 rank, v1 luck band, v2 luck band, category record.

**Fallback**, if an as-of fit is impossible for some week (missing game logs before that date): rank
that week under v2 with no prior, label the row "v2 without prior", and say so in the PR. Its output goes in the switching PR's
description (Principle I, FR-011). Because v1 is removed in the same PR, the script is run before
the removal commit, and its output is committed beside it.

---

## R10. Capture tools and parsers

**Decision.**

- **Parsers and validation** move to `ffcore.contract`: rosters, matchups (with spec 005's
  checks: coverage, pairing, integer totals, category-win checksum against displayed percentages,
  capture timing, calendar agreement), draft results, projection set. They take text and return
  in-memory shapes (FR-004a); each project's adapter reads the file.
- **Capture tools** move to `ffcore[capture]`: `chrome_capture.py` and the `yahoo_*_capture.js`
  scrapers, and xlift's `scripts/daily_update.sh` becomes `ffcore capture daily`, which also runs
  `ffcore fit`. The Safari extension moves with them. `tools/espn_projections.js` and
  `tools/merge_projections.py` are deleted.
- **Format version**: each capture CSV gets a format version in the shared contract; existing files
  without one are read as version 1 (FR-020), so no capture or archive is rewritten.

---

## R11. Purity enforcement across the package boundary

**Finding.** `tests/unit/test_architecture.py` scans source files under `src/ccsv_rumble` for
forbidden imports. Once `rank/` delegates to `ffcore`, the code doing the work is outside that scan.

**Decision.** Purity is enforced on both sides:

- `ffcore` ships its own architecture test: the pure core imports nothing in this repo's
  `IMPURE_MODULES` list, nothing from `ffcore.fit` or `ffcore.capture`, and no third-party package.
- This repo's architecture test adds `ffcore`'s pure modules, located with
  `importlib.util.find_spec`, to the files it scans, so the guarantee is checked here, against the
  pinned version, and not only upstream.
- xlift's import-linter contracts gain: `ffcore` must not import `ffmodel`; `ffcore` (pure) must not
  import `sqlalchemy`, `nba_api` or `numpy`.

---

## R12. xlift's constitution and data layer

**Decision.** xlift's Principle VI is amended (FR-004b) to read, in substance: *the engine and tools
read league data only through the SQL schema, via the data layer, which passes it to the shared core
as in-memory values; the shared core itself reads no database.* `ffmodel.core.data` stays as that
data layer. `ffmodel.core.scoring`, `core.model`, `core.sim` and `core.value` are replaced by imports
from `ffcore`; xlift's matchup and roster CSV adapters keep only their database writes and call
`ffcore.contract` to parse.

**Prerequisite.** xlift's uncommitted spec-010 work (each-category standings, `ScoringFormat.standings`)
must be committed and merged first: `ffcore.scoring` starts from that version of the format.
