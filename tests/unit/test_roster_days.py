"""Spec 007 research R3: which daily files a week's pairs come from."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from ccsv_rumble.fetch.roster_days import load_week, week_files
from ccsv_rumble.fetch.rosters import RosterError
from tests.conftest import day_roster_rows, write_day_rosters

START, END = date(2026, 11, 9), date(2026, 11, 15)


def _touch(directory: Path, *days: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for day in days:
        (directory / f"{day}.csv").write_text("", encoding="utf-8")


def _days(directory: Path) -> list[str]:
    return [d.isoformat() for d, _ in week_files(directory, START, END)]


def test_the_first_pair_bridges_from_the_previous_week(tmp_path: Path) -> None:
    _touch(tmp_path, "2026-11-03", "2026-11-08", "2026-11-12", "2026-11-15", "2026-11-16")
    assert _days(tmp_path) == ["2026-11-08", "2026-11-12", "2026-11-15"]


def test_a_gap_is_one_pair(tmp_path: Path) -> None:
    _touch(tmp_path, "2026-11-08", "2026-11-15")
    assert _days(tmp_path) == ["2026-11-08", "2026-11-15"]


def test_no_file_in_the_week_or_no_directory_means_no_pairs(tmp_path: Path) -> None:
    _touch(tmp_path, "2026-11-08", "2026-11-16", "notes.csv")
    assert _days(tmp_path) == []
    assert _days(tmp_path / "absent") == []


def test_a_file_missing_a_team_is_defective_and_named(tmp_path: Path) -> None:
    write_day_rosters(tmp_path, "2026-11-08", day_roster_rows())
    write_day_rosters(tmp_path, "2026-11-15", day_roster_rows(teams=17))
    with pytest.raises(RosterError, match=r"2026-11-15\.csv has 17 teams"):
        load_week(tmp_path, START, END)
