# Implementation Plan: Roster Transaction Events

**Branch**: `006-shared-rankings-core` (no 007 branch; see spec header) | **Date**: 2026-11-22 | **Spec**: [spec.md](spec.md)
**Input**: Feature specification from `specs/007-roster-transaction-events/spec.md`

## Summary

Diff consecutive daily roster files (`data/rosters/<date>.csv`) to detect additions, drops, team
changes, trades, IL moves, and out designations; keep the ones involving a team's top 8 projected
players (plus every trade); and hand them to the weekly column as events, replacing today's
"every injured player" list. Detection happens at acquisition and is archived with the week's
snapshot, together with the raw daily files, so replay never reads `data/rosters/`. Significance is
decided in `rank/` from the archived projection set with the existing `player_values` scalar. The
ranking itself is untouched.

## Technical Context

**Language/Version**: Python 3.14 (`.python-version`), `uv`
**Primary Dependencies**: none new (stdlib `csv`, `datetime`); existing `httpx`, `anthropic`, `jinja2` untouched
**Storage**: files — `data/rosters/<date>.csv` in, archive entry `raw-rosters/<date>.csv` + `snapshot.json` out
**Testing**: pytest, offline; fixtures of small daily roster files
**Target Platform**: local CLI run (the scheduled workflow was removed on 2026-11-01)
**Project Type**: CLI + static-site generator
**Performance Goals**: n/a — at most ~8 files × ~200 rows per week
**Constraints**: deterministic (Principle I); replay from archive only (Principle III); a defective file fails the run (Principle II)
**Scale/Scope**: 18 teams, ~200 rostered players, 7 daily files so far this season

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design.*

| Principle / rule | How this plan complies | Status |
|---|---|---|
| I. Deterministic, reproducible | Detection is a pure function of the archived daily files; significance a pure function of archived projections; threshold is a declared config value; event ids derive from (week, type, player, bracket dates). Ranking unchanged, so no algorithm-version bump and no before/after comparison owed. | Pass |
| II. Never publish a broken page | A malformed daily file, duplicated player, or missing team raises `RosterError` → existing exit-1 path. A missing *day* is not a defect. No projections → trades only, logged (FR-008a). | Pass |
| III. Raw data archived, immutable | Each daily file used is copied verbatim into the entry (`raw-rosters/`). A re-capture that changes detected transactions is archived as a correction, never an overwrite (existing `archive/diff` already compares `transactions`). | Pass |
| IV. Static, accessible output | Events are not rendered on the page; only the column text changes. No markup change. | Pass |
| V. Member data minimal | Uses team names, player names, statuses already on the page. Manager names in the files are not copied into events. | Pass |
| Separation of concerns | File reading in `fetch/`, diffing pure in `rank/transactions.py`, significance in `rank/events.py`; `rank/` reads no files (architecture test). | Pass |
| Dependency restraint | No new runtime dependency. | Pass |
| Scheduling (must be automated) | Pre-existing conflict: the workflow was deleted 2026-11-01 and the constitution not amended. Not introduced by this feature; flagged, not resolved here. | Noted |

Post-design re-check: no change — the design in `data-model.md` and `contracts/` keeps every
filesystem read in `fetch/` and every decision in `rank/`.

## Project Structure

### Documentation (this feature)

```text
specs/007-roster-transaction-events/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── cli.md
│   ├── archive.md
│   └── events.md
└── tasks.md             # /speckit-tasks, not created here
```

### Source Code (repository root)

```text
src/ccsv_rumble/
├── config.py                    # + SIGNIFICANT_TEAM_RANK = 8
├── models.py                    # Transaction gains fields; EventType + MOVE, IL, OUT
├── fetch/
│   ├── rosters.py               # reuse parse_rows; + 18-team check for daily files
│   ├── roster_days.py           # NEW: select + load the daily files bracketing a week
│   └── captured.py              # attach detected transactions + raw files to the week
├── rank/
│   ├── transactions.py          # NEW, PURE: diff two day rosters -> RosterChange list
│   └── events.py                # transaction_events filters by significance; injury_events removed
├── archive/store.py, serde.py   # raw-rosters/ paths; Transaction round-trip
├── pipeline.py, cli.py          # pass projections to derive_events (run + replay); --rosters-dir
└── article/prompt.py            # describe the new event kinds to the model
tests/
├── unit/test_roster_transactions.py     # NEW: diff rules, FR-002..FR-007
├── unit/test_transaction_significance.py# NEW: FR-008..FR-009, FR-008a
└── integration/test_transaction_events.py # NEW: week end-to-end, replay with data/rosters removed
```

**Structure Decision**: single project, existing layout. One new fetch module and one new pure rank
module; everything else is an extension of existing modules.

## Complexity Tracking

None — no constitution violation introduced.
