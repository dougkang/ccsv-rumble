"""The rank-history chart ("The Journey"): drawn from PUBLISHED ranks, absent until there is a
progression, deterministic, and inside the same style rules as the page."""

from __future__ import annotations

import re
from pathlib import Path

from ccsv_rumble.archive import serde
from ccsv_rumble.archive.store import ArchiveStore
from ccsv_rumble.models import Movement, PublishableReport, PublishableTeam, WeekRanks
from ccsv_rumble.pipeline import prior_rank_history
from ccsv_rumble.rank.events import derive_events
from ccsv_rumble.rank.score import build_ranking
from ccsv_rumble.render import rank_chart
from ccsv_rumble.render.html import chart_stylesheet, render_page
from ccsv_rumble.render.validate import validate_page
from ccsv_rumble.report import internal as internal_report
from ccsv_rumble.report import publishable as publishable_report
from tests.conftest import make_snapshot


def _team(team_id: str, rank: int) -> PublishableTeam:
    return PublishableTeam(
        team_id=team_id,
        team_name=f"Team {team_id}",
        manager_display_name="",
        rank=rank,
        previous_rank=None,
        rank_change=None,
        movement=Movement.UNAVAILABLE,
        record="0-0",
    )


def _report(history: tuple[WeekRanks, ...]) -> PublishableReport:
    teams = tuple(_team(t, r) for t, r in sorted(history[-1].ranks, key=lambda p: p[1]))
    return PublishableReport(
        season="2026-27",
        week=history[-1].week,
        is_projection=False,
        teams=teams,
        events=(),
        rank_history=history,
    )


HISTORY = (
    WeekRanks(week=0, ranks=(("a", 2), ("b", 1), ("c", 3))),
    WeekRanks(week=1, ranks=(("a", 1), ("b", 3), ("c", 2))),
    WeekRanks(week=2, ranks=(("a", 1), ("c", 2))),
    WeekRanks(week=3, ranks=(("a", 2), ("b", 1), ("c", 3))),
)


def test_no_chart_before_there_are_two_weeks() -> None:
    html = render_page(report=_report(HISTORY[:1]), entry_id="e", generated_at="d").html
    assert "The Journey" not in html
    assert ".rank-chart" not in html
    assert "<script>" not in html


def test_table_follows_this_weeks_rank_order() -> None:
    chart = rank_chart.build(_report(HISTORY))
    assert chart is not None
    assert [line.team_id for line, _ in chart.table] == ["b", "a", "c"]


def test_leaders_draw_last_so_they_sit_on_top() -> None:
    teams = [(f"t{i:02d}", i) for i in range(1, 10)]
    history = (
        WeekRanks(week=1, ranks=tuple(teams)),
        WeekRanks(week=2, ranks=tuple(teams)),
    )
    chart = rank_chart.build(_report(history))
    order = [line.rank for line in chart.lines]
    assert order == [9, 8, 7, 6, 5, 4, 3, 2, 1]
    assert [line.highlighted for line in chart.lines] == [False] * 3 + [True] * 6


def test_a_week_a_team_was_not_published_breaks_its_line() -> None:
    chart = rank_chart.build(_report(HISTORY))
    b = next(line for line in chart.lines if line.team_id == "b")
    assert b.path.count("M") == 2
    assert "Wk 2: unranked" in b.description


def test_only_the_projection_week_gets_the_open_marker() -> None:
    chart = rank_chart.build(_report(HISTORY))
    for line in chart.lines:
        assert line.points[0].projected is True
        assert not any(pt.projected for pt in line.points[1:])


def test_page_with_chart_passes_validation_and_is_deterministic() -> None:
    report = _report(HISTORY)
    first = render_page(report=report, entry_id="e", generated_at="d")
    validate_page(first)
    assert first.html == render_page(report=report, entry_id="e", generated_at="d").html
    assert "The Journey" in first.html


def test_build_appends_this_week_and_drops_later_prior_weeks() -> None:
    snapshot = make_snapshot(1)
    ranking = build_ranking([snapshot])
    internal = internal_report.build(
        season="2026-27", week=1, entry_id="entry-001", ranking=ranking,
        events=derive_events(snapshot),
    )
    prior = (
        WeekRanks(week=0, ranks=(("t.01", 1),)),
        WeekRanks(week=1, ranks=(("t.01", 9),)),  # stale: this week is rebuilt
    )
    public = publishable_report.build(
        internal=internal, history=[snapshot], is_projection=False, prior_ranks=prior
    )
    assert [w.week for w in public.rank_history] == [0, 1]
    assert dict(public.rank_history[-1].ranks) == {e.team_id: e.rank for e in ranking.entries}


def test_history_is_read_from_published_reports(tmp_path: Path) -> None:
    """The chart shows what readers saw: the newest entry WITH a published
    report, and nothing for a week that was never published."""
    store = ArchiveStore(tmp_path)
    for week, entry, ranks in (
        (0, "entry-001", {"a": 1, "b": 2}),
        (1, "entry-001", {"a": 2, "b": 1}),
        (1, "entry-002", None),  # a correction, archived without republishing
        (2, "entry-001", None),  # never published
    ):
        paths = store.create_entry("2026-27", week, entry)
        if ranks is not None:
            store.write_publishable(
                paths,
                {"teams": [{"team_id": t, "rank": r} for t, r in ranks.items()]},
            )
    history = prior_rank_history(store, "2026-27", 3)
    assert history == (
        WeekRanks(week=0, ranks=(("a", 1), ("b", 2))),
        WeekRanks(week=1, ranks=(("a", 2), ("b", 1))),
    )


def test_rank_history_round_trips_through_the_archive() -> None:
    import json

    encoded = json.loads(serde.dumps(_report(HISTORY)))["rank_history"]
    assert serde.rank_history_from_list(encoded) == HISTORY


def test_chart_stylesheet_keeps_the_page_rules() -> None:
    css = chart_stylesheet()
    # The qualitative palette (design-philosophy amendment 11), each colour
    # declared once as a token and referenced through it everywhere else.
    palette = [
        "#a6cee3", "#1f78b4", "#b2df8a", "#33a02c", "#fb9a99",
        "#e31a1c", "#fdbf6f", "#ff7f00", "#cab2d6",
    ]
    assert [h.lower() for h in re.findall(r"#[0-9a-fA-F]{3,6}\b", css)] == palette
    assert rank_chart.HIGHLIGHTED <= rank_chart.PALETTE_SIZE == len(palette)
    for size in re.findall(r"font-size:\s*([^;}]+)", css):
        assert re.fullmatch(r"\d*\.?\d+rem", size.strip())
        assert float(size.strip()[:-3]) >= 0.72
    for banned in ("border-radius", "box-shadow", "gradient", "italic", "url("):
        assert banned not in css.lower()
    assert "min-width:" not in css
    assert "vector-effect: non-scaling-stroke" in css


def test_team_names_are_html_beside_the_plot_at_the_current_rank() -> None:
    # WebKit lost the labels when they were embedded in SVG foreignObject.
    report = _report(HISTORY)
    chart = rank_chart.build(report)
    assert chart is not None
    html = render_page(report=report, entry_id="e", generated_at="d").html
    labels = re.findall(
        r'</svg>\s*<span class="name" style="top: (\d+)px; height: (\d+)px">([^<]+)</span>',
        html,
    )
    assert sorted(labels) == sorted(
        (str((team.rank - 1) * chart.row_height), str(chart.row_height), team.team_name)
        for team in report.teams
    )


def test_long_history_fits_the_plot_and_keeps_every_week_in_the_tables() -> None:
    history = tuple(WeekRanks(week=i, ranks=HISTORY[0].ranks) for i in range(23))
    report = _report(history)
    chart = rank_chart.build(report)
    assert chart is not None
    assert chart.week_rules[0] == "0" and chart.week_rules[-1] == "100"
    assert len(chart.week_ticks) == 4
    assert chart.week_ticks[0].text == "Wk 0"
    assert chart.week_ticks[-1].text == "Wk 22"
    html = render_page(report=report, entry_id="e", generated_at="d").html
    details = html.split('<details class="rank-table">')[1].split("</details>")[0]
    tables = re.findall(r"<table>(.*?)</table>", details, re.S)
    assert [table.count('scope="col"') for table in tables] == [9, 9, 8]
    assert re.findall(r'<th scope="col">(Wk [0-9]+)</th>', details) == list(chart.week_headings)
    for row in re.findall(r"<tbody>(.*?)</tbody>", details, re.S):
        for cells in re.findall(r"<tr>(.*?)</tr>", row, re.S):
            assert cells.count("<td>") in (7, 8)


def test_chart_script_is_additive_and_self_contained() -> None:
    from ccsv_rumble.render.html import chart_script

    script = chart_script()
    assert "{{" not in script and "http" not in script
    assert "fetch(" not in script and "import " not in script


def test_no_interaction_state_changes_a_names_weight() -> None:
    """A weight change widens the label under the pointer and the chart jitters."""
    rules = re.findall(r"([^{}]+)\{([^}]*)\}", chart_stylesheet())
    weighted = [sel.strip() for sel, body in rules if "font-weight" in body]
    assert weighted == [".rank-chart .top .name"]


def test_the_section_carries_no_caption_text() -> None:
    html = render_page(report=_report(HISTORY), entry_id="e", generated_at="d").html
    section = html[html.index('id="history-heading"') : html.index("<svg")]
    assert re.sub(r"<[^>]+>", "", section).strip().endswith("The Journey")
