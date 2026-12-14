"""Spec 007 end to end: daily roster files -> archived transactions -> events.

Week 1 runs Oct 20-25. Its pair bridges from Oct 19, the last file before it.
The fixture rosters and projections cover players `nba.p.t.NN.00`-`09`.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from ccsv_rumble import cli
from ccsv_rumble.archive import serde
from ccsv_rumble.archive.store import ArchiveStore
from ccsv_rumble.models import EventType
from ccsv_rumble.rank.events import significant
from ccsv_rumble.rank.projected import player_values
from tests.conftest import (
    MATCHUPS_WEEK1,
    day_roster_rows,
    write_day_rosters,
    write_rosters_csv,
)
from tests.integration.test_capture_no_credentials import offline  # noqa: F401

PROJECTIONS = "tests/fixtures/projections-valid.csv"
SEASON = "2026-27"
BEFORE, AFTER = "2026-10-19", "2026-10-25"


def _week_one_moves() -> list[dict[str, str]]:
    rows = day_roster_rows(size=10)
    by_id = {r["player_id"]: r for r in rows}
    by_id["nba.p.t.01.00"]["team_id"] = "t.02"  # trade, with ...
    by_id["nba.p.t.02.00"]["team_id"] = "t.01"  # ... this one
    by_id["nba.p.t.03.01"]["team_id"] = "t.04"  # one-way move
    by_id["nba.p.t.07.00"]["status"] = "IL"
    rows = [r for r in rows if r["player_id"] != "nba.p.t.05.09"]  # drop
    rows.append({**rows[0], "team_id": "t.06", "player_id": "nba.p.new.1", "name": "New Guy"})
    return rows


def _run(tmp_path: Path, *, days: bool = True) -> int:
    tmp_path.mkdir(parents=True, exist_ok=True)
    rosters = tmp_path / "rosters.csv"
    if not rosters.exists():
        write_rosters_csv(rosters)
    if days:
        write_day_rosters(tmp_path / "rosters", BEFORE, day_roster_rows(size=10))
        write_day_rosters(tmp_path / "rosters", AFTER, _week_one_moves())
    return cli.main(
        [
            "dry-run", "--week", "1", "--no-article",
            "--matchups", str(MATCHUPS_WEEK1),
            "--rosters", str(rosters),
            "--projections", PROJECTIONS,
            "--archive", str(tmp_path / "archive"),
            "--out", str(tmp_path / "site"),
        ]
    )


def _entry(tmp_path: Path, entry: str = "entry-001") -> Path:
    return tmp_path / "archive" / SEASON / "week-01" / entry


def _event_ids(tmp_path: Path, entry: str = "entry-001") -> list[str]:
    internal = json.loads((_entry(tmp_path, entry) / "internal.json").read_text())
    return [e["event_id"] for e in internal["events"]]


def test_moves_are_detected_archived_and_filtered(tmp_path: Path, offline, caplog) -> None:
    caplog.set_level(logging.INFO, logger="ccsv_rumble")
    assert _run(tmp_path) == cli.EXIT_OK

    entry = _entry(tmp_path)
    for day in (BEFORE, AFTER):
        archived = (entry / "raw-rosters" / f"{day}.csv").read_text(encoding="utf-8")
        assert archived == (tmp_path / "rosters" / f"{day}.csv").read_text(encoding="utf-8")

    snapshot = serde.snapshot_from_dict(json.loads((entry / "snapshot.json").read_text()))
    found = sorted((t.type.value, t.player_id) for t in snapshot.transactions)
    assert found == [
        ("add", "nba.p.new.1"),
        ("drop", "nba.p.t.05.09"),
        ("il", "nba.p.t.07.00"),
        ("move", "nba.p.t.03.01"),
        ("trade", "nba.p.t.01.00"),
        ("trade", "nba.p.t.02.00"),
    ]

    projections = ArchiveStore(tmp_path / "archive").read_projections(SEASON, 1, "entry-001")
    values = player_values(projections)
    internal = json.loads((entry / "internal.json").read_text())
    kept = {e["event_id"].split("-")[2] + ":" + (e["player_name"] or "") for e in internal["events"]}
    expected = {
        f"{t.type.value}:{t.player_name}" for t in snapshot.transactions if significant(t, values)
    }
    assert kept == expected
    assert "trade:Player t.01-00" in kept and "trade:Player t.02-00" in kept
    assert "add:New Guy" not in kept, "an unprojected pickup is never significant"
    assert not [e for e in internal["events"] if e["type"] == "injury_status"]

    assert f"pairs [{BEFORE}->{AFTER}]" in caplog.text
    assert "detected 6" in caplog.text


def test_event_ids_are_stable_across_runs(tmp_path: Path, offline) -> None:
    assert _run(tmp_path / "a") == cli.EXIT_OK
    assert _run(tmp_path / "b") == cli.EXIT_OK
    assert _event_ids(tmp_path / "a") == _event_ids(tmp_path / "b")


def test_a_defective_day_file_fails_the_run_and_names_it(tmp_path: Path, offline, caplog) -> None:
    write_day_rosters(tmp_path / "rosters", BEFORE, day_roster_rows(size=10))
    write_day_rosters(tmp_path / "rosters", AFTER, day_roster_rows(teams=17, size=10))
    assert _run(tmp_path, days=False) == cli.EXIT_ACQUIRE
    assert f"{AFTER}.csv has 17 teams" in caplog.text


def test_replay_never_reads_the_daily_files(tmp_path: Path, offline) -> None:
    assert _run(tmp_path) == cli.EXIT_OK
    published = (tmp_path / "site" / "week-01.html").read_text(encoding="utf-8")
    generated_at = published.split('Updated ', 1)[1].split("<", 1)[0]
    for path in (tmp_path / "rosters").iterdir():
        path.unlink()
    (tmp_path / "rosters").rmdir()

    code = cli.main(
        [
            "replay", "--week", "1", "--archive", str(tmp_path / "archive"),
            "--out", str(tmp_path / "replay"), "--generated-at", generated_at,
        ]
    )

    assert code == cli.EXIT_OK
    assert (tmp_path / "replay" / "week-01.html").read_text(encoding="utf-8") == published


def test_a_changed_day_file_is_archived_as_a_correction(tmp_path: Path, offline) -> None:
    assert _run(tmp_path) == cli.EXIT_OK
    first = (_entry(tmp_path) / "snapshot.json").read_text()
    rows = _week_one_moves()
    next(r for r in rows if r["player_id"] == "nba.p.t.08.00")["status"] = "IL"
    write_day_rosters(tmp_path / "rosters", AFTER, rows)

    assert _run(tmp_path, days=False) == cli.EXIT_OK

    assert (_entry(tmp_path) / "snapshot.json").read_text() == first
    second = serde.snapshot_from_dict(
        json.loads((_entry(tmp_path, "entry-002") / "snapshot.json").read_text())
    )
    assert ("il", "nba.p.t.08.00") in {(t.type.value, t.player_id) for t in second.transactions}


def test_missing_daily_files_keep_what_the_archive_holds(tmp_path: Path, offline) -> None:
    assert _run(tmp_path) == cli.EXIT_OK
    for path in (tmp_path / "rosters").iterdir():
        path.unlink()

    assert _run(tmp_path, days=False) == cli.EXIT_OK

    assert not _entry(tmp_path, "entry-002").exists(), "no files is not 'every move undone'"


def test_a_week_with_no_daily_files_has_no_transaction_events(tmp_path: Path, offline) -> None:
    assert _run(tmp_path, days=False) == cli.EXIT_OK
    internal = json.loads((_entry(tmp_path) / "internal.json").read_text())
    roster_kinds = {k.value for k in (EventType.ADD, EventType.DROP, EventType.MOVE,
                                      EventType.TRADE, EventType.IL, EventType.OUT)}
    assert not [e for e in internal["events"] if e["type"] in roster_kinds | {"injury_status"}]
    assert not (_entry(tmp_path) / "raw-rosters").exists()


def test_form_file_is_archived_and_becomes_slump_events(tmp_path: Path, offline) -> None:
    """The week's xlift form file is read beside --rosters, archived verbatim,
    and a slumping star reaches the week's events."""
    form_dir = tmp_path / "form"
    form_dir.mkdir(parents=True)
    payload = {
        "week": 1,
        "as_of": AFTER,
        "players": [
            {"team_id": "t.01", "name": "Player t.01-00", "status": "healthy",
             "recent_value": 2.0, "recent_games": 5, "usual_value": 10.0, "usual_games": 82},
            {"team_id": "t.02", "name": "Player t.02-00", "status": "healthy",
             "recent_value": 9.0, "recent_games": 5, "usual_value": 10.0, "usual_games": 82},
            # xlift still files him under t.03, but the week's roster does not.
            {"team_id": "t.03", "name": "Since Traded", "status": "healthy",
             "recent_value": 1.0, "recent_games": 5, "usual_value": 10.0, "usual_games": 82},
        ],
    }
    (form_dir / f"{AFTER}.json").write_text(json.dumps(payload), encoding="utf-8")
    assert _run(tmp_path, days=False) == cli.EXIT_OK

    entry = _entry(tmp_path)
    assert (entry / "raw-form.json").read_text(encoding="utf-8") == (
        form_dir / f"{AFTER}.json"
    ).read_text(encoding="utf-8")
    internal = json.loads((entry / "internal.json").read_text())
    slumped = [e["player_name"] for e in internal["events"] if e["type"] == "slump"]
    assert slumped == ["Player t.01-00"]
