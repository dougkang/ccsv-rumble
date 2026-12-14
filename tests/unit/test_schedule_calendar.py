"""The league's real week shape: a short Tue-Sun week 1, then Mon-Sun weeks.

The old formula counted seven-day weeks from opening day, putting every boundary
on a Monday. The Tuesday cron landed on the right week only by coincidence; a
Monday run targeted week 0 the day after week 1 ended (research R10).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from ccsv_rumble.archive.store import ArchiveStore
from ccsv_rumble.schedule import build_plan, week_for_date, week_range

SEASON = "2026-27"
SEASON_START = date(2026, 10, 20)  # a Tuesday


@pytest.mark.parametrize("day", range(20, 26))
def test_week_one_runs_tuesday_through_sunday(day: int) -> None:
    assert week_for_date(SEASON_START, date(2026, 10, day)) == 1


@pytest.mark.parametrize("offset", range(7))
def test_week_two_runs_monday_through_sunday(offset: int) -> None:
    assert week_for_date(SEASON_START, date(2026, 10, 26) + timedelta(days=offset)) == 2


def test_week_three_starts_on_the_following_monday() -> None:
    assert week_for_date(SEASON_START, date(2026, 11, 2)) == 3


def test_before_opening_day_is_week_zero() -> None:
    assert week_for_date(SEASON_START, date(2026, 10, 19)) == 0


def test_week_range_is_the_inverse() -> None:
    assert week_range(SEASON_START, 1) == (date(2026, 10, 20), date(2026, 10, 25))
    assert week_range(SEASON_START, 2) == (date(2026, 10, 26), date(2026, 11, 1))
    for week in range(1, 25):
        start, end = week_range(SEASON_START, week)
        assert week_for_date(SEASON_START, start) == week
        assert week_for_date(SEASON_START, end) == week
        assert end.weekday() == 6  # every week ends on a Sunday


def test_season_starting_on_a_monday_has_a_full_week_one() -> None:
    monday = date(2026, 10, 19)
    assert week_range(monday, 1) == (monday, date(2026, 10, 25))


def test_monday_after_week_one_targets_week_one(tmp_path: Path) -> None:
    """The bug: 2026-10-26 used to plan week 0."""
    plan = build_plan(
        ArchiveStore(tmp_path / "archive"),
        SEASON,
        SEASON_START,
        # 09:00 PT on Monday 2026-10-26.
        clock=datetime(2026, 10, 26, 16, 0, tzinfo=UTC),
    )
    assert plan.current_week == 1


# --- Weeks Yahoo stretches over two Monday-Sunday spans ------------------------

LONG = {7: 2}


def test_long_week_covers_both_spans() -> None:
    assert week_range(SEASON_START, 7, LONG) == (date(2026, 11, 30), date(2026, 12, 13))
    for offset in range(14):
        assert week_for_date(SEASON_START, date(2026, 11, 30) + timedelta(days=offset), LONG) == 7


def test_weeks_after_a_long_week_shift_back() -> None:
    assert week_range(SEASON_START, 6, LONG) == (date(2026, 11, 23), date(2026, 11, 29))
    assert week_range(SEASON_START, 8, LONG) == (date(2026, 12, 14), date(2026, 12, 20))
    assert week_for_date(SEASON_START, date(2026, 12, 14), LONG) == 8
    for week in range(1, 25):
        start, end = week_range(SEASON_START, week, LONG)
        assert week_for_date(SEASON_START, start, LONG) == week
        assert week_for_date(SEASON_START, end, LONG) == week
        assert end.weekday() == 6


def test_no_long_weeks_keeps_the_plain_calendar() -> None:
    assert week_range(SEASON_START, 8, {}) == (date(2026, 12, 7), date(2026, 12, 13))


def test_league_calendar_has_the_nba_cup_week() -> None:
    """The live 2026-27 table: week 7 ran Nov 30 - Dec 13."""
    assert week_range(SEASON_START, 7) == (date(2026, 11, 30), date(2026, 12, 13))


def test_monday_after_the_long_week_plans_it(tmp_path: Path) -> None:
    plan = build_plan(
        ArchiveStore(tmp_path / "archive"),
        SEASON,
        SEASON_START,
        clock=datetime(2026, 12, 14, 18, tzinfo=UTC),
    )
    assert plan.current_week == 7
