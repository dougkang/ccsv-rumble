# Feature Specification: Shared Rankings Core for ccsv-rumble and xlift

**Feature Branch**: `006-shared-rankings-core`

**Created**: 2026-10-29

**Status**: Draft

**Input**: User description: "implement the feature here https://github.com/dougkang/ccsv-rumble/issues/25"
(issue #25: "consolidate xlift and ccsv-rumble power rankings backends"; the issue has no body)

Scoping decisions, made with the maintainer on 2026-10-29:

- **Shape**: extract the overlapping pieces into one shared core that both projects depend on.
  Each project keeps its own application: the weekly rumble page here, the decision-aid
  dashboard in xlift.
- **Ranking basis**: the power ranking switches to **H2H Each Category** scoring, the format the
  league actually uses, ranking teams on expected category results rather than expected matchup
  wins.
- **In scope**: category math, projections, league data capture and loading, and team strength /
  ranking.

## Clarifications

### Session 2026-10-29

- Q: Where should the shared core live? → A: A package inside the xlift repository. xlift
  already holds most of the code being consolidated (projections, team strength); ccsv-rumble
  pins that package.
- Q: Does this feature include switching xlift onto the shared core? → A: Yes. Both projects
  move onto the shared core in this feature, so the duplication is gone when it ships.
- Q: How does the shared core receive league data, given xlift's core reads only through its SQL
  schema? → A: The shared core takes plain in-memory data (rosters, category totals,
  projections) and never reads a database. xlift's SQL layer becomes the adapter that reads its
  database and passes that data in; xlift's constitution Principle VI is amended to allow this.
- Q: What is realized performance built from under each-category scoring? → A: Category
  all-play only: each week, every category compared against all 17 other teams. The actual
  category record against the real opponent feeds only the luck band.
- Q: How old can the projection set be before the scheduled run treats it as stale? → A: 7 days.
  A stale set drops the roster prior in-season and sends a notification; at week 0 it publishes
  nothing.
- Q: Which repo owns the Yahoo capture tools and the captured data files? → A: The capture tools
  move into the shared package; the captured files, and the projection set, still live in
  ccsv-rumble's `data/` directory.
- Q: Does the roster prior compare teams by category win probability or only by projected
  totals? → A: Win probabilities. The projection set carries each player's per-game averages and
  week-to-week spread, and the prior is the expected category record, ties counting half.

## Overview

Two projects model the same league, and each built its own version of the same things:

| Concern | ccsv-rumble today | xlift today |
|---|---|---|
| Category math | Its own nine-category comparison, all-play, ratio and inverted rules | Its own scoring-format module, same rules |
| Projections | A static projections file assembled from ESPN by hand | Fitted, recency-weighted distributions from NBA game logs |
| League data | Captures rosters and matchups from Yahoo into CSV files | Reads ccsv-rumble's CSV files through its own loaders |
| Team strength | PowerScore: expected *matchup* wins, category all-play, and a roster prior | Expected *category* record against every opponent |

The duplication has already caused a disagreement. xlift's spec 010 established that the league
scores **H2H Each Category**: each category of a weekly matchup counts as its own W, L or T. The
rumble page's displayed record was corrected to match (ccsv-rumble PR #30), but its ranking still
treats a week as a single matchup win or loss. Two definitions of the same rule drifted apart, and
the published ranking measures the wrong thing.

This feature gives both projects one source of truth for those four concerns, and moves the power
ranking onto each-category scoring.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The power ranking measures what the league's standings measure (Priority: P1)

A league member reads the weekly power rankings. The teams near the top are the ones winning the
most categories, and the ones with the strongest rosters for winning categories from here on,
because that is how the league's standings are decided. A team that keeps losing 4–5 is no
longer ranked as if those weeks were simple losses equal to 0–9 blowouts.

**Why this priority**: this is the only part of the feature a reader can see, and it fixes a
ranking that is measuring the wrong format today. It is also the change the shared core exists to
make trustworthy.

**Independent Test**: rank an archived week under the new algorithm and compare it with the
league's own category standings for the same weeks; publish the before/after comparison
Principle I requires.

**Acceptance Scenarios**:

1. **Given** two teams whose weekly totals win more categories against the rest of the league
   (category all-play), **When** the ranking is computed, **Then** the team with the higher
   category all-play win rate ranks higher, all else equal, regardless of who either team played.
2. **Given** two teams with identical weekly totals but different opponents, **When** the
   ranking is computed, **Then** they receive the same realized performance, and only their luck
   bands differ.
3. **Given** a week where a team loses its matchup 4–5, **When** that week's luck band is
   computed, **Then** it counts as four category wins and five losses, not as one matchup loss.
4. **Given** an archived week ranked under the previous algorithm, **When** the page is replayed,
   **Then** it reproduces the published page exactly, because replay uses the algorithm version
   that page was built with.
5. **Given** the new algorithm, **When** it is released, **Then** its declared algorithm version is
   bumped and the change carries a before/after comparison on archived weeks.

---

### User Story 2 - One definition of how categories are won (Priority: P1)

The maintainer changes, fixes or tests a category rule (a tie, a team with zero free-throw
attempts, turnovers counting lower-is-better) once, and both the rumble page and xlift use the
new rule.

**Why this priority**: every other story builds on this. It is also the cheapest slice to land and
the one that stops further drift.

**Independent Test**: run a single shared conformance suite of category comparisons, including
ties and zero-attempt ratio categories, against the shared core, and confirm that both projects'
results for the same inputs are identical.

**Acceptance Scenarios**:

1. **Given** the same two teams' weekly totals, **When** each project decides every category,
   **Then** both produce the same win, loss or tie for all nine categories.
2. **Given** a team with zero free-throw attempts against one with at least one, **When** FT% is
   decided, **Then** both projects apply the same explicit rule.
3. **Given** a category rule changes in the shared core, **When** both projects are rebuilt,
   **Then** neither keeps its own copy of the old rule.

---

### User Story 3 - One projection source (Priority: P2)

The roster prior in the power ranking and the player projections in xlift come from the same
fitted model, so a player's value doesn't depend on which tool you are looking at.

**Why this priority**: it removes a hand-assembled weekly input (the ESPN projections file) and
lets the ranking react to recent form. It depends on Story 2.

**Independent Test**: produce one projection set, feed it to both projects, and confirm the
ranking's roster prior and xlift's team totals are computed from identical per-player numbers.

**Acceptance Scenarios**:

1. **Given** a projection set produced during the attended capture step, **When** the scheduled
   run executes, **Then** it ranks from that set with no network access to player-stat sources.
2. **Given** a run, **When** it completes, **Then** the exact projection set it used is archived
   with the week, so replay never refits.
3. **Given** a rostered player the model cannot project, **When** the ranking is computed,
   **Then** the coverage caveat already published today (FR-025) still applies.

---

### User Story 4 - One way to capture and load league data (Priority: P2)

The maintainer runs one capture of rosters and matchups, with one set of capture tools, and both
projects load it through the same documented format and the same validation, so a defect in a capture is caught the same way
in both.

**Why this priority**: today xlift parses ccsv-rumble's files with its own code, so a format
change in one breaks the other silently.

**Independent Test**: load the same day's capture in both projects and confirm that both see the
same teams, rosters, and matchup totals, and that both reject the same malformed fixture with the
same reason.

**Acceptance Scenarios**:

1. **Given** a day's roster and matchup capture, **When** both projects load it, **Then** they
   agree on every team, player and category total.
2. **Given** a capture with a defect (a missing team, totals that don't reconcile with the
   displayed percentages), **When** either project loads it, **Then** it is rejected with the same
   reason, and the rumble run publishes nothing (Principle II).
3. **Given** the data format changes, **When** the change is made, **Then** it is made once, in the
   shared contract, with a version bump.

---

### User Story 5 - One team-strength model (Priority: P3)

The ranking's forward-looking component and xlift's view of a team's standing are the same
computation: each team's expected category results against every other team.

**Why this priority**: it completes the consolidation, but Stories 1–4 already deliver most of
the value and remove most of the duplication.

**Independent Test**: for one league snapshot, compare each team's forward-looking strength in the
rumble ranking with xlift's expected category record for the same team; they must match.

**Acceptance Scenarios**:

1. **Given** the same snapshot and projection set, **When** both projects compute team strength,
   **Then** they produce the same expected category record for every team.
2. **Given** any stochastic step in that computation, **When** it runs twice on the same inputs,
   **Then** it produces identical results, because the seed and iteration count are fixed inputs.

---

### Edge Cases

- **A tied category** counts as a tie (½ win) for both teams, in results and in expectations, and
  is shown in the record as a T.
- **Ratio categories with zero attempts** follow one explicit rule in both projects: zero
  attempts loses to any attempts, and ties zero attempts.
- **Week 0** (post-draft, no games played) still ranks from rosters and projections alone, now
  using the shared projection model.
- **Week 1** remains provisional: one week of real category results, blended with the roster
  prior.
- **Projections missing or stale** (produced more than 7 days before the week's league data was
  captured) is a Principle II failure for week 0. In-season it drops the roster prior, so realized
  performance carries full weight, and sends a notification; the page still publishes.
- **Archived weeks ranked under the old algorithm** keep replaying exactly with the version they
  were built with; they are not silently re-ranked.
- **The two projects on different versions of the shared core**: each project pins a version, and
  a format or rule change cannot reach the published page without a deliberate upgrade here.
- **A league that scores Most Categories** (not this league): the scoring format remains a
  declared rule, so such a league keeps matchup-based results rather than being forced onto
  each-category.

## Requirements *(mandatory)*

### Functional Requirements

**Shared core**

- **FR-001**: There MUST be a single shared core that owns: the category rules (direction, ratio
  aggregation, ties, zero attempts), the league data contract, its parsers and capture tools, the
  projection model, and the team-strength computation.
- **FR-002**: Both ccsv-rumble and xlift MUST use the shared core for every concern in FR-001 and
  MUST NOT keep their own implementation of any of them.
- **FR-003**: The shared core MUST live as its own package inside the xlift repository, with its
  own version. ccsv-rumble MUST pin a specific released version; xlift's applications consume it
  from the same repository. Upgrading ccsv-rumble is a deliberate change here, so a change in xlift
  cannot reach the published page on its own.
- **FR-003a**: The shared core package MUST be installable on its own, without xlift's
  dashboard, API or database, so ccsv-rumble does not inherit them.
- **FR-004**: The shared core MUST be pure where ccsv-rumble requires purity: category rules,
  team strength and ranking MUST be free of I/O, network and filesystem access (ccsv-rumble
  Principle I).
- **FR-004a**: The shared core MUST receive league data, projections and settings as in-memory
  values and MUST NOT read a database or files itself. Loading from files (ccsv-rumble) or from
  xlift's SQL schema is the job of each project's adapter, which hands the shared core the same
  in-memory shapes.
- **FR-004b**: Adopting FR-004a in xlift MUST be accompanied by an amendment to xlift's
  constitution Principle VI (data source orthogonality via the SQL schema) that permits the
  shared core to be fed in-memory data by xlift's SQL-reading layer.
- **FR-005**: The shared core MUST ship a conformance test suite covering every category rule,
  including ties and zero-attempt ratio categories, and both projects MUST run it.
- **FR-006**: The shared core MUST NOT add a runtime dependency to ccsv-rumble that the scheduled
  run does not need. Dependencies needed only for fitting projections or for xlift's dashboard
  MUST stay out of the scheduled run's install (ccsv-rumble dependency restraint).

**Scoring format and ranking**

- **FR-007**: The league's scoring format MUST be a declared setting, with **H2H Each Category**
  for this league. The format decides how a matchup turns into standings results.
- **FR-008**: Under H2H Each Category, realized performance MUST be the team's **category
  all-play win rate**: each week, each of the nine categories is compared against all 17 other
  teams (ties counting half), and nothing else. Expected matchup wins MUST NOT be an input under
  this format.
- **FR-008a**: The **luck band** MUST compare the team's actual category record against its real
  opponents (each matchup contributing nine W/L/T results) with its category all-play win rate
  over the same weeks. The actual record MUST NOT affect rank.
- **FR-009**: The forward-looking component (the roster prior) MUST be each team's expected
  category results against the league, computed by the shared team-strength model.
- **FR-010**: The ranking MUST keep its existing structure — realized performance (FR-008)
  blended with the roster prior (FR-009), with the prior's weight shrinking as weeks are played,
  and recent weeks weighted more.
- **FR-011**: The ranking change MUST bump the declared algorithm version and MUST include a
  before/after comparison on every archived week of the 2026-27 season (ccsv-rumble Principle I).
- **FR-012**: Replaying an archived week MUST use the algorithm version and inputs recorded with
  that week, and MUST reproduce its published page byte for byte.
- **FR-013**: Nothing about the ranking's computation MAY appear on the published page or in the
  article, as today (FR-032).

**Projections**

- **FR-014**: There MUST be one projection source: the shared core's fitted model. The
  hand-assembled ESPN projections file MUST be retired as an input to the ranking.
- **FR-015**: Projections MUST be produced during the attended capture step, not during the
  scheduled run, and MUST be written as a data artifact the scheduled run reads.
- **FR-016**: Every run MUST archive the exact projection set it ranked from, with its source and
  production time, so replay never refits (ccsv-rumble Principle III).
- **FR-016a**: A projection set MUST be treated as **stale** when it was produced more than 7 days
  before the week's league data was captured: the `captured_at` of the week's matchup rows in season, or
  the run's archived acquisition time at week 0, when there are no matchup rows. Both times are archived, and age is never measured
  against the wall clock, so replaying an archived week reaches the same verdict. A stale set MUST be
  handled like a missing one: at week 0 the run publishes nothing, exits non-zero and notifies; in
  season the roster prior is dropped, the page publishes, and a notification names the set's age.
- **FR-017**: Projection coverage checks and the published coverage caveat MUST behave as they do
  today: week 0 publishes nothing below the coverage floors; in-season, thin coverage drops the
  prior rather than failing the run.

**League data**

- **FR-018**: The roster and matchup capture format MUST be defined once, in the shared contract,
  and both projects MUST parse it with the shared parsers, which turn file contents into the
  in-memory shapes of FR-004a. Reading the file from disk, and in xlift writing it into the
  database, stay in each project's adapter.
- **FR-018a**: The capture tools (the browser-driven Yahoo roster, matchup and draft captures,
  and the daily refresh that runs them) MUST move into the shared package, and both projects MUST
  run captures through it. Neither project keeps its own copy of a capture tool.
- **FR-018b**: Captures and the projection set MUST be written to ccsv-rumble's `data/`
  directory, which stays the canonical store the scheduled run reads. xlift reads them from there.
- **FR-018c**: The capture tools and their browser dependencies MUST be an optional part of the
  shared package that the scheduled run does not install (FR-006).
- **FR-019**: Capture validation (missing teams, totals that don't reconcile with displayed
  percentages, captures taken before a week was final) MUST be shared, so both projects reject
  the same defects for the same reasons.
- **FR-020**: Existing captures and archives MUST remain loadable without being rewritten
  (archives are append-only).

**Team strength**

- **FR-021**: The team-strength model MUST produce, for each team, its expected category record
  against every other team, from rosters and a projection set: for each category and opponent,
  P(win) + ½·P(tie), where each probability comes from both teams' projected weekly totals and
  their week-to-week spread. A category is never scored as a certain win or loss from averages
  alone.
- **FR-022**: If the model has any stochastic step, its seed and iteration count MUST be explicit
  inputs, recorded with the run, so the same inputs always produce the same output.

### Key Entities

- **Scoring format**: the league's declared rules: the nine categories, each one's direction and
  aggregation (additive or ratio), the tie rule, and how a matchup becomes standings results (Each
  Category or Most Categories).
- **Category result**: one category of one matchup, from one team's side: W, L or T.
- **Category all-play win rate**: the share of category comparisons a team wins against every
  other team in a week (9 categories × 17 teams), ties counting half. It is the realized
  performance input.
- **League capture**: a day's snapshot of rosters and matchup category totals, with when it was
  captured and the matchup week it belongs to.
- **Projection set**: per player, the projected per-game average and week-to-week spread for each
  category (made and attempted for FG% and FT%), plus expected games; with its source, the
  fitting window and when it was produced. It is archived with each week.
- **Team strength**: a team's expected category record against each other team, derived from its
  roster and a projection set.
- **Algorithm version**: the declared version of the ranking computation, recorded with every
  archived week.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For every archived 2026-27 week, the actual category results behind each team's
  luck band sum to exactly the category record shown on the page and to the league's own
  category wins in the matchup capture, for all 18 teams.
- **SC-001a**: Swapping two teams' opponents in an archived week, with their totals unchanged,
  leaves every team's rank unchanged.
- **SC-002**: When the feature ships, each of the four concerns in FR-001 is implemented in exactly
  one place, the shared package; neither project contains its own copy of a category rule,
  capture parser, projection fit or team-strength calculation.
- **SC-003**: On a shared set of conformance cases, the two projects' category decisions agree in
  100% of cases.
- **SC-004**: For the same snapshot and projection set, the two projects' team-strength results
  agree to within 1e-9 for all 18 teams.
- **SC-005**: Every previously published page still replays byte for byte after the change.
- **SC-006**: The weekly maintainer workload does not grow: the attended capture remains one
  session, and assembling the ESPN projections file is no longer part of it.
- **SC-006a**: A run given a projection set produced 8 days before its league data was captured
  publishes in-season without a roster prior and sends a notification; at week 0 it publishes
  nothing.
- **SC-007**: The scheduled run still completes with no human input and no network access to
  player-stat sources.

## Assumptions

- The league scores **H2H Each Category**, as established in xlift's spec 010 and confirmed by the
  league's own records (the matchup capture's per-team category wins).
- Both projects are maintained by the same person, so coordinated changes across them are
  acceptable. This feature spans both repositories: the shared package is created in xlift, xlift's
  tools move onto it, and ccsv-rumble moves onto it.
- xlift's in-progress spec 010 (H2H each-category scoring) is uncommitted in that repository. It
  MUST land before this feature's xlift work starts, since the shared scoring format builds on it.
- The scheduled run installs the shared core from a pinned release of the xlift repository, which
  is public, so no new credential is needed for the run (ccsv-rumble Principle V).
- xlift's fitted projections need NBA game logs, which are only reliably reachable from a home
  network; that is why fitting happens during the attended capture step (FR-015), which already
  happens before the scheduled trigger.
- The rumble page keeps its public behavior otherwise: same sections, same accessibility and
  weight budget, same article rules. Only the ranking basis and the projection source change.
- The week 0 draft-based projection page already published for 2026-27 is not regenerated; it
  remains as published under its recorded algorithm version.
- xlift's dashboard and its other tools (Impact Analysis, Player Analysis) are not redesigned; they
  are only switched onto the shared core.
- The shared core runs on the toolchain this repository already pins; xlift's requirements already
  allow it, so neither project has to change toolchains to adopt it.
