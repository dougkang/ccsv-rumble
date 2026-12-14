"""League data from the committed capture, `data/matchups/YYYY-MM-DD.csv`.

The Yahoo app is gated behind Yahoo's review, so weeks >= 1 are captured from the
maintainer's own browser and committed (specs/004, Decision). This module is how
the unattended run reads that commit. The contract is
specs/005-captured-league-provider/contracts/matchups-capture.md.

ONE THING NOT TO DO, because it is the obvious shortcut and it is wrong:
do not reshape these rows into a Yahoo scoreboard so `normalize.build_snapshot`
can parse them. The archive would then hold a payload Yahoo never sent, and a
parser bug would be diagnosed against invented data (Principle III). The rows
ARE the raw input; they are archived verbatim and normalized here.

Structured like `rosters.py`: pure parsing and validation first, then the I/O.
"""

from __future__ import annotations

import csv
import io
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .. import config
from ..models import (
    CategoryLine,
    Matchup,
    PlayerForm,
    Snapshot,
    Team,
    TeamId,
    Transaction,
    ValidationError,
)
from ..rank.allplay import compare_category
from ..rank.transactions import diff as diff_rosters
from . import form as form_source
from . import roster_days
from . import rosters as roster_source
from .provider import ProviderError, WeekNotCaptured

#: The counting columns, in contract order.
INT_COLUMNS: tuple[str, ...] = (
    "fgm", "fga", "ftm", "fta", "tpm", "pts", "reb", "ast", "stl", "blk", "to",
)
REQUIRED_COLUMNS: tuple[str, ...] = (
    "week", "matchup", "team_id", "team_name", "opponent_id",
    *INT_COLUMNS,
    "fg_pct_display", "ft_pct_display", "cat_wins",
    "captured_at", "week_start", "week_end",
)
#: Display columns backing each ratio category, for the checksum only.
_DISPLAY_COLUMNS: dict[str, str] = {"fg_pct": "fg_pct_display", "ft_pct": "ft_pct_display"}
_DISPLAY_PATTERN = re.compile(r"\d?\.\d+")

DEFAULT_PATH = "data/matchups"

log = logging.getLogger("ccsv_rumble")


@dataclass(frozen=True)
class CaptureRow:
    """One team's side of one matchup."""

    matchup: int
    team_id: TeamId
    team_name: str
    opponent_id: TeamId
    totals: CategoryLine
    #: Yahoo's rounded percentages. A checksum, never an input (R2).
    display: dict[str, str]
    #: Categories won, as the page shows it. May be fractional if the league
    #: counts a tie as half; the checksum accepts either convention.
    cat_wins: float


@dataclass(frozen=True)
class WeekCapture:
    """Every row the capture holds for one week, plus when it was taken."""

    week: int
    captured_at: datetime
    week_start: date
    week_end: date
    rows: tuple[CaptureRow, ...]
    #: The header plus this week's original lines, byte for byte (FR-014).
    raw_text: str


# --- Pure parsing and validation ----------------------------------------------


def _int(row: dict[str, str], column: str, team_id: str) -> int:
    value = (row.get(column) or "").strip()
    if not re.fullmatch(r"\d+", value):
        raise ProviderError(
            f"team {team_id}: column `{column}` is {value!r}, not a whole number. "
            "A column was probably misread; recapture the week."
        )
    return int(value)


def _parse_row(row: dict[str, str]) -> CaptureRow:
    team_id = (row.get("team_id") or "").strip()
    counts = {column: _int(row, column, team_id) for column in INT_COLUMNS}
    try:
        totals = CategoryLine(**counts)
    except ValidationError as exc:
        raise ProviderError(f"team {team_id}: {exc}") from exc
    return CaptureRow(
        matchup=_int(row, "matchup", team_id),
        team_id=team_id,
        team_name=(row.get("team_name") or "").strip(),
        opponent_id=(row.get("opponent_id") or "").strip(),
        totals=totals,
        display={cat: (row.get(col) or "").strip() for cat, col in _DISPLAY_COLUMNS.items()},
        cat_wins=_wins(row, team_id),
    )


def _wins(row: dict[str, str], team_id: str) -> float:
    value = (row.get("cat_wins") or "").strip()
    if not re.fullmatch(r"\d+(\.5)?", value):
        raise ProviderError(
            f"team {team_id}: column `cat_wins` is {value!r}, not a category count"
        )
    return float(value)


def _one_value(rows: list[dict[str, str]], column: str, week: int) -> str:
    values = {(row.get(column) or "").strip() for row in rows}
    if values == {""}:
        raise ProviderError(
            f"week {week} has no `{column}`. Rows written before the capture "
            "recorded it cannot be trusted as final; recapture the week."
        )
    if len(values) != 1:
        raise ProviderError(
            f"week {week} rows disagree on `{column}`: {sorted(values)}. "
            "One capture writes one value per week; recapture the week."
        )
    return values.pop()


def _week_metadata(rows: list[dict[str, str]], week: int) -> tuple[datetime, date, date]:
    raw_at = _one_value(rows, "captured_at", week)
    raw_start = _one_value(rows, "week_start", week)
    raw_end = _one_value(rows, "week_end", week)
    try:
        captured_at = datetime.fromisoformat(raw_at)
        start, end = date.fromisoformat(raw_start), date.fromisoformat(raw_end)
    except ValueError as exc:
        raise ProviderError(f"week {week} metadata is malformed: {exc}") from exc
    if captured_at.tzinfo is None:
        # A naive time cannot be compared to the league's week end: the same
        # string is before midnight in one zone and after it in another.
        raise ProviderError(f"week {week} `captured_at` {raw_at!r} has no UTC offset")
    return captured_at, start, end


def _check_coverage(
    rows: tuple[CaptureRow, ...], week: int, teams: int, team_ids: set[TeamId]
) -> None:
    seen: dict[str, int] = {}
    for row in rows:
        seen[row.team_id] = seen.get(row.team_id, 0) + 1
    twice = sorted(t for t, n in seen.items() if n > 1)
    if twice:
        raise ProviderError(f"week {week} lists {twice} more than once")
    if len(rows) != teams:
        absent = sorted(team_ids - set(seen))
        raise ProviderError(
            f"week {week} has {len(rows)} teams, expected {teams}"
            + (f"; missing {absent}" if absent else "")
            + ". All-play needs the full grid, so a partial week cannot be ranked."
        )
    by_id = {row.team_id: row for row in rows}
    for row in rows:
        other = by_id.get(row.opponent_id)
        if other is None or other.opponent_id != row.team_id or other.matchup != row.matchup:
            raise ProviderError(
                f"week {week}: {row.team_id} lists opponent {row.opponent_id}, "
                "who does not list it back in the same matchup"
            )
    matchups = {row.matchup for row in rows}
    if len(matchups) != teams // 2:
        raise ProviderError(
            f"week {week} has {len(matchups)} matchups, expected {teams // 2}"
        )


def wins_and_ties(a: CaptureRow, b: CaptureRow, *, displayed: bool) -> tuple[int, int]:
    """Categories `a` takes outright from `b`, and categories tied.

    With `displayed`, the ratio categories compare Yahoo's rounded percentages
    instead of made/attempted, falling back to the exact comparison when a
    display value is absent (zero attempts shows "-").
    """
    wins = ties = 0
    for category in config.CATEGORIES:
        shown_a = a.display.get(category, "")
        shown_b = b.display.get(category, "")
        if (
            displayed
            and category in config.RATIO_CATEGORIES
            and _DISPLAY_PATTERN.fullmatch(shown_a)
            and _DISPLAY_PATTERN.fullmatch(shown_b)
        ):
            score = 1.0 if float(shown_a) > float(shown_b) else (
                0.5 if float(shown_a) == float(shown_b) else 0.0
            )
        else:
            score = compare_category(a.totals, b.totals, category)
        wins += score == 1.0
        ties += score == 0.5
    return wins, ties


def acceptable_win_counts(a: CaptureRow, b: CaptureRow) -> set[float]:
    """Every count the page could show for `a` from correctly read totals.

    Two unknowns, so four candidates. Yahoo may compare percentages at display
    precision, which makes .4412 vs .4408 a tie (R2); and it may count a tie as
    half a category or as none. Week 1 settles neither. A misread column still
    moves the true count off every candidate.
    """
    counts: set[float] = set()
    for displayed in (False, True):
        wins, ties = wins_and_ties(a, b, displayed=displayed)
        counts |= {float(wins), wins + ties / 2}
    return counts


def _check_category_wins(rows: tuple[CaptureRow, ...], week: int) -> None:
    """FR-008: the checksum that catches a misread column."""
    by_id = {row.team_id: row for row in rows}
    for row in rows:
        other = by_id[row.opponent_id]
        if row.cat_wins not in acceptable_win_counts(row, other):
            exact, _ = wins_and_ties(row, other, displayed=False)
            raise ProviderError(
                f"week {week}: {row.team_id} vs {other.team_id} records "
                f"{row.cat_wins:g} category wins for {row.team_id}, but the captured "
                f"totals give {exact}. A column was probably misread; recapture."
            )


def load_week(
    text: str,
    *,
    week: int,
    team_ids: set[TeamId],
    tz: str,
    calendar: Callable[[int], tuple[date, date]],
    teams: int = config.TEAM_COUNT,
    source: str = DEFAULT_PATH,
    allow_in_progress: bool = False,
) -> WeekCapture:
    """Parse and validate one week. Pure: the text, rosters and calendar are inputs.

    Checks run cheapest and most specific first, so the first failure names the
    real defect (data-model.md, Validation order).
    """
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise ProviderError(f"{source} is empty")
    reader = csv.DictReader(io.StringIO("\n".join(lines) + "\n"))
    missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise ProviderError(
            f"{source} is missing columns {missing}. Captures written before "
            "captured_at/week_start/week_end were recorded cannot be trusted as "
            "final; recapture with tools/chrome_capture.py."
        )
    all_rows = list(reader)
    if len(all_rows) != len(lines) - 1:
        raise ProviderError(f"{source} has a row spanning several lines; recapture")

    picked = [
        (line, row)
        for line, row in zip(lines[1:], all_rows, strict=True)
        if (row.get("week") or "").strip() == str(week)
    ]
    if not picked:
        raise WeekNotCaptured(week, source)
    raw_rows = [row for _, row in picked]

    rows = tuple(_parse_row(row) for row in raw_rows)
    captured_at, start, end = _week_metadata(raw_rows, week)
    _check_coverage(rows, week, teams, team_ids)
    unknown = sorted({row.team_id for row in rows} - team_ids)
    if unknown:
        raise ProviderError(
            f"week {week} has team ids {unknown} that are not in the roster "
            "capture. Recapture rosters and matchups together "
            "(`chrome_capture.py dailies`)."
        )
    _check_category_wins(rows, week)

    expected = calendar(week)
    if (start, end) != expected:
        raise ProviderError(
            f"week {week} is {start}..{end} in the capture but "
            f"{expected[0]}..{expected[1]} in the league calendar "
            "(schedule.week_range). If Yahoo stretched this week over more than "
            "one Monday-Sunday span, add it to config.LONG_WEEKS."
        )
    local = captured_at.astimezone(ZoneInfo(tz))
    if local.date() <= end and allow_in_progress:
        # `--force`, for one named week. Every other check above still applied.
        log.warning(
            "week %s captured %s, before it ended (%s): ranking it IN PROGRESS "
            "because --force was given",
            week, local.isoformat(timespec="minutes"), end,
        )
    elif local.date() <= end:
        raise ProviderError(
            f"week {week} was captured {local.isoformat(timespec='minutes')}, "
            f"before it ended ({end}). Games may still have been in progress; "
            f"recapture after {end}."
        )

    return WeekCapture(
        week=week,
        captured_at=captured_at,
        week_start=start,
        week_end=end,
        rows=rows,
        raw_text="\n".join([lines[0], *(line for line, _ in picked)]) + "\n",
    )


def _week_transactions(
    week: int, days: list[roster_days.DayRoster]
) -> tuple[Transaction, ...] | None:
    """Diff each consecutive pair of the week's daily files (spec 007).

    None, not empty, when there is nothing to diff: "no files" must not be
    mistaken for "no moves" (see `build_capture_snapshot`).
    """
    if len(days) < 2:
        log.info("week %s transactions: no daily roster pairs", week)
        return None
    found: list[Transaction] = []
    for before, after in zip(days, days[1:], strict=False):
        found += diff_rosters(
            before.capture.rosters, after.capture.rosters, before.day, after.day
        )
    counts = {kind: 0 for kind in ("add", "drop", "move", "trade", "il", "out")}
    for txn in found:
        counts[txn.type.value] += 1
    log.info(
        "week %s transactions: pairs [%s], detected %s (%s)",
        week,
        ", ".join(f"{a.day}->{b.day}" for a, b in zip(days, days[1:], strict=False)),
        len(found),
        ", ".join(f"{k} {v}" for k, v in counts.items()),
    )
    return tuple(found)


def build_capture_snapshot(
    capture: WeekCapture,
    *,
    roster_capture: roster_source.RosterCapture,
    existing: Snapshot | None,
    entry_id: str,
    acquired_at: datetime,
    season: str,
    supersedes: str | None,
    transactions: tuple[Transaction, ...] | None = None,
    player_form: tuple[PlayerForm, ...] | None = None,
) -> Snapshot:
    """WeekCapture -> Snapshot, the same shape `normalize.build_snapshot` builds.

    Rosters come from the archive when the week is already archived, and from
    the roster capture otherwise (R5). `rosters.csv` is the league as of capture
    time: attaching it to a past week would rewrite that week's history, and
    `archive/diff` would then archive every waiver move as a stat correction.
    """
    rows = sorted(capture.rows, key=lambda r: r.team_id)
    teams = tuple(
        Team(
            team_id=row.team_id,
            name=row.team_name or row.team_id,
            manager_display_name=roster_capture.managers.get(row.team_id, ""),
        )
        for row in rows
    )
    pairs = {tuple(sorted((row.team_id, row.opponent_id))) for row in rows}
    return Snapshot(
        entry_id=entry_id,
        acquired_at=acquired_at,
        season=season,
        week=capture.week,
        week_start=capture.week_start,
        week_end=capture.week_end,
        teams=teams,
        category_totals={row.team_id: row.totals for row in rows},
        matchups=tuple(
            Matchup(week=capture.week, home_team_id=home, away_team_id=away)
            for home, away in sorted(pairs)
        ),
        rosters=dict(existing.rosters) if existing is not None else roster_capture.rosters,
        # None means no daily roster files were available for the week. Keep
        # what the archive already holds rather than recording that every move
        # was undone, which `archive/diff` would archive as a correction.
        transactions=(
            transactions
            if transactions is not None
            else existing.transactions if existing is not None else ()
        ),
        # Same rule for form: no file for the week keeps what is archived.
        player_form=(
            player_form
            if player_form is not None
            else existing.player_form if existing is not None else ()
        ),
        stat_category_map={},
        supersedes=supersedes,
        raw_source="matchups.csv",
    )


def _snapshot_time(text: str, week: int, tz: str) -> tuple[datetime, bool] | None:
    """When this snapshot captured `week`, and whether the week had ended by then.

    None when the snapshot has no rows for the week. Metadata that will not
    parse sorts first and counts as not final, so a well-formed snapshot always
    wins; if it is the only one, `load_week` reports exactly what is wrong.
    """
    rows = [
        row
        for row in csv.DictReader(io.StringIO(text))
        if (row.get("week") or "").strip() == str(week)
    ]
    if not rows:
        return None
    try:
        at = datetime.fromisoformat((rows[0].get("captured_at") or "").strip())
        end = date.fromisoformat((rows[0].get("week_end") or "").strip())
        if at.tzinfo is None:
            raise ValueError("naive")
    except ValueError:
        return datetime.min.replace(tzinfo=ZoneInfo("UTC")), False
    return at, at.astimezone(ZoneInfo(tz)).date() > end


def pick_snapshot(
    snapshots: list[tuple[str, str]], week: int, tz: str
) -> tuple[str, str] | None:
    """The snapshot to rank `week` from: (source, text), or None if none has it.

    The latest one taken after the week ended. Mid-week snapshots are kept for
    other tools (a player impact tool reads the daily deltas) but are never
    ranked; when only those exist, the latest is returned so `load_week` refuses
    it with "captured before it ended", which names the fix.
    """
    timed = []
    for source, text in snapshots:
        found = _snapshot_time(text, week, tz)
        if found is not None:
            at, final = found
            timed.append((final, at, source, text))
    if not timed:
        return None
    _, _, source, text = max(timed, key=lambda t: (t[0], t[1], t[2]))
    return source, text


# --- I/O ----------------------------------------------------------------------


class CapturedProvider:
    """`LeagueDataProvider` over the committed capture. No network, no credentials.

    `matchups_path` is the snapshot directory, one file per capture day. A
    single file is accepted too, as the only snapshot.
    """

    def __init__(
        self,
        matchups_path: Path,
        rosters_path: Path,
        *,
        season_start: date,
        tz: str = config.LEAGUE_TIMEZONE,
        allow_in_progress: bool = False,
        rosters_dir: Path | None = None,
        form_dir: Path | None = None,
    ) -> None:
        self.matchups_path = matchups_path
        self.form_dir = form_dir
        self.rosters_path = rosters_path
        self.rosters_dir = rosters_dir
        self.season_start = season_start
        self.tz = tz
        self.allow_in_progress = allow_in_progress
        self._rosters: roster_source.RosterCapture | None = None

    def _roster_capture(self) -> roster_source.RosterCapture:
        if self._rosters is None:
            if not self.rosters_path.is_file():
                raise ProviderError(
                    f"{self.rosters_path} not found. Weeks >= 1 need the roster "
                    "capture for team ids and managers; capture both with "
                    "`chrome_capture.py dailies`."
                )
            self._rosters = roster_source.load(self.rosters_path)
        return self._rosters

    def _snapshots(self) -> list[tuple[str, str]]:
        path = self.matchups_path
        files = sorted(path.glob("*.csv")) if path.is_dir() else [path] if path.is_file() else []
        return [(str(f), f.read_text(encoding="utf-8")) for f in files]

    def captured_weeks(self) -> list[int]:
        """Weeks with at least one row in any snapshot, for the run log (FR-004)."""
        weeks: set[str] = set()
        for _, text in self._snapshots():
            weeks |= {(row.get("week") or "").strip() for row in csv.DictReader(io.StringIO(text))}
        return sorted(int(w) for w in weeks if w.isdigit())

    def fetch_stat_category_map(self, season: str) -> dict[str, str]:
        # The capture is keyed by canonical names already; there are no stat ids.
        return {}

    def fetch_week(self, season: str, week: int) -> dict[str, Any]:
        from ..schedule import week_range

        picked = pick_snapshot(self._snapshots(), week, self.tz)
        if picked is None:
            raise WeekNotCaptured(week, str(self.matchups_path))
        source, text = picked
        rosters = self._roster_capture()
        capture = load_week(
            text,
            week=week,
            team_ids=set(rosters.rosters) | set(rosters.team_names),
            tz=self.tz,
            calendar=lambda w: week_range(self.season_start, w),
            source=source,
            allow_in_progress=self.allow_in_progress,
        )
        log.info("week %s from snapshot %s", week, source)
        days = (
            roster_days.load_week(self.rosters_dir, capture.week_start, capture.week_end)
            if self.rosters_dir is not None
            else []
        )
        try:
            form = form_source.load_week(self.form_dir, capture.week_end)
        except form_source.FormError as exc:
            raise ProviderError(f"{exc}; recapture it with `tools/capture_form.py`") from exc
        if form is None:
            log.info("week %s form: no xlift form file for %s", week, capture.week_end)
        return {
            "capture": capture,
            "rosters": rosters,
            "text": capture.raw_text,
            "transactions": _week_transactions(week, days),
            "roster_days": {day.file_name: day.raw_text for day in days},
            "player_form": form[0] if form else None,
            "form_text": form[1] if form else None,
        }

    def fetch_rosters(self, season: str, week: int) -> dict[str, Any]:
        return {}

    def fetch_transactions(self, season: str, week: int) -> dict[str, Any]:
        return {}
