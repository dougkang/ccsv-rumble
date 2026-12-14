# Quickstart: validating the shared rankings core

Run-throughs that prove each user story end to end. Shapes and rules are in
[data-model.md](data-model.md) and [contracts/](contracts/); this guide only says what to run and
what to expect.

## Prerequisites

- xlift's spec 010 (each-category standings) is committed and merged in xlift (research R12).
- xlift checked out at `~/dev/ff-model` with `core/` (`ffcore`) present; this repo at
  `~/dev/ccsv-rumble-page`.
- This repo's `pyproject.toml` pins an `ffcore` tag; `uv sync` has resolved it into `uv.lock`.
- PR #31 (week 1 archive) is merged, so week 1 can be verified in step 0.

## 0. Replay still reproduces what is published (do this first, and last)

```bash
mkdir -p /tmp/pub && git show origin/pages:week-00.html > /tmp/pub/week-00.html
uv run ccsv-rumble verify --week 0 --against /tmp/pub --generated-at 2026-10-23
```

**Expect** `week 0 matches what is published`, before the change and after it (SC-005). Repeat for
week 1 with its published `generated-at`. After the switch, these weeks replay from their archived
reports (research R1); the log line says so.

## 1. One definition of how categories are won (US2)

```bash
cd ~/dev/ff-model/core && uv run pytest              # ffcore's own suite, incl. conformance
cd ~/dev/ccsv-rumble-page && uv run pytest -k conformance
cd ~/dev/ff-model/backend && uv run pytest -k conformance && uv run lint-imports
```

**Expect** every conformance case passing in all three, including zero-attempt FT% (R4) and
scalar-vs-vectorized agreement (R2). `lint-imports` passes with the new `ffcore` contracts (R11).

## 2. One way to capture and load league data (US4)

```bash
cd ~/dev/ff-model/core && uv run ffcore capture daily --out ~/dev/ccsv-rumble-page/data --dry-run
cd ~/dev/ccsv-rumble-page && uv run ccsv-rumble dry-run --no-article --out build
cd ~/dev/ff-model/backend && uv run ffm load matchups ~/dev/ccsv-rumble-page/data/matchups
```

**Expect** both projects to load the same teams, rosters and totals. Then feed both a defective
fixture (a team missing from a week) and **expect** both to refuse it with the same message, and the
rumble dry run to publish nothing (exit non-zero).

## 3. One projection source (US3)

```bash
cd ~/dev/ff-model/backend && uv run ffm load nba        # home network
cd ~/dev/ff-model/core && uv run ffcore fit --out ~/dev/ccsv-rumble-page/data/projection-set.json
cd ~/dev/ccsv-rumble-page && uv run ccsv-rumble dry-run --no-article --out build
```

**Expect**
- `data/projection-set.json` validates against [contracts/projection-set.md](contracts/projection-set.md).
- The dry run's entry contains `raw-projection-set.json`, byte-identical to the data file.
- With the network disabled, the dry run still succeeds (SC-007).
- **Staleness** (SC-006a): set `produced_at` 8 days before the capture's `captured_at` and rerun.
  In season, expect a page without a roster prior and a notification naming the age. With `--week 0`,
  expect nothing published and a non-zero exit.

## 4. One team-strength model (US5)

Compute strength for the same day's rosters and projection set in both projects (a test in each
repo, against the same fixture):

**Expect** `expected_wins` within 1e-9 for all 18 teams (SC-004), and the seeded Monte Carlo expected
record within tolerance of it.

## 5. The ranking measures each-category results (US1)

```bash
uv run python specs/006-shared-rankings-core/compare_v1_v2.py --season 2026-27
```

**Expect** a table per archived week: v1 rank, v2 rank, v1 and v2 luck bands, category record. Then
check:

- **SC-001**: for every team, the category results behind the luck band sum to the shown record and
  to the capture's `cat_wins`.
- **SC-001a**: the script's `--swap-opponents` check reports no rank changes.
- The v2 luck band uses the recalibrated thresholds (research R7), not all NEUTRAL.

Paste the table into the switching PR (FR-011).
