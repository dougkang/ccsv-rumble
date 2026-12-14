"""Slump events: a star's recent xlift form well below his usual level."""

from __future__ import annotations

import dataclasses
import json

import pytest

from ccsv_rumble import config
from ccsv_rumble.archive import serde
from ccsv_rumble.fetch import form
from ccsv_rumble.models import EventType, PlayerForm
from ccsv_rumble.rank.events import derive_events, slumps
from tests.conftest import make_snapshot


def _form(team: str, name: str, recent: float, usual: float, games: int = 5) -> PlayerForm:
    return PlayerForm(
        team_id=team,
        player_name=name,
        status="healthy",
        recent_value=recent,
        recent_games=games,
        usual_value=usual,
        usual_games=82,
    )


def _week(*players: PlayerForm):
    return dataclasses.replace(make_snapshot(3), player_form=players)


def _names(snapshot) -> list[str]:
    return [e.player_name for e in slumps(snapshot)]


def test_a_star_at_the_ratio_slumps_and_just_above_does_not() -> None:
    at = config.SLUMP_RATIO * 10
    assert _names(_week(_form("t.01", "Star", at, 10))) == ["Star"]
    assert _names(_week(_form("t.01", "Star", at + 0.01, 10))) == []


def test_only_a_teams_top_players_count_as_stars() -> None:
    team = [_form("t.01", f"P{i}", 9.0, 10.0 - i) for i in range(config.SLUMP_STAR_RANK)]
    bench = _form("t.01", "Bench", 0.1, 5.0)  # slumping, but not a star
    assert _names(_week(*team, bench)) == []


def test_too_few_recent_games_is_not_a_slump() -> None:
    few = _form("t.01", "Star", 1.0, 10.0, games=config.SLUMP_MIN_GAMES - 1)
    assert _names(_week(few)) == []


def test_a_player_with_no_usual_value_cannot_slump() -> None:
    assert _names(_week(_form("t.01", "Star", -3.0, 0.0))) == []


def test_the_event_cites_no_model_value() -> None:
    (event,) = slumps(_week(_form("t.01", "Star", 4.25, 9.75)))
    assert event.type is EventType.SLUMP
    assert event.team_ids == ("t.01",)
    assert "4.25" not in event.summary and "9.75" not in event.summary
    assert "last 5 games" in event.summary


def test_slumps_reach_the_week_events_with_stable_ids() -> None:
    week = _week(_form("t.01", "Star", 1.0, 10.0))
    first = [e for e in derive_events(week) if e.type is EventType.SLUMP]
    assert [e.event_id for e in first] == [
        e.event_id for e in derive_events(week) if e.type is EventType.SLUMP
    ]
    assert len(first) == 1


def test_form_file_parses_sorted_and_rejects_junk() -> None:
    text = json.dumps(
        {
            "players": [
                {"team_id": "t.02", "name": "B", "status": "Q", "recent_value": 1,
                 "recent_games": 5, "usual_value": 2, "usual_games": 82},
                {"team_id": "t.01", "name": "A", "status": "healthy", "recent_value": 3,
                 "recent_games": 5, "usual_value": 4, "usual_games": 82},
            ]
        }
    )
    parsed = form.parse(text, "test")
    assert [p.player_name for p in parsed] == ["A", "B"]
    with pytest.raises(form.FormError):
        form.parse('{"players": [{"team_id": "t.01"}]}', "test")


def test_player_form_round_trips_through_the_archive() -> None:
    week = _week(_form("t.01", "Star", 1.5, 10.0))
    again = serde.snapshot_from_dict(json.loads(serde.dumps(week)))
    assert again.player_form == week.player_form


def test_only_players_on_the_weeks_roster_count() -> None:
    """xlift files players under its current roster; a later move must not
    pin a slump on the team he has since left."""
    from tests.conftest import make_roster

    week = dataclasses.replace(
        make_snapshot(3),
        rosters={"t.01": tuple(make_roster("t.01", 3))},
        player_form=(
            _form("t.01", "Player t.01-00", 1.0, 10.0),
            _form("t.01", "Since Traded", 1.0, 12.0),
        ),
    )
    assert _names(week) == ["Player t.01-00"]


def test_names_match_across_accents_and_punctuation() -> None:
    from ccsv_rumble.models import PlayerSlot

    week = dataclasses.replace(
        make_snapshot(3),
        rosters={"t.01": (PlayerSlot(player_id="y1", name="Nikola Jokic", team_id="t.01"),
                          PlayerSlot(player_id="y2", name="Terrence Shannon Jr.", team_id="t.01"))},
        player_form=(
            _form("t.01", "Nikola Jokić", 1.0, 10.0),
            _form("t.01", "Terrence Shannon Jr", 1.0, 9.0),
        ),
    )
    assert _names(week) == ["Nikola Jokić", "Terrence Shannon Jr"]
