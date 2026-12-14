"""Transactions from daily roster diffs survive the archive (spec 007)."""

from __future__ import annotations

from datetime import date

from ccsv_rumble.archive import serde
from ccsv_rumble.models import EventType, Transaction
from tests.conftest import make_snapshot


def test_a_populated_transaction_round_trips() -> None:
    txn = Transaction(
        transaction_id="move:nba.p.1:2026-11-08:2026-11-15",
        type=EventType.MOVE,
        occurred_on=date(2026, 11, 15),
        team_ids=("t.01", "t.07"),
        player_name="Nolan Traore",
        player_id="nba.p.1",
        from_day=date(2026, 11, 8),
        to_day=date(2026, 11, 15),
        from_team="t.07",
        to_team="t.01",
        team_context={"t.01": ("nba.p.1", "nba.p.2"), "t.07": ("nba.p.1",)},
    )
    snapshot = make_snapshot(1)
    snapshot = type(snapshot)(**{**snapshot.__dict__, "transactions": (txn,)})

    loaded = serde.snapshot_from_dict(serde.to_jsonable(snapshot))

    assert loaded.transactions == (txn,)


def test_an_archived_snapshot_without_the_new_fields_still_loads() -> None:
    data = serde.to_jsonable(make_snapshot(1))
    data["transactions"] = [
        {
            "transaction_id": "x",
            "type": "injury_status",
            "occurred_on": "2026-10-25",
            "team_ids": ["t.01"],
            "player_name": None,
        }
    ]

    loaded = serde.snapshot_from_dict(data)

    assert loaded.transactions[0].type is EventType.INJURY_STATUS
    assert loaded.transactions[0].from_day is None
    assert loaded.transactions[0].team_context == {}
