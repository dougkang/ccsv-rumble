"""The daily roster files a week's transactions are diffed from (spec 007).

`chrome_capture.py dailies` writes `data/rosters/YYYY-MM-DD.csv` each capture
day. A week's changes are every consecutive pair of files whose LATER file falls
inside the week, so each change belongs to exactly one week and none is lost at
a boundary (research R3). The first pair bridges from the last file before the
week. Days with no file are simply absent: a change is dated by the two files
that bracket it, never by a guessed day.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .. import config
from .rosters import RosterCapture, RosterError, parse_rows

_DAY_FILE = re.compile(r"(\d{4}-\d{2}-\d{2})\.csv")


@dataclass(frozen=True)
class DayRoster:
    day: date
    capture: RosterCapture
    #: The file verbatim, archived under `raw-rosters/` (Principle III).
    raw_text: str

    @property
    def file_name(self) -> str:
        return f"{self.day.isoformat()}.csv"


def _dated_files(directory: Path) -> list[tuple[date, Path]]:
    if not directory.is_dir():
        return []
    files = []
    for path in directory.iterdir():
        match = _DAY_FILE.fullmatch(path.name)
        if match:
            files.append((date.fromisoformat(match.group(1)), path))
    return sorted(files)


def week_files(directory: Path, week_start: date, week_end: date) -> list[tuple[date, Path]]:
    """The files the week's pairs need, oldest first; empty when there are none.

    Pure in the dates: a file outside the range is included only as the bridge
    from the previous week.
    """
    files = _dated_files(directory)
    inside = [i for i, (day, _) in enumerate(files) if week_start <= day <= week_end]
    if not inside:
        return []
    first = max(inside[0] - 1, 0)
    return files[first : inside[-1] + 1]


def parse_day(text: str, day: date, source: str) -> DayRoster:
    """One file -> rosters. Every team must be present (research R7).

    `rosters.load` deliberately accepts short rosters, because a short roster
    is how PRE_DRAFT is detected. A daily file missing a TEAM is different: the
    diff would report that team's whole roster as dropped.
    """
    rows = [
        {(k or "").strip().lower(): v for k, v in row.items()}
        for row in csv.DictReader(io.StringIO(text))
    ]
    try:
        capture = parse_rows(rows)
    except RosterError as exc:
        raise RosterError(f"{source}: {exc}") from exc
    if len(capture.rosters) != config.TEAM_COUNT:
        raise RosterError(
            f"{source} has {len(capture.rosters)} teams, not {config.TEAM_COUNT}; "
            "recapture it with `chrome_capture.py dailies`."
        )
    return DayRoster(day=day, capture=capture, raw_text=text)


def load_week(directory: Path, week_start: date, week_end: date) -> list[DayRoster]:
    """Read and validate the week's files. The only filesystem access here."""
    return [
        parse_day(path.read_text(encoding="utf-8"), day, str(path))
        for day, path in week_files(directory, week_start, week_end)
    ]
