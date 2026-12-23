# ccsv-rumble

Weekly power rankings and write-up generator for an 18-team head-to-head 9-category
fantasy basketball league.

Once a week it pulls the full league grid from Yahoo, computes power rankings with the
all-play algorithm in [`docs/rankings-algorithm-v1.md`](docs/rankings-algorithm-v1.md),
optionally asks Claude or OpenAI to write a short column about the week, renders static HTML, and pushes it
to the `pages` branch.

**Live site:** <https://dgkng.io/ccsv-rumble/>

## Repository layout

| Branch | Contents |
|---|---|
| `main` | Generator code, specs, docs, and the archive |
| `pages` | Generated website (orphan branch; GitHub Pages source) |

Publishing targets a branch of this same repository. There is no scheduled workflow: runs are started
by hand, and the archive they write has to be committed by hand too.

## Quick start

```bash
uv sync                                    # Python 3.14 + dependencies
uv run pytest                              # offline test suite
uv run ccsv-rumble dry-run --week 1        # fetch and render, publish nothing
```

## Commands

| Command | What it does |
|---|---|
| `run` | The weekly job: detect gaps and corrections, acquire, rank, write, render, push once |
| `dry-run` | Everything except publishing. `--from-archive` skips network and model entirely |
| `republish --week N` | Refresh one published page from its saved public report and article |
| `republish --all` | Refresh all published weeks and the index in one push |
| `replay --week N` | Rebuild a past week from the archive. No network, no model |
| `verify --week N --against PATH` | Confirm a replay matches what is published, byte for byte |

Useful flags: `--no-backfill` (current week only), `--recheck-weeks N` (correction
window; `0` disables), `--entry ID` / `--latest` on replay.

### Optional weekly artwork

Place `image.png` beside the entry’s `publishable.json`, for example
`archive/2026-27/week-08/entry-001/image.png`. Run `uv run ccsv-rumble republish --week 8`
to add it to an existing page. The image appears above Rankings and scales to the
column width. The page and its PNG ship together as `week-08.html` and `week-08.png`.
Entries without an image keep their original layout.

### Publish a design change

Run one of these from the checkout containing the updated templates and local archive.

```bash
uv run ccsv-rumble republish --week 8
uv run ccsv-rumble republish --all
```

Both commands publish directly to GitHub using the same repository and Git credentials as
`run`. They read the existing `pages` branch and use the archive entry recorded on each
page. They preserve the original date, rankings, history and article, including weeks
that had no article. They skip data collection, scoring and article generation.

Only weeks already on the branch are eligible. An unpublished correction stays unpublished.
If a required report or article is missing or the saved rankings disagree with the
published page, the entire update stops before pushing.
Unchanged output creates no commit. Use `--archive`, `--season` or `--branch` to override
the defaults.

## Configuration

All secrets come from the environment; none may be passed as arguments.

| Variable | Required | Purpose |
|---|---|---|
| `YAHOO_CLIENT_ID` | yes | OAuth2 app credential |
| `YAHOO_CLIENT_SECRET` | yes | OAuth2 app credential |
| `YAHOO_REFRESH_TOKEN` | yes | Long-lived; access tokens derived per run |
| `YAHOO_LEAGUE_KEY` | yes | e.g. `454.l.XXXXXX` |
| `ANTHROPIC_API_KEY` | no | Weekly columns and draft recaps with Anthropic (default) |
| `OPENAI_API_KEY` | no | Weekly columns and draft recaps with `--article-provider openai` |
| `GITHUB_TOKEN` | in CI | Supplied automatically by Actions |
| `GITHUB_REPOSITORY` | in CI | Supplied automatically by Actions |

### Article generation

Both `run` and `dry-run` use Anthropic by default. To use OpenAI (`gpt-4.1`),
set `OPENAI_API_KEY` in your environment and select it explicitly for each run.

```bash
uv run ccsv-rumble dry-run --week 8 --article-provider openai
uv run ccsv-rumble run --week 8 --article-provider openai
```

The selection applies to all weeks in the run, including backfills and the Week 0
draft recap. Only the selected provider receives the prompt. Without its key, or
with `--no-article`, the page includes rankings and events without a write-up.
A failed request leaves that week without an article. Replay and republish use
archived articles and require no model credentials.

### One-time setup

1. **Yahoo OAuth app** — create one at <https://developer.yahoo.com/apps/>.

   **The app must be granted Fantasy Sports → Read.** This is the single most likely
   setup failure, and it does not look like a permission problem: every fantasy
   endpoint returns `403 Forbidden` with *"This application is not authorized to
   perform this action"* — including `game/nba`, which involves no league at all. The
   token refresh still succeeds with `200 OK`, so auth appears healthy right up until
   the first real request.

   Two tells that the permission is missing: the token response carries no `scope`
   field and no `xoauth_yahoo_guid`.

   **Changing app permissions does not upgrade existing tokens.** After granting
   Fantasy Sports access, re-run the consent flow to mint a *new* refresh token; the
   old one keeps its original (empty) grant forever.

   Then confirm the account can see the league, and get its exact key:

   ```bash
   uv run ccsv-rumble leagues
   ```

   League keys are `{game_key}.l.{league_id}` where `game_key` is a season-specific
   **number** (e.g. `466.l.194131`). The sport code form — `nba.l.194131` — also
   returns 403, which is easy to mistake for the permission problem above.

   Finally, store the four `YAHOO_*` values as Actions secrets. Everything after that
   is unattended.
2. **Article generation** — optionally configure the selected provider’s API key above.
3. **GitHub Pages** — already enabled on the `pages` branch at `/`.
4. **Enforce HTTPS** once GitHub provisions the certificate:
   ```bash
   gh api repos/dougkang/ccsv-rumble/pages --jq '.https_certificate.state'   # wait for non-null
   gh api -X PUT repos/dougkang/ccsv-rumble/pages -F 'https_enforced=true'
   ```

### `data/rosters.csv`

Who is on which team. **League** data, and a separate input from projections.

Required for the week-0 draft ranking, and it is what supplies the in-season roster prior. Nothing
acquires rosters automatically yet — the Yahoo app is gated behind Yahoo's review — so capture them
from the league pages in a browser:

```
1. Open a team's roster page.
2. Paste tools/yahoo_roster_capture.js into the DevTools console.
3. __roster.grab()        for each team, navigating between calls
4. __roster.status()      shows which teams are still missing
5. __roster.save()        downloads rosters.csv
```

```csv
team_id,player_id,name,positions,nba_team,status,team_name,manager
t.01,nba.p.1234,A. Player,"PG,SG",LAL,,Keyboard Cats,Doug Kang
```

`positions` uses the provider's raw eligibility; `team_name`, `status` and `manager` are optional.

`manager` is the only source for the Manager column at week 0, since there is no scoreboard to read
it from. Yahoo shows it on the team page as `Name (Since 'YY)` beside the level badge — the word
"Manager" appears nowhere near it, so the scraper keys on the `(Since 'YY)` span instead. A team
whose manager cannot be read gets a **blank** cell, never its id: `t.04` is a plausible label for a
team and a nonsensical one for a person.

**Why this is not folded into `projections.csv`.** It looks like one file would do, and it would be
wrong. FR-025 requires that a rostered player with *no* projection be counted rather than dropped —
and a projections file omits exactly those players by construction. The two inputs disagree about
who exists, which is why both are needed.

**Before the draft there is nothing to capture, and that is fine.** With no roster file the run
publishes nothing, exits zero, and sends no notification: an undrafted league is a normal state.
The reason is logged every run, because that log line is the only signal a deliberately silent
outcome has.

### `data/draft-results.csv`

The draft board, pick by pick. **League** data, and needed only by the week-0 recap — the
ranking never reads it.

```
1. Open https://basketball.fantasysports.yahoo.com/nba/<league-id>/draftresults
2. Paste tools/yahoo_draft_capture.js into the DevTools console.
3. __draft.save()         downloads draft-results.csv
```

```csv
round,pick_in_round,overall,player_id,player_name,nba_team,positions,team_name
1,1,1,nba.p.5352,Nikola Jokić,DEN,FC,🥭 smoothie's team
```

`team_name` is the display name, which is all the page offers; it is resolved against
`rosters.csv` to get the `t.NN` id every other stage uses. **Both files must come from the
same league** — a team named here but not there makes the board unusable rather than
silently dropping a team from the recap. Gitignored.

**Capture after the draft finishes, not during.** A board with a gap, a missing team, or a
partial round is treated as *unavailable*: the page publishes its ranking and omits the
article entirely. A recap written from half a draft would confidently describe a draft that
did not happen, and unlike a missing article, a wrong one looks fine to a reader.

**Without the file the page still publishes** — ranking table, no article section, no
placeholder, and a notification if article generation is enabled. On a rankings-only
deployment there is no notification, because no recap was ever going to be written.

### The weekly chore: capture, commit, push

**This is attended on purpose, and it happens *before* the run.** Capture is not part of the run — it
produces committed files that the run reads. See
[`specs/004-browser-session-provider/spec.md`](specs/004-browser-session-provider/spec.md).

Every day:

```bash
uv run python tools/chrome_capture.py dailies        # rosters + today's matchup snapshot
git add data/ && git commit -m "data: 2026-10-26" && git push
```

Each run writes `data/matchups/<today>.csv`, a snapshot of the week in progress, and
`data/rosters/<today>.csv`, that day's rosters. Every day's files are kept, for the player impact
tool's day-over-day deltas, which pair a day's rosters with that day's matchups by file name.
`data/rosters.csv` is still updated each time with the latest rosters, and it is what the run reads.
The run also compares consecutive daily roster files to find the week's adds, drops, team changes,
and IL and out moves, and gives the significant ones to the column (spec 007). It reads them from
`data/rosters/`, beside `--rosters`, or from `--rosters-dir`. Commit them along with the matchups:
a run on another machine without them reports no roster moves. On the first run after a week ends, normally
Monday, `dailies` also takes that week's **final** capture into the same file. That final capture
is the one the ranking run uses; mid-week snapshots are never ranked. So the Monday `dailies` must be
done before you start the week's run. `matchups` alone takes only the snapshot, and `--week N` captures one
specific week. Capturing again on the same day replaces that day's rows for the week; other days'
files are never touched.

Player form, after the week ends, for the column's **slump** events:
`uv run python tools/capture_form.py` (or `--week N`) writes `data/form/<week end>.json` from xlift's
player leaderboard (`--xlift-url`, default the xlift dev server on `cookinggeorge.local:5173`). For
each rostered player it records xlift's value over his last 5 games played and over his usual 82, as
of the week's last day. The run reads the file beside `--rosters` (or `--form-dir`) and archives it;
a star (top 3 on his team by usual value) whose last 5 games come in at 70% or less of usual becomes
a slump event. The values themselves are never published. Commit the file with the week's other
captures; a week without one simply has no slump events.

To preview a week that has not ended yet, from its latest snapshot:
`uv run ccsv-rumble dry-run --week 2 --force --out preview/`. That command uses a scratch archive and
never publishes. `run --week 2 --force` does publish it, and writes the real archive. The final
capture then counts as a correction, which is never republished, so the partial page stays up until
you run `run --week 2` again after the week ends.

Each capture records when it ran and the week's dates as the scoreboard shows them. The run refuses
a week captured before it ended unless given `--force`, and fails if those dates disagree with its own calendar — league
weeks are a short Tue–Sun week 1, then Mon–Sun. Yahoo stretches some weeks over two Mon–Sun spans
(week 7 of 2026-27, Nov 30 – Dec 13, and the All-Star week); list each in `LONG_WEEKS` in
`src/ccsv_rumble/config.py`, and both the run and the capture tool number later weeks to match. A
stretched week missing from that table fails the check by name. If the scoreboard's dates cannot be read, pass them yourself:
`--week-start 2026-10-20 --week-end 2026-10-25`.

Projections, before the week they are for. `--week N` names the league week, and defaults to the
week ahead. The window ESPN counts games over is that week's dates as Yahoo's scoreboard shows
them, so it is always exactly the days the matchup will score. `--week-start`/`--week-end` override
it only if the scoreboard's dates cannot be read:

```bash
uv run python tools/chrome_capture.py projections --week 2
uv run python tools/merge_projections.py \
    --projections data/espn-projections.csv --games-json data/games.json
```

The run reads weeks ≥ 1 from the capture by default (`--source capture`, `--matchups
data/matchups`) and needs no Yahoo credentials. `--source yahoo` uses the API instead, for
when Yahoo approves the app. See
[`specs/005-captured-league-provider`](specs/005-captured-league-provider/spec.md).

`chrome_capture.py` drives the same scrapers through Chrome via AppleScript, so there is no manual
navigation and **no download**: `execute javascript` returns the CSV to stdout and Python writes it.
That matters because macOS blocks a terminal-launched process from reading `~/Downloads`, which this
project hit for real.

It needs one Chrome setting, once per machine — **View → Developer → Allow JavaScript from Apple
Events**. Without it every call fails with `Access not allowed. (-1723)`; the script checks up front
and says so rather than letting AppleScript's error surface raw.

Individual captures: `chrome_capture.py draft`, `rosters`, `matchups`, or `projections`. The league id comes from
`--league`, else `$YAHOO_LEAGUE_ID`, else whichever Yahoo tab is open — tab discovery last, because
the captures navigate the tab themselves and it may be showing ESPN by the time the next one runs.

**If the capture is skipped**, the run fails: it exits 1, publishes nothing, and sends a failure
notification naming the missing week and the command that captures it. Last week's page stays live.
A week captured too early (before its last Sunday is over), or with a misread column, fails the same
way. Capture, then run again; or let the next week's run pick the week up as a backfill. The one exception is the correction window: a recent week the capture no
longer carries is skipped (the archived version stands), since there is nothing to correct it with.

<details>
<summary>Doing it by hand in the DevTools console</summary>

```bash
# 1. Rosters — paste tools/yahoo_roster_capture.js on a Yahoo team page
#    __roster.grab() on each of the 18 teams, then __roster.save()
#    → data/rosters.csv

# 2. Projections + schedule — paste tools/espn_projections.js on fantasy.espn.com
await __espn.projections()                      # → espn-projections.csv
await __espn.schedule("20261026", "20261101")   # → games.json

# 3. Draft board (week 0 recap only) — paste tools/yahoo_draft_capture.js
#    on the league's draftresults page, then __draft.save()
#    → data/draft-results.csv

# 4. Join the projections onto your Yahoo player ids
uv run python tools/merge_projections.py \
    --projections ~/Downloads/espn-projections.csv \
    --games-json  ~/Downloads/games.json
    # → data/projections.csv

# 5. Publish
uv run ccsv-rumble dry-run --out /tmp/site
```

</details>

**Why ESPN rather than a paid source.** Its projections table shows `FG%`/`FT%`
with no attempts — the one shape the ranking genuinely cannot use, since neither
makes nor attempts can be recovered from a percentage alone. But its API carries
raw `FGM/FGA/FTM/FTA`, which is what `espn_projections.js` reads. Free, and no
third party's numbers are republished: strict disclosure means only rank reaches
the page.

**Two traps worth knowing**, both found by hitting them:

- ESPN's games figure is **season** games (65–72). Using it as the week's games
  credits a player with a whole season of production in one week, so
  `--games-json` supplies the real per-club schedule instead. The spread is
  real: in a typical week some clubs play 4 and some play 2.
- Yahoo and ESPN disagree on six club abbreviations (`GSW`/`GS`, `NOP`/`NO`,
  `NYK`/`NY`, `SAS`/`SA`, `UTA`/`UTAH`, `WAS`/`WSH`). The merge tool maps them;
  without that those six clubs get zero games, which reads as "did not play" and
  quietly drops their players out of every lineup.

### `data/projections.csv`

Per-player, per-game projections for all nine categories. Required for the week-0 draft
ranking; optional in-season, where it supplies the forward-looking term.

> **The format changed in `002`.** The old single-value schema — `player_id,value` — is now
> **rejected at ingest**, not silently accepted. One pre-aggregated number cannot produce a
> category profile, which is the main reason a week-0 page is worth publishing at all.

```csv
player_id,name,positions,projected_games,pts,reb,ast,stl,blk,tpm,to,fgm,fga,ftm,fta
nba.p.1234,A. Player,"PG,SG",4,24.1,4.2,6.8,1.1,0.4,2.9,2.4,8.6,18.8,4.1,4.7
```

- **FG and FT must be makes and attempts, never a percentage.** A source publishing `FG%`
  is refused with an explicit error rather than partially used: `.458` is consistent with
  `11/24` and with `22/48`, which aggregate into a team week differently, so the attempts
  cannot be recovered. This is a go/no-go on any projection source.
- `projected_games` is that player's real-schedule games for the target week, per player —
  not a league-average constant.
- `positions` uses the provider's raw eligibility. This league's lineup is `2G, 3FC, 1 Util`,
  so a guard fills `G`, a forward or centre fills `FC`, and anyone fills `UTIL`. A player
  with no positions listed is eligible for `UTIL` only.
- Values are per-game and fractional. They are summed across the week and rounded **once**,
  at the end.
- The file is gitignored. See
  [`specs/002-draft-ranking-week-0/contracts/projection-source.md`](specs/002-draft-ranking-week-0/contracts/projection-source.md)
  for the full contract.

**Coverage floors.** A team must be able to fill at least 80% of its six active slots from
projected players, and the league at least 95% of all 108. Below either, the run publishes
nothing, exits non-zero, and notifies — a ranking built from mostly-missing inputs is a
broken page, not a degraded one. The two floors catch different failures: one unrankable
team trips the first, while every team missing one slot trips only the second.

**When it is absent in-season**, week 1 publishes with a **provisional** badge and a note
saying a single week moves the numbers a long way. The ranking is still computed — by week 1
there are real results, and 153 category comparisons per team is not nothing — but the page
says plainly that it is thin.

**Before the draft**, the run publishes nothing, **exits zero, and sends no notification**.
An undrafted league is a normal state, not a failure. The reason is always logged, because
that log line is the only signal a deliberately silent outcome has.

## How it works

```
1. resolve target week; detect archived gaps                  (FR-037)
2. acquire correction window: re-fetch last 3 weeks           (FR-045)
3. acquire gap weeks                                          (FR-038)
4. archive — new entry for changed weeks, first entry for gaps (FR-046)
5. for each gap week, ascending: rank → report → article → render → buffer
6. current week: rank over corrected history → … → buffer
7. render index                                               (FR-040)
8. diff buffer against published; if changed, ONE atomic push (FR-042)
9. notify: weeks backfilled, corrections found, articles failed
```

Steps 2–3 must complete before any ranking is computed: a correction to week 5 changes
the recency-weighted history that week 6's ranking is built from.

### Design properties worth knowing

- **The ranking never leaves the archive.** `PublishableReport` has no field that can
  hold a power score, so the page shows rank and movement and nothing else derived from
  the computation. Insights like schedule luck reach the page as prose, never figures.
- **The article is an acquisition step.** A language model is not reproducible, so its
  output is archived like fetched data and replayed from there. Rendering stays
  deterministic; regeneration never calls a model.
- **A week can hold several archive entries.** Corrections append `entry-002` rather
  than overwriting `entry-001`, and each published page records which entry it used — so
  a corrected week feeds future rankings while its published page stays as published.
- **An article failure degrades one page, not the run.** A rankings-only page is defined
  as complete. The page gives no sign the article is missing, which makes the
  notification channel the only signal — a failed notification is therefore treated as a
  failed run.

## Project documents

| Document | Purpose |
|---|---|
| [`.specify/memory/constitution.md`](.specify/memory/constitution.md) | Governance: determinism, archiving, accessibility, secrets |
| [`docs/rankings-algorithm-v1.md`](docs/rankings-algorithm-v1.md) | The all-play algorithm and why it beats win-loss record |
| [`specs/001-power-ranking-article/`](specs/001-power-ranking-article/) | Spec, plan, research, data model, contracts, tasks |
| [`docs/design-philosophy.md`](docs/design-philosophy.md) | Visual style: newspaper meets nutrition label, with project amendments |
| [`specs/003-newspaper-style-alignment/`](specs/003-newspaper-style-alignment/) | Spec, plan, research, data model, contracts, tasks |

## Development

```bash
uv run pytest                                        # full suite
uv run ruff check src/ tests/                        # lint
uv run ccsv-rumble dry-run --from-archive --week 4   # pre-merge gate
```

Changing a ranking constant in `config.py` means bumping `ALGORITHM_VERSION` and
attaching a before/after rank comparison on archived weeks to the PR. Replay the
affected weeks under both sets of constants and diff the result.
