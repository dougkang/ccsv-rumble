"""Rank-history line chart. PURE.

Every team's published rank, week by week, in one chart. The current top six
each take a colour from the league's qualitative palette (rank-chart.css,
design-philosophy amendment 11) and the rest are muted gray. Each line ends in
its team's name at its current rank -- one rank per row, so the labels never
collide -- and the names stay in ink, so identity never rests on colour alone. Hover and focus are CSS; the small inline script only
adds tap-to-select and a readout, so the chart is complete without it.

Geometry is computed here and rounded here, at the display boundary, so the
template only places strings. Horizontal positions are percentages so the plot
can stretch independently of its labels.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..models import PublishableReport

_ROW = 32
_TOP = _ROW // 2
_AXIS_GAP = 26

#: Below this many weeks there is no progression to draw.
MIN_WEEKS = 2
#: Teams drawn in colour rather than muted gray; at most the palette's nine.
HIGHLIGHTED = 6
PALETTE_SIZE = 9


@dataclass(frozen=True)
class Point:
    x: str
    y: str
    projected: bool


@dataclass(frozen=True)
class Label:
    x: str
    y: str
    text: str


@dataclass(frozen=True)
class Line:
    team_id: str
    team_name: str
    rank: int
    highlighted: bool
    path: str
    points: tuple[Point, ...]
    label_top: int
    description: str


@dataclass(frozen=True)
class RankChart:
    row_height: int
    height: int
    top: str
    bottom: str
    rank_ticks: tuple[Label, ...]
    week_ticks: tuple[Label, ...]
    week_rules: tuple[str, ...]
    #: Drawing order: muted lines first, then the highlighted ones with first
    #: place last, so the leaders sit on top where lines cross.
    lines: tuple[Line, ...]
    #: Table view, in this week's rank order.
    table: tuple[tuple[Line, tuple[str, ...]], ...]
    week_headings: tuple[str, ...]


def _fmt(value: float) -> str:
    return f"{round(value, 1):g}"


def week_label(week: int) -> str:
    return f"Wk {week}"


def build(report: PublishableReport) -> RankChart | None:
    """The chart for this report, or None when there is nothing to trace yet."""
    history = report.rank_history
    if len(history) < MIN_WEEKS:
        return None
    by_week = [dict(w.ranks) for w in history]
    floor = max(max(ranks.values()) for ranks in by_week)
    steps = len(history) - 1
    bottom = _TOP + _ROW * (floor - 1)

    def x(i: int) -> str:
        return _fmt(100 * i / steps)

    def y(rank: int) -> str:
        return _fmt(_TOP + _ROW * (rank - 1))

    lines: list[Line] = []
    rows: list[tuple[Line, tuple[str, ...]]] = []
    for team in report.teams:
        points: list[Point] = []
        path: list[str] = []
        said: list[str] = []
        cells: list[str] = []
        pen_down = False
        for i, (week, ranks) in enumerate(
            zip((w.week for w in history), by_week, strict=True)
        ):
            rank = ranks.get(team.team_id)
            if rank is None:
                # A week this team was not published in breaks the line rather
                # than drawing a slope through a rank nobody was shown.
                pen_down = False
                said.append(f"{week_label(week)}: unranked")
                cells.append("–")
                continue
            points.append(Point(x=x(i), y=y(rank), projected=week == 0))
            path.append(f"{'L' if pen_down else 'M'}{x(i)} {y(rank)}")
            pen_down = True
            said.append(f"{week_label(week)}: {rank}")
            cells.append(str(rank))
        if not points:
            continue
        line = Line(
            team_id=team.team_id,
            team_name=team.team_name,
            rank=team.rank,
            highlighted=team.rank <= HIGHLIGHTED,
            path="".join(path),
            points=tuple(points),
            label_top=_ROW * (team.rank - 1),
            description=f"{team.rank}. {team.team_name}: " + ", ".join(said),
        )
        lines.append(line)
        rows.append((line, tuple(cells)))

    drawing = sorted(lines, key=lambda line: (line.highlighted, -line.rank))
    axis = bottom + _AXIS_GAP
    # Leave room for double-digit week numbers on the narrowest phones.
    intervals = min(steps, 3)
    tick_indices = [round(steps * j / intervals) for j in range(intervals + 1)]
    return RankChart(
        row_height=_ROW,
        height=int(axis + 8),
        top=_fmt(_TOP - 6),
        bottom=_fmt(bottom + 6),
        rank_ticks=tuple(
            Label(x="-8", y=_fmt(float(y(r)) + 4), text=str(r))
            for r in range(1, floor + 1)
        ),
        week_ticks=tuple(
            Label(x=x(i), y=_fmt(axis), text=week_label(history[i].week)) for i in tick_indices
        ),
        week_rules=tuple(x(i) for i in range(len(history))),
        lines=tuple(drawing),
        table=tuple(rows),
        week_headings=tuple(week_label(w.week) for w in history),
    )
