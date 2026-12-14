# Implementation Plan: Shared Rankings Core for ccsv-rumble and xlift

**Branch**: `006-shared-rankings-core` | **Date**: 2026-10-29 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/006-shared-rankings-core/spec.md`

## Summary

Create `ffcore`, a Python package in the xlift repository (`core/`), that owns the category rules,
the league capture contract (parsers, validation and capture tools), the projection model, and team
strength. Move both projects onto it, and switch this repo's power ranking to **v2**: category
all-play for realized performance, and a closed-form expected category record for the roster prior,
under H2H Each Category.

Three design choices carry most of the weight (rationale in [research.md](research.md)):

1. **The scheduled run stays stdlib-only and deterministic** (R2, R5). `ffcore`'s pure core needs
   no numpy. Everything random (the weekly spread simulation) runs at fit time, during the attended
   capture, and is archived in the projection set.
2. **Replay dispatches on the archived algorithm version** (R1). v2 weeks are recomputed; v1 weeks
   render from their archived reports. That keeps every published page reproducible without leaving
   a copy of v1 in this repo. It has to land before, or with, open PR #30.
3. **The projection set replaces the ESPN file** (R8). It is produced by `ffcore fit` from xlift,
   keyed by Yahoo id, and written to this repo's `data/projection-set.json`.

## Technical Context

**Language/Version**: Python. This repo pins 3.14 (`.python-version`); xlift's backend requires
≥ 3.12. `ffcore` declares `requires-python >= 3.12` and is tested on 3.14.

**Primary Dependencies**: `ffcore` pure core: standard library only. `ffcore[fit]`: numpy.
`ffcore[capture]`: standard library plus the browser scripts it ships. This repo adds one runtime
dependency, `ffcore` (no extras), pinned by git tag (R3). xlift adds `ffcore[fit,capture]` as a uv
workspace member.

**Storage**: Files. This repo: `data/` captures and `data/projection-set.json`; the append-only
`archive/`. xlift: unchanged SQLite database, behind its data layer.

**Testing**: pytest in all three projects. `ffcore.conformance` runs in each consumer's suite.
This repo keeps its golden-file, failure-path and replay tests; xlift keeps `lint-imports`.

**Target Platform**: The scheduled run (GitHub Actions or equivalent, no stats.nba.com access) and
the maintainer's machine for capture and fit.

**Project Type**: Shared library plus two consumers (a static-site batch generator here; a web app in
xlift).

**Performance Goals**: Not a constraint. Team strength is 2,754 normal-CDF evaluations per run; the
spread simulation runs once per fit.

**Constraints**: Pure, deterministic ranking (this repo, Principle I); no network to player-stat
sources in the scheduled run (SC-007); byte-identical replay of published pages (FR-012, SC-005);
data-source orthogonality in xlift (Principle VI, amended per FR-004b).

**Scale/Scope**: One league, 18 teams, 9 categories, about 20 weeks a season; roughly 2,000 lines
moving from the two repos into `ffcore`.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design.*

### ccsv-rumble-page

| Principle / constraint | Status | How |
|---|---|---|
| I. Deterministic rankings, pure ranking module | **Pass** | Ranking calls `ffcore` pure core: stdlib, no I/O, no randomness (R2). Purity is checked here against the pinned package (R11). |
| I. Algorithm change bumps version + before/after | **Pass** | `ALGORITHM_VERSION` → `v2`; `compare_v1_v2.py` output in the PR (R9, FR-011). |
| I. Byte-identical rendering and replay | **Pass, with design change** | Replay dispatch (R1). Verified today: week 0 replays exactly on `main`. |
| II. Never publish a broken page | **Pass** | Invalid, missing or stale projection set: week 0 publishes nothing; in season, the prior is dropped and the run notifies (FR-016a). Capture defects stay Principle II failures. |
| III. Raw data archived and immutable | **Pass** | `raw-projection-set.json` archived verbatim per entry; no existing archive rewritten (FR-020). |
| IV. Static, accessible output | **Pass** | No template structure change. Ranks and luck bands change values only. |
| V. Secrets out | **Pass** | Public git dependency, no credential (R3). Projection set holds no personal data. |
| Separation of concerns | **Pass** | File reading stays in `fetch/`; parsing and ranking math in `ffcore`. |
| Dependency restraint | **Justified** | One new runtime dependency, `ffcore`, required by FR-001/FR-002; no transitive dependencies (see Complexity Tracking). |
| Scheduling: unattended run | **Pass** | Fitting moves to the attended capture, which already precedes the trigger. |
| Testing gates | **Pass** | Conformance suite; ranking unit tests incl. ties and incomplete data; golden files; failure path (stale set); replay of a v1 week. |

### xlift (ff-model)

| Principle | Status | How |
|---|---|---|
| I. Statistically faithful aggregation | **Pass** | Ratio keys from summed makes/attempts; direction declared per category; ties explicit. |
| II. Pluggable scoring formats | **Pass** | `ScoringFormat` moves to `ffcore` unchanged in shape; conformance suite per format. |
| III. Distribution-based, simulation-driven | **Watch** | Team strength is closed form over simulation-derived spreads, as xLift already is (xlift spec 007). Monte Carlo remains for tactical and what-if outcomes. No amendment needed unless a reviewer reads III as forbidding the closed form for "team outcomes". |
| VI. Data source orthogonality via SQL | **Amendment required** | FR-004b. Amendment PR in xlift precedes the switch (R12). |
| VII. Modular tools on a shared core | **Pass** | `ffcore` is the shared core; `ffmodel.core.data` remains the SQL data layer. |

**Gate result**: passes. The one amendment (xlift VI) is required by the spec and scheduled first in
the xlift work.

**Post-design re-check**: unchanged. The contracts keep the pure core free of numpy, database and
file access; the replay dispatch keeps SC-005 without a v1 copy.

## Project Structure

### Documentation (this feature)

```text
specs/006-shared-rankings-core/
├── spec.md
├── plan.md              # this file
├── research.md          # R1–R12
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── ffcore-api.md
│   ├── projection-set.md
│   └── capture-formats.md
├── compare_v1_v2.py     # before/after script (written in implementation, R9)
└── tasks.md             # /speckit-tasks
```

### Source code

**xlift repository** (`dougkang/xlift`):

```text
core/                                  # NEW: ffcore, its own pyproject, tagged ffcore-vX.Y.Z
├── pyproject.toml                     # extras: fit (numpy), capture
├── src/ffcore/
│   ├── scoring.py                     # from backend ffmodel/core/scoring + ccsv rank/allplay.py
│   ├── strength.py                    # closed form, from ffmodel/core/value/xlift.py (stdlib port)
│   ├── contract/                      # parsers + validation: ccsv fetch/captured.py, fetch/rosters.py,
│   │                                  #   fetch/draft.py; xlift adapters/*/parse.py
│   ├── conformance/                   # case table + runner
│   ├── fit/                           # [fit]: ffmodel/core/model, core/sim, value/scenario.weekly_spread
│   └── capture/                       # [capture]: ccsv tools/chrome_capture.py, yahoo_*_capture.js,
│                                      #   safari-extension; xlift scripts/daily_update.sh
└── tests/                             # incl. architecture test for the pure core
backend/                               # ffmodel: imports ffcore; keeps core/data (SQL), tools, api
.specify/memory/constitution.md        # Principle VI amendment (FR-004b)
```

**This repository**:

```text
src/ccsv_rumble/
├── rank/
│   ├── score.py         # v2 formula (R6); calls ffcore.scoring.all_play, ffcore.strength
│   ├── allplay.py       # DELETED (ffcore.scoring)
│   ├── projected.py     # DELETED (ffcore.strength.team_totals)
│   ├── draft_score.py   # DELETED (week 0 = strength with w = 0)
│   └── prior.py         # DELETED
├── fetch/
│   ├── captured.py      # keeps file reading; parsing/validation via ffcore.contract
│   ├── rosters.py       # same
│   ├── draft.py         # same
│   └── projections.py   # reads data/projection-set.json; parse + staleness via ffcore.contract
├── archive/store.py     # raw-projection-set.json
├── cli.py               # replay dispatch on archived algorithm_version (R1)
├── render/html.py       # algorithm version passed in, not read from config
└── config.py            # v2 constants; recalibrated LUCK_BAND_THRESHOLDS (R7)
tools/                   # chrome_capture.py, *_capture.js, safari-extension MOVED to ffcore[capture];
                         # espn_projections.js, merge_projections.py DELETED
tests/unit/test_architecture.py   # also scans ffcore's pure modules (R11)
tests/unit/test_ffcore_conformance.py
```

**Structure Decision**: a shared library in the xlift repository, consumed by path there and by
pinned tag here. Each project keeps its own I/O at its edges.

## Delivery order

Each step is a reviewable PR, and the published page never changes until step 6.

| Step | Repo | Delivers | Stories |
|---|---|---|---|
| 0a | xlift | Commit and merge spec 010 | prerequisite |
| 0b | ccsv | Merge PR #31 (week 1 archive); replay dispatch on archived algorithm version (R1); rebase PR #30 onto it | prerequisite |
| 1 | xlift | xlift Principle VI amendment; `core/` skeleton; `ffcore.scoring` + conformance; xlift backend imports it | US2 |
| 2 | xlift | `ffcore.contract` parsers/validation; `ffcore[capture]` tools; xlift adapters switched | US4 |
| 3 | xlift | `ffcore[fit]`: projections, simulation, spread, `ffcore fit` writing the projection set | US3 |
| 4 | xlift | `ffcore.strength`; xLift and Impact Analysis on it; tag `ffcore-v0.1.0` | US5 |
| 5 | ccsv | Pin `ffcore`; category rules, parsers and capture switched; conformance in suite; v1 still ranks, and the golden files show **no diff** (proof the port is faithful) | US2, US4 |
| 6 | ccsv | v2 ranking, projection-set input, recalibrated luck band, before/after table; ESPN path deleted | US1, US3, US5 |

## Complexity Tracking

| Exception | Why needed | Simpler alternative rejected because |
|---|---|---|
| New runtime dependency (`ffcore`) in this repo | FR-001/FR-002 require one shared implementation | Vendoring a copy would be the duplication the feature removes |
| Replay renders v1 weeks from archived reports instead of recomputing | FR-012/SC-005 without a v1 copy (FR-002) | A frozen v1 in this repo is a second implementation to maintain |
| xlift constitution amendment (Principle VI) | The shared core cannot read xlift's database and stay pure (FR-004a/b) | Loading this repo's snapshots into SQLite adds a database to an unattended run |

## Open items carried into tasks

- **R4 confirmation**: does Yahoo score a 0-attempt FT% as a loss or a tie? The plan uses loss
  (this repo's published behavior) until the maintainer confirms.
- **R7 calibration**: the v2 luck thresholds are derived during step 6 by the stated method;
  their values are not chosen in this plan.
- **First v2 week's movement** (needs a decision before tasks): that week's rank changes would be
  measured against the last v1 ranking, so method-driven jumps would be flagged as significant
  movers and the article would try to explain them. Options: (a) recompute the previous week under
  v2 and measure movement against that, (b) suppress movement for that one week, (c) keep the
  movement and add a one-time note that the method changed. Not covered by the spec.
- **As-of fits for the before/after** (research R9): planned with xlift's existing `as_of`; any week
  where an as-of fit is impossible falls back to "v2 without prior" and is called out in the PR.
