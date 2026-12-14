# Research: Roster Transaction Events

No NEEDS CLARIFICATION remained after the 2026-11-22 session. These are the design decisions.

## R1 — Where detection runs

**Decision**: Diff at acquisition (`fetch/` loads the files, `rank/transactions.py` diffs them, pure)
and store the result in the week's `Snapshot.transactions`, which already exists and is archived.

**Rationale**: `Snapshot.transactions` is already serialized, already compared by `archive/diff`
(a changed diff becomes a correction entry), and already read by `rank/events.transaction_events`.
Replay then needs nothing from `data/rosters/`.

**Alternatives**: diff at ranking time from archived raw files — works, but makes `rank/` parse
CSV, which the architecture test forbids.

## R2 — Significance input

**Decision**: Use `rank.projected.player_values` (summed per-category z-scores, turnovers
subtracted) over the week's archived projection set. A player's team rank is his position, by that
value, among the player ids on the team in the relevant file (FR-008). Unprojected players rank last.

**Rationale**: already declared, reproducible from the archived snapshot, and already the scalar
that picks contributors for the roster prior. No second notion of player value.

**Consequence**: the team's roster in the relevant file must be available at significance time. Each
`Transaction` therefore carries the player ids on the team concerned in that file (`team_context`),
so `rank/` decides significance without the daily files.

**Alternatives**: league-wide top 150 (rejected in clarification); storing full daily rosters in the
snapshot (≈8× the roster data per week for one lookup).

## R3 — Which files belong to a week

**Decision**: Files are dated by name (league-local day). For week W with range [start, end], compare
every consecutive pair (a, b) of all available files where `start <= b <= end`. The first pair may
bridge from a file before `start`.

**Rationale**: each change is attributed to exactly one week (the week of the later file), so nothing
is counted twice or lost across a boundary (spec Edge Cases). Observed gaps (Nov 3 → Nov 8) are
handled by bracketing dates, not interpolation.

## R4 — Trade vs. move

**Decision**: Within one file pair, group team changes by unordered team pair {A, B}. If players moved
both A→B and B→A, each is a `TRADE`; otherwise `MOVE`.

**Rationale**: the files cannot tell a trade from a drop plus another team's claim. Reciprocity in
one pair is the only evidence available. Observed data: the three Nov 8→15 team changes were all
one-directional, so all would be `MOVE`.

## R5 — Status changes

**Decision**: Same team in both files and status changed:
- either side is `IL` → `IL` event (old → new);
- else either side is `O` → `OUT` event;
- else (`Q`, `NA`, blank only) → nothing.

**Rationale**: clarification Q2-B. `O → IL` is one IL event.

## R6 — Replacing `injury_events`

**Decision**: Remove `injury_events` from `derive_events`. Status events now come only from R5.

**Consequence for replay**: replaying an archived week recomputes events, so weeks 1–4 replay with
zero events instead of their injury list. Pages do not render events, so `verify` (page comparison)
still passes. The archived `publishable.json`/`article.json` are not rewritten.

## R7 — Defective files

**Decision**: Reuse `fetch/rosters.parse_rows` (rejects missing columns, blank ids, duplicate
players) and add: every one of `config.TEAM_COUNT` teams present. Failures raise `RosterError`.

**Rationale**: a daily file with 17 teams would report one team's whole roster as dropped.

## R8 — Article prompt

**Decision**: Update the EVENTS description in `article/prompt.py` to name the kinds, say that a
`move` is not necessarily a trade, and keep "do not invent a reason". Drop the 8e95e12 line about IL
moves once the list is filtered.
