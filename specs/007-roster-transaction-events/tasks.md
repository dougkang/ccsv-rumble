# Tasks: Roster Transaction Events

**Input**: Design documents from `specs/007-roster-transaction-events/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: included. The constitution (Development Workflow → Testing) requires unit tests for
ranking-adjacent logic, a tested failure path, and a tested replay, and the plan names the test files.

**Organization**: by user story. US1 (detection → column) and US2 (significance) are both P1; US2
builds on US1's events. US3 (replay) is P2.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: different files, no dependency on an incomplete task
- Paths are repo-relative; source under `src/ccsv_rumble/`, tests under `tests/`

---

## Phase 1: Setup

- [X] T001 Add `SIGNIFICANT_TEAM_RANK: Final[int] = 8` to `src/ccsv_rumble/config.py`, with a comment citing spec FR-008 ("the top 8 projected players on the team concerned") and stating it is a declared value under Principle I
- [X] T002 [P] Add fixture helper `write_day_rosters(dir, day, rows)` to `tests/conftest.py`, writing `<dir>/<YYYY-MM-DD>.csv` with the columns `team_id,player_id,name,positions,nba_team,status,team_name,manager` and reusing the row builder behind the existing `write_rosters_csv`, so every team `t.01`..`t.18` is present by default

---

## Phase 2: Foundational (blocks all stories)

- [X] T003 Extend `EventType` in `src/ccsv_rumble/models.py` with `MOVE = "move"`, `IL = "il"`, `OUT = "out"`; keep `INJURY_STATUS` so archived weeks still deserialize (data-model.md: "`INJURY_STATUS` stays for deserializing archived weeks but is no longer produced")
- [X] T004 Extend `Transaction` in `src/ccsv_rumble/models.py` with `player_id: str = ""`, `from_day: date | None = None`, `to_day: date | None = None`, `from_team: TeamId | None = None`, `to_team: TeamId | None = None`, `old_status: str = ""`, `new_status: str = ""`, `team_context: dict[TeamId, tuple[str, ...]] = field(default_factory=dict)`; "All new fields default empty so archived snapshots (`transactions: []`) still load" (data-model.md)
- [X] T005 Update `Transaction` (de)serialization in `src/ccsv_rumble/archive/serde.py` (`snapshot_from_dict`, around line 106) to read the new fields with defaults when absent, parse `from_day`/`to_day` as ISO dates, and `team_context` values as tuples
- [X] T006 [P] Add a serde round-trip test in `tests/unit/test_serde_transactions.py`: a snapshot with one fully populated `Transaction` round-trips equal, and an archived snapshot dict with `transactions: []` and no new fields still loads

**Checkpoint**: models and archive format ready.

---

## Phase 3: User Story 1 — The column can explain a mover with a real roster move (P1) 🎯 MVP

**Goal**: detect additions, drops, team changes, trades, IL moves and out designations between daily
files, archive them with the week, and hand them to the column as events.

**Independent test**: for one week of daily files, every detected change appears once in the events
given to the article prompt, with team, player and bracketing dates, traceable to two named files.

### Tests for User Story 1

- [X] T007 [P] [US1] Unit tests for the pure diff in `tests/unit/test_roster_transactions.py`, one per rule: addition (FR-002), drop (FR-003), team change recorded once and not as drop+add (FR-004), `TRADE` only when players moved both A→B and B→A in the same pair, otherwise `MOVE` (FR-006, research R4), IL into/out of `IL` (FR-005), out into/out of `O` (FR-005a), `O → IL` is one `IL` event, `Q`/`NA`/blank-only changes produce nothing, a player IL in both files produces nothing (acceptance 1.5), a team rename produces nothing, every change carries `from_day`/`to_day` (FR-007), and `transaction_id == f"{type}:{player_id}:{from_day}:{to_day}"`
- [X] T008 [P] [US1] Unit tests for file selection in `tests/unit/test_roster_days.py`: for week range [start, end] the pairs are every consecutive (a, b) with `start <= b <= end`, the first bridging from the last file before `start` (research R3); a gap (Nov 3 → Nov 8) yields one pair; no file in range → no pairs (FR-012); missing directory → no pairs
- [X] T009 [P] [US1] Failure-path test in `tests/integration/test_transaction_events.py`: a daily file in the week's range with one team's rows removed, or a duplicated player, makes `dry-run` exit `cli.EXIT_ACQUIRE` and the log names the file (FR-010, contracts/cli.md)

### Implementation for User Story 1

- [X] T010 [US1] Create `src/ccsv_rumble/rank/transactions.py` (PURE, no file access): `diff(before: RosterCapture, after: RosterCapture, from_day: date, to_day: date) -> tuple[Transaction, ...]` implementing FR-002–FR-007 and research R4/R5; set `team_context` to the player ids on each team concerned "in the roster file where the player is on that team: the later file for an addition, the earlier file for a drop, and the earlier file for a status change" (FR-008), both teams for MOVE/TRADE; return in a deterministic order sorted by `(type, player_id)`
- [X] T011 [US1] Create `src/ccsv_rumble/fetch/roster_days.py`: `load_week(directory: Path, week_start: date, week_end: date, tz: str) -> list[DayRoster]` returning the files needed for the week's pairs (research R3), each with `day`, parsed `capture` via `fetch.rosters.parse_rows`, and verbatim `raw_text`; file name must match `YYYY-MM-DD.csv`, others ignored
- [X] T012 [US1] Add the 18-team check for daily files in `src/ccsv_rumble/fetch/roster_days.py` (not in `rosters.load`, which must still accept short pre-draft rosters): a file with fewer or more than `config.TEAM_COUNT` teams raises `RosterError` naming the file (research R7)
- [X] T013 [US1] Wire into the capture provider in `src/ccsv_rumble/fetch/captured.py`: `CapturedProvider` takes `rosters_dir: Path | None`; `fetch_week` loads the week's day files (T011), diffs each pair (T010), and returns them as `raw["transactions"]` and `raw["roster_days"]` (name → text)
- [X] T014 [US1] In `build_capture_snapshot` (`src/ccsv_rumble/fetch/captured.py:327`) and `_capture_build` (`src/ccsv_rumble/pipeline.py:177`), set `Snapshot.transactions` from `raw["transactions"]`
- [X] T015 [US1] Archive the raw day files: add `EntryPaths.raw_rosters_dir` (`raw-rosters/`) in `src/ccsv_rumble/archive/store.py`, and have the capture source's `archive_raw` in `src/ccsv_rumble/pipeline.py` write each `raw["roster_days"]` text byte-for-byte to `raw-rosters/<YYYY-MM-DD>.csv` (contracts/archive.md)
- [X] T016 [US1] Add `--rosters-dir` (default `data/rosters`) to the `league_source` argument group in `src/ccsv_rumble/cli.py` and pass it to `CapturedProvider` in `_league_source` (contracts/cli.md)
- [X] T017 [US1] Rewrite `transaction_events` in `src/ccsv_rumble/rank/events.py` to build `what_happened` summaries exactly as in contracts/events.md (dates written as `Nov 8`), `detail` carrying `from_day`, `to_day`, and for IL/OUT `old_status`/`new_status`; use the snapshot's team names; no reason for a move (FR-015)
- [X] T018 [US1] Remove `injury_events` from `derive_events` in `src/ccsv_rumble/rank/events.py` (FR-014, research R6) and update or delete tests that asserted every injured player is an event (search `tests/` for `injury_status`)
- [X] T019 [US1] Log per week in `src/ccsv_rumble/fetch/captured.py`: `week N transactions: pairs [d1->d2, ...], detected X (add a, drop b, move c, trade d, il e, out f)` (FR-016; the `significant Y` part is added in T024)
- [X] T020 [US1] Integration test in `tests/integration/test_transaction_events.py`: two day files bracketing week 1 with one add, one drop, one reciprocal trade and one IL move; `dry-run --week 1 --no-article` archives `raw-rosters/` copies identical to the inputs and a snapshot whose `transactions` match; with all players significant (T022 not yet applied, or a fixture projection set ranking them top 8) the events reaching `article.prompt.build_user_message` contain each change once

**Checkpoint**: US1 works end to end; every detected change reaches the column.

---

## Phase 4: User Story 2 — Only significant moves reach the column (P1)

**Goal**: filter US1's events to the team's top 8 projected players, plus every trade.

**Independent test**: with fixed day files and projections, the significant set is identical across
runs and reproducible from the rule alone.

### Tests for User Story 2

- [X] T021 [P] [US2] Unit tests in `tests/unit/test_transaction_significance.py`: `TRADE` always significant (FR-009); a player ranked 8th on the team concerned is significant and 9th is not; ranking uses `rank.projected.player_values` over the given projection set, "ties broken by `player_id`; unprojected players rank last" (data-model.md); for a `MOVE` either team qualifies; no projection set → only trades (FR-008a)

### Implementation for User Story 2

- [X] T022 [US2] Add `significant(txn, values, top=config.SIGNIFICANT_TEAM_RANK) -> bool` to `src/ccsv_rumble/rank/events.py` per data-model.md, and filter `transaction_events` with it
- [X] T023 [US2] Change `derive_events(current, prior_weeks=(), projections=None)` in `src/ccsv_rumble/rank/events.py` to compute `player_values(projections)` once; update its callers in `src/ccsv_rumble/pipeline.py:416` (pass the run's `projections`) and `src/ccsv_rumble/cli.py:427` (pass `archived_projections`, so replay uses the archived set)
- [X] T024 [US2] Extend the T019 log line with `significant Y`, and log once `week N: no projections; only trades judged significant` when values are empty (contracts/cli.md), in `src/ccsv_rumble/pipeline.py` where `derive_events` is called
- [X] T025 [US2] Update the EVENTS guidance in `src/ccsv_rumble/article/prompt.py` (research R8): name the kinds (`add`, `drop`, `move`, `trade`, `il`, `out`), say a `move` is not necessarily a trade, keep "do not invent a reason", and remove the 8e95e12 "Don't rely too much on IL moves" sentence
- [X] T026 [US2] Integration test in `tests/integration/test_transaction_events.py`: same week twice gives identical event ids (SC-005); an add and a drop of players ranked below 8th on their teams produce no events; a trade of two low-ranked players still does

**Checkpoint**: the column receives only significant moves.

---

## Phase 5: User Story 3 — A past week replays with the same events (P2)

**Goal**: replay reads the archive only.

**Independent test**: run a week, delete the day files, replay — identical events and page.

- [X] T027 [US3] Replay test in `tests/integration/test_transaction_events.py`: run `dry-run --week 1`, delete the day-file directory, `replay --week 1`; the page is byte-identical and the replayed events equal the original (SC-004, contracts/archive.md: "Replay MUST NOT read `data/rosters/`")
- [X] T028 [US3] Correction test in `tests/integration/test_transaction_events.py`: re-acquiring an archived week after editing one day file archives a new entry and records a `transactions changed` correction (existing `archive/diff.compare`), and leaves the first entry untouched (Principle III)
- [X] T029 [US3] Back-compat test in `tests/integration/test_transaction_events.py`: replaying an existing archived week with no `raw-rosters/` and `transactions: []` succeeds with no transaction events and `verify` against its published page still passes (research R6)

**Checkpoint**: all three stories independently verified.

---

## Phase 6: Polish

- [X] T030 [P] Document the daily files' new role and `--rosters-dir` in `README.md` (weekly chore section), and that `data/rosters/` must be committed for a run on another machine
- [X] T031 [P] Update `tests/unit/test_architecture.py` if needed so `rank/transactions.py` is covered by the "rank/ reads no files" rule
- [X] T032 Run quickstart.md steps 1–6 against real data; for step 2 record the hand-diff counts for 2026-11-08 → 2026-11-15 (22 additions, 13 drops, 3 team changes, plus IL/O changes) and confirm detection matches (SC-001); confirm week 4's event count is below 42 (SC-003)
- [X] T033 `uv run pytest` and `uv run ruff check src tests` clean

---

## Dependencies & Execution Order

- **Setup (T001–T002)** → **Foundational (T003–T006)** → **US1 (T007–T020)** → **US2 (T021–T026)** → **US3 (T027–T029)** → **Polish (T030–T033)**
- US2 depends on US1 (it filters US1's events). US3 depends on US1's archiving (T015) and US2's `derive_events` signature (T023).
- Within US1: T010 and T011 are independent; T012 after T011; T013 after T010–T012; T014–T016 after T013; T017–T018 independent of fetch work; T019–T020 last.

## Parallel Opportunities

- T002 with T001.
- T006 with T005 once T004 is done.
- US1 tests T007, T008, T009 together; then T010 ∥ T011 ∥ T017.
- T021 while T022 is being written.
- T030 ∥ T031.

## Parallel Example: User Story 1

```text
Task: "Unit tests for the pure diff in tests/unit/test_roster_transactions.py" (T007)
Task: "Unit tests for file selection in tests/unit/test_roster_days.py" (T008)
Task: "Failure-path test in tests/integration/test_transaction_events.py" (T009)
then
Task: "Create src/ccsv_rumble/rank/transactions.py" (T010)
Task: "Create src/ccsv_rumble/fetch/roster_days.py" (T011)
Task: "Rewrite transaction_events summaries in src/ccsv_rumble/rank/events.py" (T017)
```

## Implementation Strategy

1. **MVP = Setup + Foundational + US1.** Every detected move reaches the column. Useful alone, but
   noisy — do not publish with it before US2 unless you accept up to ~60 events a week.
2. **Add US2** before the next published week: this is what makes the events usable.
3. **Add US3** tests before merging; they guard Principles I and III and cost little.
4. Polish, then merge.
