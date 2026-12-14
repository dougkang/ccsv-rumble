"""Spec 007: roster moves between two daily roster files (rank/transactions.py)."""

from __future__ import annotations

from datetime import date

from ccsv_rumble.models import EventType, PlayerSlot
from ccsv_rumble.rank.transactions import diff

D1, D2 = date(2026, 11, 8), date(2026, 11, 15)


def slot(pid: str, team: str, status: str = "") -> PlayerSlot:
    return PlayerSlot(player_id=pid, name=f"Name {pid}", team_id=team, status=status)


def rosters(*slots: PlayerSlot) -> dict[str, tuple[PlayerSlot, ...]]:
    out: dict[str, list[PlayerSlot]] = {}
    for s in slots:
        out.setdefault(s.team_id, []).append(s)
    return {k: tuple(v) for k, v in out.items()}


def kinds(before, after) -> list[tuple[EventType, str]]:
    return [(t.type, t.player_id) for t in diff(before, after, D1, D2)]


def test_an_addition_names_the_joining_team_and_its_roster_after() -> None:
    (txn,) = diff(rosters(slot("a", "t.01")), rosters(slot("a", "t.01"), slot("b", "t.01")), D1, D2)
    assert txn.type is EventType.ADD
    assert txn.to_team == "t.01" and txn.team_ids == ("t.01",)
    assert txn.team_context == {"t.01": ("a", "b")}


def test_a_drop_uses_the_roster_before() -> None:
    (txn,) = diff(rosters(slot("a", "t.01"), slot("b", "t.01")), rosters(slot("a", "t.01")), D1, D2)
    assert txn.type is EventType.DROP
    assert txn.from_team == "t.01"
    assert txn.team_context == {"t.01": ("a", "b")}


def test_a_team_change_is_one_move_not_a_drop_and_an_add() -> None:
    before = rosters(slot("a", "t.01"), slot("x", "t.02"))
    after = rosters(slot("a", "t.02"), slot("x", "t.02"))
    assert kinds(before, after) == [(EventType.MOVE, "a")]
    (txn,) = diff(before, after, D1, D2)
    assert (txn.from_team, txn.to_team) == ("t.01", "t.02")
    assert txn.team_context == {"t.01": ("a",), "t.02": ("a", "x")}


def test_it_is_a_trade_only_when_players_went_both_ways() -> None:
    before = rosters(slot("a", "t.01"), slot("b", "t.02"), slot("c", "t.03"))
    after = rosters(slot("a", "t.02"), slot("b", "t.01"), slot("c", "t.04"))
    assert kinds(before, after) == [
        (EventType.MOVE, "c"),
        (EventType.TRADE, "a"),
        (EventType.TRADE, "b"),
    ]


def test_il_and_out_designations() -> None:
    before = rosters(
        slot("a", "t.01"), slot("b", "t.01", "IL"), slot("c", "t.01"),
        slot("d", "t.01", "O"), slot("e", "t.01", "Q"), slot("f", "t.01", "IL"),
    )
    after = rosters(
        slot("a", "t.01", "IL"), slot("b", "t.01"), slot("c", "t.01", "O"),
        slot("d", "t.01", "IL"), slot("e", "t.01"), slot("f", "t.01", "IL"),
    )
    found = {t.player_id: (t.type, t.old_status, t.new_status) for t in diff(before, after, D1, D2)}
    assert found == {
        "a": (EventType.IL, "", "IL"),
        "b": (EventType.IL, "IL", ""),
        "c": (EventType.OUT, "", "O"),
        "d": (EventType.IL, "O", "IL"),  # one IL move, not two events
    }


def test_q_and_na_changes_and_renames_produce_nothing() -> None:
    before = rosters(slot("a", "t.01", "Q"), slot("b", "t.01"))
    after = rosters(slot("a", "t.01", "NA"), slot("b", "t.01", "Q"))
    assert diff(before, after, D1, D2) == ()


def test_every_change_carries_its_bracketing_days_and_a_stable_id() -> None:
    (txn,) = diff(rosters(slot("a", "t.01")), rosters(), D1, D2)
    assert (txn.from_day, txn.to_day, txn.occurred_on) == (D1, D2, D2)
    assert txn.transaction_id == "drop:a:2026-11-08:2026-11-15"
    assert diff(rosters(slot("a", "t.01")), rosters(), D1, D2) == (txn,)
