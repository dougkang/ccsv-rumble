# Feature Specification: Roster Transaction Events

**Feature Branch**: `006-shared-rankings-core` (no feature branch created — no `before_specify` git hook is registered)

**Created**: 2026-11-22

**Status**: Draft

**Input**: User description: "use the daily roster data (data/rosters/<date>.csv snapshots) to detect transactions — adds, drops, trades, IL moves — and write significant ones as events in the weekly power rankings and article"

**Does not change**: the ranking itself. Transactions become *events* — facts the weekly column may
cite — and never alter a team's rank, score, or roster prior. The rankings algorithm version is
unchanged.

## Background

Today the weekly column is given a list of "notable events" to explain movers. With captured league
data that list holds only one kind of entry: every player currently carrying an injury status. Week 4
had 42 events, all of them injury listings, and most describe players who were already injured the
week before. The column was told not to lean on them (commit `8e95e12`), because they explain nothing.

Meanwhile the capture already writes a dated roster file every day (`data/rosters/<date>.csv`). Two
consecutive files show who joined a team, who left, who moved between teams, and whose injury status
changed. Between 2026-11-08 and 2026-11-15 alone they show 22 additions, 13 departures, and 3 players
changing teams. None of that reaches the column.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The column can explain a mover with a real roster move (Priority: P1)

A league member reads the weekly column. A team climbed four spots, and the column says why: they
picked up a productive player early in the week. A team that fell is described as having lost a key
player to the injured list, not as one of 42 indistinguishable injury listings.

**Why this priority**: explaining movement is the column's job, and it currently has no roster-move
facts to explain it with. This is the whole value of the feature.

**Independent Test**: take the daily roster files for one week, run the weekly report, and check the
events handed to the column: each detected move appears once, with the team, the player, and the day
range it happened in, and every event can be traced to a difference between two named roster files.

**Acceptance Scenarios**:

1. **Given** a player absent from a team in one day's roster file and present in the next, **When**
   the week containing the later file is reported, **Then** an "added" event names that team, that
   player, and the two dates bracketing the change.
2. **Given** a player present on a team in one file and absent from every team in the next, **When**
   the week is reported, **Then** a "dropped" event names the team and player.
3. **Given** a player on team A in one file and on team B in the next, **When** the week is reported,
   **Then** one "changed teams" event names both teams; it is called a trade only when the rule in
   FR-006 holds.
4. **Given** a player whose status goes from healthy to IL (or the reverse) between two files,
   **When** the week is reported, **Then** one status-change event records the old and new status.
5. **Given** a player who was already IL at the start of the week and is still IL at its end,
   **When** the week is reported, **Then** no event is produced for that player.

---

### User Story 2 - Only significant moves reach the column (Priority: P1)

The column receives the moves worth writing about, not every waiver-wire shuffle. A team streaming
bench players every day does not bury the one move that mattered.

**Why this priority**: an unfiltered list recreates today's problem — a long list the column cannot
use. 20–45 status changes occur between consecutive files.

**Independent Test**: for a fixed week of roster files and a fixed projection set, the set of
significant events is identical on every run, and each event's significance can be reproduced from
the declared rule alone.

**Acceptance Scenarios**:

1. **Given** the same roster files and projections, **When** the week is reported twice, **Then**
   the significant events and their identifiers are identical.
2. **Given** an addition and a drop of players below the significance threshold, **When** the week
   is reported, **Then** neither reaches the column.
3. **Given** any change of teams that FR-006 classifies as a trade, **When** the week is reported,
   **Then** it reaches the column regardless of the players' value.

---

### User Story 3 - A past week replays with the same events (Priority: P2)

The maintainer replays a published week months later and gets the same page and the same events,
even though the daily roster files have since been edited, re-captured, or deleted.

**Why this priority**: replay reproducibility is a constitutional guarantee (Principle I, III). It
matters less to readers than Stories 1–2 but is not optional.

**Independent Test**: run a week, delete `data/rosters/`, replay the week from the archive, and
compare: identical events and identical page.

**Acceptance Scenarios**:

1. **Given** an archived week, **When** the daily roster files are removed and the week is replayed,
   **Then** the events and the page are byte-identical to the original.

---

### Edge Cases

- **Missing days**: the files are not daily in practice (2026-11-03 is followed by 2026-11-08). A
  change is dated by the two files that bracket it ("between Nov 3 and Nov 8"), never by a guessed
  day.
- **Week boundaries**: a change bracketed by files on both sides of a week boundary belongs to the
  week of the later file, so no change is reported twice or lost.
- **Add then drop inside one gap**: a player picked up and released between two files is invisible
  and produces no event. This is accepted, not a defect.
- **Add and drop of the same player across files within the week**: reported as two events, in
  order.
- **The same player listed twice in one file**, or a file missing teams: the file is defective; the
  run treats it the way a defective capture is treated today (FR-010).
- **No earlier file for the first day of a week** (e.g., week 1, or a gap at season start): the first
  file has nothing to diff against and produces no events.
- **Team renamed between files**: team identity is the team id, so a rename produces no events.
- **Status codes**: the files carry `IL`, `O`, `Q`, `NA`, and blank (healthy). Changes into or out of
  `IL` are IL moves (FR-005); changes into or out of `O` are out designations (FR-005a). Changes
  involving only `Q`, `NA`, or blank produce no event. A move straight from `O` to `IL` is one IL
  move, not two events.
- **Player with no projection**: cannot be ranked within his team, so his additions, drops, and
  status changes are never significant (trades still are, per FR-009).

## Clarifications

### Session 2026-11-22

- Q: What makes a move significant? → A: The player ranks among his team's top 8 projected players
  (FR-008).
- Q: Are O/Q status changes in scope? → A: IL moves, plus significant players changing to or from O.
  Q changes are not (FR-005a).

## Requirements *(mandatory)*

### Functional Requirements

**Detection**

- **FR-001**: For each week reported, the system MUST compare each pair of consecutive daily roster
  files whose later file falls inside that week, plus the pair bridging from the last file before
  the week.
- **FR-002**: An **addition** MUST be recorded when a player appears on a team in the later file and
  was on no team in the earlier one.
- **FR-003**: A **drop** MUST be recorded when a player is on a team in the earlier file and on no
  team in the later one.
- **FR-004**: A **team change** MUST be recorded when a player is on team A in the earlier file and
  team B in the later one. It MUST NOT also be recorded as a drop and an addition.
- **FR-005**: An **IL move** MUST be recorded when a player's status changes into or out of `IL`
  while on the same team.
- **FR-005a**: An **out designation** MUST be recorded when a player's status changes into or out of
  `O` while on the same team, unless the same change is already an IL move.
- **FR-006**: A team change MUST be labeled a **trade** only when, within the same file pair, at
  least one player moved from A to B and at least one from B to A. Every other team change MUST be
  described neutrally ("moved from A to B"), because the files cannot distinguish a trade from a drop
  followed by another team's claim.
- **FR-007**: Every detected change MUST carry the dates of the two files that bracket it.

**Significance**

- **FR-008**: An addition, drop, team change, IL move, or out designation MUST be significant when
  the player ranks among the **top 8 projected players on the team concerned**, using the week's
  archived projection set and the same per-player value the roster prior already uses to choose
  contributors. The team concerned is the team the player joined (addition), left (drop), or is on
  (IL move, out designation); for a team change it is either team. The rank is taken in the roster
  file where the player is on that team: the later file for an addition, the earlier file for a
  drop, and the earlier file for a status change. The threshold (8) MUST be a declared configuration
  value (Principle I).
- **FR-008a**: A week with no usable projection set MUST report only trades, and the run log MUST
  say significance could not be judged.
- **FR-009**: Trades (per FR-006) MUST always be significant.

**Integrity**

- **FR-010**: A daily roster file that is malformed, lists a player twice, or is missing teams MUST
  be treated as a defective capture: the run fails and publishes nothing, as captures are handled
  today. An absent file for a day is not a defect (see Edge Cases).
- **FR-011**: The daily roster files used for a week MUST be archived with that week's entry, so
  replay never reads `data/rosters/` (Principle III).
- **FR-012**: A week with no daily roster files MUST report no transaction events and MUST NOT fail.

**Output**

- **FR-013**: Significant changes MUST be handed to the weekly column as events, with stable
  identifiers derived from the week, the kind of change, the player, and the bracketing dates, so
  the column's citations survive a rerun.
- **FR-014**: The existing "every currently injured player" events MUST be replaced by IL-move events
  from FR-005, so a player injured for three weeks produces one event, in the week it happened.
- **FR-015**: Event text MUST use only facts present in the roster files: team names, player names,
  dates, and statuses. It MUST NOT invent a reason for a move (Principle II).
- **FR-016**: The run log MUST report, per week, the file pairs compared and the count of changes
  detected and kept as significant (Observability).

### Key Entities

- **Daily roster file**: one capture day's league-wide rosters — team, player, status, team name,
  manager. Identified by its date.
- **Roster change**: one difference between two consecutive files — kind (addition, drop, team change,
  trade, IL move), player, team(s), old and new status where relevant, and the two bracketing dates.
- **Significant event**: a roster change that passes the significance rule; what the column sees.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For the 2026-11-08 → 2026-11-15 file pair, every addition, drop, team change, and IL
  move a person finds by comparing the two files by hand is detected, and nothing else is.
- **SC-002**: A player continuously on IL for a whole week produces zero events that week (today it
  produces one every week).
- **SC-003**: The column receives fewer events than today in every week replayed from 2026-27 weeks
  2–4 (today: 42 in week 4), while every trade is included.
- **SC-004**: Replaying any archived week with `data/rosters/` deleted gives a byte-identical page.
- **SC-005**: Running the same week twice gives identical event identifiers.

## Assumptions

- The daily roster files are the only source of transaction data; the capture provider records no
  transactions today, and Yahoo's transaction feed stays out of scope.
- Events affect the column only. No event is shown in the ranking table, and the ranking is
  unchanged.
- The files keep their current columns (`team_id, player_id, name, positions, nba_team, status,
  team_name, manager`) and their daily-file naming.
- Weeks before this feature ships are not re-published. Their archived events stand.
- Player and team names are already public on the page, so this adds no member data (Principle V).
