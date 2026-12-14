"""Notable event derivation. PURE.

`event_id` is DETERMINISTIC, derived from (week, type, subject) -- never a UUID.
A changing id would break both the golden-file render test and the article's
`attributed_event_ids` round-trip, since the article references events by id.
"""

from __future__ import annotations

import hashlib
import unicodedata
from collections.abc import Sequence
from datetime import date

from .. import config
from ..models import (
    CategoryLine,
    EventType,
    NotableEvent,
    PlayerForm,
    ProjectionSnapshot,
    Snapshot,
    TeamId,
    Transaction,
)
from .projected import player_values

#: Categories a standout week is measured in. Ratio categories are excluded --
#: a high percentage on three attempts is not a performance.
_STANDOUT_CATEGORIES: tuple[str, ...] = ("pts", "reb", "ast", "stl", "blk", "tpm")


def make_event_id(week: int, event_type: EventType, subject: str) -> str:
    """Stable id for one event. Same inputs always yield the same id."""
    digest = hashlib.sha256(
        f"{week}|{event_type.value}|{subject}".encode()
    ).hexdigest()[:12]
    return f"evt-{week:02d}-{event_type.value}-{digest}"


def _baseline(player_history: Sequence[CategoryLine], category: str) -> float:
    values = [getattr(line, category) for line in player_history]
    if not values:
        return 0.0
    return sum(values) / len(values)


def standout_performances(
    current: Snapshot,
    prior_weeks: Sequence[Snapshot],
) -> list[NotableEvent]:
    """Players whose week beat their own season baseline by a declared multiple.

    Declared rule, not subjective judgment (FR-009): the same week always yields
    the same set. Players below the games-played floor are excluded to keep
    small samples out.
    """
    history: dict[str, list[CategoryLine]] = {}
    for snapshot in prior_weeks:
        for pw in snapshot.player_weeks:
            history.setdefault(pw.player_id, []).append(pw.line)

    events: list[NotableEvent] = []
    for pw in sorted(current.player_weeks, key=lambda p: (p.player_id, p.team_id)):
        if pw.line.games_played < config.STANDOUT_MIN_GAMES:
            continue
        past = history.get(pw.player_id, [])
        if not past:
            continue
        beaten: list[tuple[str, int, float]] = []
        for category in _STANDOUT_CATEGORIES:
            baseline = _baseline(past, category)
            value = getattr(pw.line, category)
            if baseline > 0 and value >= baseline * config.STANDOUT_BASELINE_MULTIPLE:
                beaten.append((category, value, baseline))
        if not beaten:
            continue
        category, value, baseline = max(beaten, key=lambda row: row[1] / row[2])
        events.append(
            NotableEvent(
                event_id=make_event_id(
                    current.week, EventType.STANDOUT_PERFORMANCE, pw.player_id
                ),
                type=EventType.STANDOUT_PERFORMANCE,
                team_ids=(pw.team_id,),
                player_name=pw.name,
                summary=(
                    f"{pw.name} posted {value} {category} in week {current.week}, "
                    f"well above a season average of {baseline:.1f}"
                ),
                occurred_on=current.week_end,
                detail={"category": category, "value": value},
            )
        )
    return events


def _name_key(name: str) -> str:
    """Accents, case and punctuation dropped: xlift writes NBA names
    ("Nikola Jokić", "Terrence Shannon Jr"), Yahoo its own."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return " ".join("".join(c for c in plain.lower() if c.isalnum() or c == " ").split())


def slumps(current: Snapshot) -> list[NotableEvent]:
    """Stars playing well below their usual level, from the week's xlift form.

    A declared rule, like standouts: a player is a star when he ranks in his
    fantasy team's top `SLUMP_STAR_RANK` by usual value, and slumping when his
    value over at least `SLUMP_MIN_GAMES` recent games played is at most
    `SLUMP_RATIO` of it. Games he missed are not in either window, so an
    injury is never read as a slump; IL and out moves cover those.

    xlift files each player under its CURRENT roster, which drifts from the
    week's once later moves are loaded, so a player counts only when the
    week's archived roster has him on that team. Without an archived roster
    for a team, its form is taken as given.

    The summary carries no xlift value: those are model outputs, and the
    column may cite only facts (FR-013).
    """
    names = {team.team_id: team.name for team in current.teams}
    rostered = {
        team_id: {_name_key(slot.name) for slot in slots}
        for team_id, slots in current.rosters.items()
        if slots
    }
    by_team: dict[TeamId, list[PlayerForm]] = {}
    for form in current.player_form:
        on_team = rostered.get(form.team_id)
        if on_team is not None and _name_key(form.player_name) not in on_team:
            continue
        by_team.setdefault(form.team_id, []).append(form)

    events: list[NotableEvent] = []
    for team_id in sorted(by_team):
        ordered = sorted(by_team[team_id], key=lambda f: (-f.usual_value, f.player_name))
        for form in ordered[: config.SLUMP_STAR_RANK]:
            if form.usual_value <= 0 or form.recent_games < config.SLUMP_MIN_GAMES:
                continue
            if form.recent_value > form.usual_value * config.SLUMP_RATIO:
                continue
            team = names.get(team_id, team_id)
            events.append(
                NotableEvent(
                    event_id=make_event_id(
                        current.week, EventType.SLUMP, f"{team_id}|{form.player_name}"
                    ),
                    type=EventType.SLUMP,
                    team_ids=(team_id,),
                    player_name=form.player_name,
                    summary=(
                        f"{form.player_name} ({team}) has played well below his usual "
                        f"level over his last {form.recent_games} games"
                    ),
                    occurred_on=current.week_end,
                )
            )
    return events


def _day(value: date | None) -> str:
    return f"{value:%b} {value.day}" if value else ""


def _summary(txn: Transaction, names: dict[TeamId, str]) -> str:
    """Facts from the roster files only -- never a reason (spec 007 FR-015)."""
    player = txn.player_name or txn.player_id or txn.transaction_id
    when = f"between {_day(txn.from_day)} and {_day(txn.to_day)}" if txn.from_day else ""
    team = names.get(txn.team_ids[0], txn.team_ids[0]) if txn.team_ids else ""
    source = names.get(txn.from_team or "", txn.from_team or "")
    target = names.get(txn.to_team or "", txn.to_team or "")
    old, new = txn.old_status, txn.new_status
    if txn.type is EventType.ADD:
        text = f"{player} added by {target or team}"
    elif txn.type is EventType.DROP:
        text = f"{player} dropped by {source or team}"
    elif txn.type is EventType.MOVE:
        text = f"{player} moved from {source} to {target}"
    elif txn.type is EventType.TRADE:
        text = f"{player} traded from {source} to {target}" if source else f"{player} was traded"
    elif txn.type is EventType.IL:
        if new == "IL":
            text = f"{player} ({team}) moved to IL"
        elif old == "IL" and not new:
            text = f"{player} ({team}) came off IL"
        else:
            text = f"{player} ({team}) IL to {new}"
    elif txn.type is EventType.OUT:
        text = f"{player} ({team}) listed out" if new == "O" else f"{player} ({team}) no longer listed out"
    else:
        text = f"{player} had an availability change"
    return f"{text} {when}".strip()


def _team_rank(player_id: str, team_ids: Sequence[str], values: dict[str, float]) -> int:
    """1-based rank by projected value; unprojected last, ties by id."""
    ordered = sorted(
        team_ids,
        key=lambda pid: (pid not in values, -values.get(pid, 0.0), pid),
    )
    return ordered.index(player_id) + 1 if player_id in ordered else len(ordered) + 1


def significant(
    txn: Transaction,
    values: dict[str, float],
    top: int = config.SIGNIFICANT_TEAM_RANK,
) -> bool:
    """Spec 007 FR-008/FR-009: trades always; otherwise a top-`top` player.

    The player must have a projection: an unprojected player ranks last and
    cannot be judged significant.
    """
    if txn.type is EventType.TRADE:
        return True
    if not values or txn.player_id not in values:
        return False
    return any(
        _team_rank(txn.player_id, ids, values) <= top for ids in txn.team_context.values()
    )


def transaction_events(
    current: Snapshot, values: dict[str, float] | None = None
) -> list[NotableEvent]:
    """Roster moves the week's snapshot carries, kept when significant.

    `values` is the per-player projected value; None keeps every move, which is
    what a provider that reports transactions directly (Yahoo) has always done.
    """
    names = {team.team_id: team.name for team in current.teams}
    events: list[NotableEvent] = []
    for txn in sorted(
        current.transactions, key=lambda t: (t.occurred_on, t.transaction_id)
    ):
        if values is not None and txn.team_context and not significant(txn, values):
            continue
        detail: dict[str, str | int] = {}
        if txn.from_day and txn.to_day:
            detail = {"from_day": txn.from_day.isoformat(), "to_day": txn.to_day.isoformat()}
        if txn.type in (EventType.IL, EventType.OUT):
            detail |= {"old_status": txn.old_status, "new_status": txn.new_status}
        events.append(
            NotableEvent(
                event_id=make_event_id(current.week, txn.type, txn.transaction_id),
                type=txn.type,
                team_ids=tuple(sorted(txn.team_ids)),
                player_name=txn.player_name,
                summary=_summary(txn, names),
                occurred_on=txn.occurred_on,
                detail=detail,
            )
        )
    return events


def derive_events(
    current: Snapshot,
    prior_weeks: Sequence[Snapshot] = (),
    projections: ProjectionSnapshot | None = None,
) -> tuple[NotableEvent, ...]:
    """All notable events for the week, in a deterministic order.

    There is no "every injured player" event any more (spec 007 FR-014): a
    player on IL for a month is one IL move, in the week it happened.
    """
    values = player_values(projections) if projections is not None else {}
    events = (
        transaction_events(current, values)
        + standout_performances(current, prior_weeks)
        + slumps(current)
    )
    events.sort(key=lambda e: (e.type.value, e.event_id))
    return tuple(events)


def events_for_team(
    events: Sequence[NotableEvent], team_id: TeamId
) -> tuple[NotableEvent, ...]:
    return tuple(e for e in events if team_id in e.team_ids)
