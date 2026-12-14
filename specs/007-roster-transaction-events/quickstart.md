# Quickstart: validating roster transaction events

Prerequisites: `uv sync`; daily files in `data/rosters/`; projections in `data/projections.csv`.

## 1. Tests

```sh
uv run pytest tests/unit/test_roster_transactions.py tests/unit/test_transaction_significance.py \
  tests/integration/test_transaction_events.py
uv run pytest            # full suite, offline
```

## 2. Detection against real data (SC-001)

Preview week 4 (Nov 9–15). Its only file is 2026-11-15, so its one pair bridges from 2026-11-08
(the last file of week 3):

```sh
uv run ccsv-rumble dry-run --week 4 --no-article --out preview/
```

Expect the log line from [contracts/cli.md](contracts/cli.md) with `pairs [2026-11-08->2026-11-15]`.
Compare the detected counts with a hand diff of the two files: 22 additions, 13 drops, 3 team
changes (all `move`, none reciprocal), plus IL/O changes. Every one detected, nothing extra.

## 3. Significance (SC-003)

In the same entry's `internal.json`, every event is either a `trade` or names a player in that
team's top 8 by projected value. Event count is below week 4's current 42.

## 4. Replay without daily files (SC-004)

```sh
mv data/rosters /tmp/rosters-hold
uv run ccsv-rumble replay --week 4 --out replay/ --generated-at <published date>
diff preview/week-04.html replay/week-04.html   # no differences
mv /tmp/rosters-hold data/rosters
```

## 5. Stable ids (SC-005)

Run step 2 twice; the `event_id` lists in both `internal.json` files are identical.

## 6. Defective file (FR-010)

Copy a daily file, delete one team's rows, and point `--rosters-dir` at the copy: the run exits 1 and
names the file.
