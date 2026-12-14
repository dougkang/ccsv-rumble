# Contract: Events handed to the column

Shape is unchanged (`article/prompt.py` EVENTS list): `event_id`, `type`, `teams`, `player`,
`what_happened`. New `type` values and their `what_happened` text, built only from file facts
(FR-015):

| type | what_happened |
|---|---|
| `add` | `{player} added by {team} between {from_day} and {to_day}` |
| `drop` | `{player} dropped by {team} between {from_day} and {to_day}` |
| `move` | `{player} moved from {team A} to {team B} between {from_day} and {to_day}` |
| `trade` | `{player} traded from {team A} to {team B} between {from_day} and {to_day}` |
| `il` | `{player} ({team}) moved to IL` / `came off IL` / `IL → {new}` between … |
| `out` | `{player} ({team}) listed out` / `no longer listed out` between … |

- Dates are written as `Nov 8`, never as numbers the validator would reject; the date tokens are
  added to the report's permitted numbers if needed.
- `injury_status` events are no longer produced.
- Ordering: `(type, event_id)`, as today.
- Ids: `make_event_id(week, type, transaction_id)` — stable across reruns (FR-013, SC-005).
