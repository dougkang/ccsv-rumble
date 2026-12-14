"""Spec 007 FR-008/FR-009: which roster moves reach the column."""

from __future__ import annotations

from datetime import date

from ccsv_rumble.models import EventType, Transaction
from ccsv_rumble.rank.events import significant

TEAM = tuple(f"p{i:02d}" for i in range(13))
VALUES = {pid: float(100 - i) for i, pid in enumerate(TEAM)}  # p00 best ... p12 worst


def txn(kind: EventType, pid: str, context=None) -> Transaction:
    return Transaction(
        transaction_id=f"{kind.value}:{pid}",
        type=kind,
        occurred_on=date(2026, 11, 15),
        team_ids=("t.01",),
        player_id=pid,
        team_context=context if context is not None else {"t.01": TEAM},
    )


def test_eighth_counts_and_ninth_does_not() -> None:
    assert significant(txn(EventType.DROP, "p07"), VALUES)
    assert not significant(txn(EventType.DROP, "p08"), VALUES)


def test_a_trade_always_counts_even_without_projections() -> None:
    assert significant(txn(EventType.TRADE, "p12"), VALUES)
    assert significant(txn(EventType.TRADE, "p12"), {})


def test_no_projections_means_only_trades() -> None:
    assert not significant(txn(EventType.IL, "p00"), {})


def test_unprojected_players_rank_last_and_never_count() -> None:
    values = {pid: v for pid, v in VALUES.items() if pid != "p00"}
    assert not significant(txn(EventType.ADD, "p00"), values)
    # p08 moves up to 8th once the unprojected p00 sorts last.
    assert significant(txn(EventType.ADD, "p08"), values)


def test_ties_break_by_player_id() -> None:
    values = dict.fromkeys(TEAM, 1.0)
    assert significant(txn(EventType.OUT, "p07"), values)
    assert not significant(txn(EventType.OUT, "p08"), values)


def test_a_move_counts_if_it_is_top_eight_on_either_team() -> None:
    weak_team = ("p08",)
    context = {"t.01": TEAM, "t.02": weak_team}
    assert significant(txn(EventType.MOVE, "p08", context), VALUES)
