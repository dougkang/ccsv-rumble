# Contract: league capture formats

The capture files keep their current shapes and locations. What changes is ownership: they are
defined once in `ffcore.contract`, written by `ffcore[capture]`, and parsed by `ffcore.contract` in
both repositories (FR-018, FR-018a, FR-018b).

| File | Shape | Defined by |
|---|---|---|
| `data/rosters.csv`, `data/rosters/YYYY-MM-DD.csv` | unchanged | README "Rosters" (`fetch/rosters.py`) |
| `data/matchups/YYYY-MM-DD.csv` | unchanged | [spec 005 matchups contract](../../005-captured-league-provider/contracts/matchups-capture.md) |
| `data/draft-results.csv` | unchanged | [spec 002 draft-results contract](../../002-draft-ranking-week-0/contracts/draft-results.md) |
| `data/projection-set.json` | **new** | [projection-set.md](projection-set.md) |
| `data/projections.csv`, `data/espn-projections.csv`, `data/games.json` | **retired** | was [spec 002 projection-source contract](../../002-draft-ranking-week-0/contracts/projection-source.md) |

## Versioning

- Each CSV may carry a `format_version` in a leading comment line `# format_version: N`. A file
  without one is version 1, which is the format every existing capture and archive uses (FR-020).
  No existing file is rewritten.
- A change to a capture format is made in `ffcore.contract` with a new format version, and is a
  MINOR `ffcore` release if old versions remain readable, MAJOR otherwise.

## Shared validation (FR-019)

`ffcore.contract.validate_week` replaces this repo's checks in `fetch/captured.py` and xlift's in
`adapters/matchup_csv/parse.py`. The checks and their failure messages are spec 005's: coverage of
all 18 teams, symmetric pairing, integer totals, the category-win checksum against displayed
percentages, capture after the week ended, and agreement with the league calendar. Both projects
reject the same defect with the same message.

## Reading and writing stay with each project

- **This repo** reads files from `data/` (`fetch/`), passes text to `ffcore.contract`, and archives
  raw text before parsing, as today.
- **xlift** reads the same files from `CCSV_DIR/data`, parses with `ffcore.contract`, and writes the
  result into its database.
