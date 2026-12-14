# Data Model: Roster Transaction Events

## DayRoster (fetch-side, not archived as an object)

| Field | Type | Notes |
|---|---|---|
| `day` | `date` | from the file name `YYYY-MM-DD.csv` |
| `capture` | `RosterCapture` | existing type: rosters by team, team names |
| `raw_text` | `str` | verbatim file contents, archived under `raw-rosters/` |

Validation: `parse_rows` rules plus exactly `TEAM_COUNT` teams (R7).

## Transaction (extends existing `models.Transaction`)

| Field | Type | Notes |
|---|---|---|
| `transaction_id` | `str` | `{type}:{player_id}:{from_day}:{to_day}` — deterministic |
| `type` | `EventType` | `ADD`, `DROP`, `MOVE`, `TRADE`, `IL`, `OUT` |
| `occurred_on` | `date` | `to_day` (kept for existing ordering) |
| `team_ids` | `tuple[TeamId, ...]` | one team, or (from, to) for MOVE/TRADE |
| `player_name` | `str \| None` | existing |
| `player_id` | `str` | NEW |
| `from_day`, `to_day` | `date` | NEW: the bracketing files (FR-007) |
| `from_team`, `to_team` | `TeamId \| None` | NEW: MOVE/TRADE; ADD has only `to_team`, DROP only `from_team` |
| `old_status`, `new_status` | `str` | NEW: IL/OUT only |
| `team_context` | `dict[TeamId, tuple[str, ...]]` | NEW: player ids on each team concerned in the file FR-008 names |

All new fields default empty so archived snapshots (`transactions: []`) still load.

## EventType (extends existing enum)

Existing: `INJURY_STATUS`, `TRADE`, `ADD`, `DROP`, `STANDOUT_PERFORMANCE`.
New: `MOVE`, `IL`, `OUT`. `INJURY_STATUS` stays for deserializing archived weeks but is no longer
produced.

## NotableEvent (existing, unchanged shape)

Built from a significant `Transaction`. `event_id = make_event_id(week, type, transaction_id)`.
`detail` carries `from_day`, `to_day`, and for IL/OUT `old_status`/`new_status`.

## Significance (pure function, `rank/events.py`)

`significant(txn, values: dict[player_id, float], top=config.SIGNIFICANT_TEAM_RANK) -> bool`

- `TRADE` → always true (FR-009).
- no values (no projection set) → false; caller logs once (FR-008a).
- otherwise true if, for any team in `team_context`, the player's rank by `values` among that team's
  ids is ≤ `top`; ties broken by `player_id`; unprojected players rank last.

## State

None. Each week's transactions are recomputed at acquisition from its file pairs and archived;
a different result on re-acquisition is a correction (existing behavior).
