"""Roster moves between two daily roster files. PURE.

Spec 007. The capture writes one league-wide roster file per day; comparing two
consecutive files is the only transaction record the capture provides. What it
cannot provide is intent: a player leaving team A and appearing on team B may be
a trade, or a drop followed by B's claim. The files are honest about that, and
so is this module -- a team change is only a TRADE when players went both ways
between the same two teams in the same pair of files (FR-006).
"""

from __future__ import annotations

from datetime import date

from ..models import EventType, PlayerSlot, TeamId, Transaction

Rosters = dict[TeamId, tuple[PlayerSlot, ...]]


def _owners(rosters: Rosters) -> dict[str, PlayerSlot]:
    return {slot.player_id: slot for slots in rosters.values() for slot in slots}


def _ids(rosters: Rosters, team_id: TeamId) -> tuple[str, ...]:
    return tuple(sorted(slot.player_id for slot in rosters.get(team_id, ())))


def _status_type(old: str, new: str) -> EventType | None:
    """IL first, so `O -> IL` is one IL move rather than two events (R5)."""
    old, new = old.strip().upper(), new.strip().upper()
    if old == new:
        return None
    if "IL" in (old, new):
        return EventType.IL
    if "O" in (old, new):
        return EventType.OUT
    return None


def diff(
    before: Rosters, after: Rosters, from_day: date, to_day: date
) -> tuple[Transaction, ...]:
    """Every addition, drop, team change, IL move, and out designation.

    `team_context` records the player ids on each team concerned, in the file
    where the player is on that team: the later file for an addition, the
    earlier file for a drop or a status change (FR-008). It is what lets
    significance be decided later without the files.
    """
    old, new = _owners(before), _owners(after)

    moved = {
        pid: (old[pid].team_id, new[pid].team_id)
        for pid in old.keys() & new.keys()
        if old[pid].team_id != new[pid].team_id
    }
    directions = set(moved.values())

    def make(
        kind: EventType,
        slot: PlayerSlot,
        team_ids: tuple[TeamId, ...],
        context: dict[TeamId, tuple[str, ...]],
        **extra: str | None,
    ) -> Transaction:
        return Transaction(
            transaction_id=f"{kind.value}:{slot.player_id}:{from_day}:{to_day}",
            type=kind,
            occurred_on=to_day,
            team_ids=team_ids,
            player_name=slot.name,
            player_id=slot.player_id,
            from_day=from_day,
            to_day=to_day,
            team_context=context,
            **extra,
        )

    found: list[Transaction] = []
    for pid in sorted(new.keys() - old.keys()):
        slot = new[pid]
        found.append(
            make(EventType.ADD, slot, (slot.team_id,),
                 {slot.team_id: _ids(after, slot.team_id)}, to_team=slot.team_id)
        )
    for pid in sorted(old.keys() - new.keys()):
        slot = old[pid]
        found.append(
            make(EventType.DROP, slot, (slot.team_id,),
                 {slot.team_id: _ids(before, slot.team_id)}, from_team=slot.team_id)
        )
    for pid, (source, target) in sorted(moved.items()):
        kind = EventType.TRADE if (target, source) in directions else EventType.MOVE
        found.append(
            make(
                kind,
                new[pid],
                tuple(sorted((source, target))),
                {source: _ids(before, source), target: _ids(after, target)},
                from_team=source,
                to_team=target,
            )
        )
    for pid in sorted(old.keys() & new.keys() - moved.keys()):
        kind = _status_type(old[pid].status, new[pid].status)
        if kind is None:
            continue
        slot = new[pid]
        found.append(
            make(
                kind,
                slot,
                (slot.team_id,),
                {slot.team_id: _ids(before, slot.team_id)},
                old_status=old[pid].status.strip().upper(),
                new_status=new[pid].status.strip().upper(),
            )
        )

    found.sort(key=lambda t: (t.type.value, t.player_id))
    return tuple(found)
