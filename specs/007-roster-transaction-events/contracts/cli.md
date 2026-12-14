# Contract: CLI

Added to `run` and `dry-run` (with `--source capture`). `replay` and `verify` are unaffected: they
read the archive only.

| Option | Default | Meaning |
|---|---|---|
| `--rosters-dir PATH` | `rosters/` beside `--rosters` (so `data/rosters`) | directory of daily roster files `YYYY-MM-DD.csv` |

## Behaviour

- Absent directory, or no file dated inside the week → no transaction events, run continues (FR-012).
- A defective file in the week's range → `EXIT_ACQUIRE` (1), failure notification, nothing published
  (FR-010). The message names the file.
- Log, per week (FR-016):
  `week N transactions: pairs [d1->d2, d2->d3], detected X (add a, drop b, move c, trade d, il e, out f), significant Y`
- No projection set → log `week N: no projections; only trades judged significant` (FR-008a).

## Exit codes

Unchanged.
