# Contract: Archive entry additions

```text
archive/<season>/week-NN/entry-NNN/
├── raw-rosters/
│   ├── 2026-11-08.csv     # verbatim copy of every daily file in the week's pairs,
│   └── 2026-11-15.csv     # including the bridging file before the week starts
└── snapshot.json          # transactions[] now populated (data-model.md)
```

- Files are copied byte-for-byte (Principle III). Their names are the dates used in `from_day`/`to_day`.
- Existing entries without `raw-rosters/` and with `transactions: []` remain valid; they replay with
  no transaction events.
- `archive/diff.compare` already reports `transactions changed`; a re-acquired week whose detected
  transactions differ is archived as a new entry and listed as a correction.
- Replay MUST NOT read `data/rosters/`.
