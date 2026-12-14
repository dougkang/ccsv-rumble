#!/usr/bin/env python3
"""Capture every rostered player's form from xlift, for the slump events.

    uv run python tools/capture_form.py              -> data/form/<end of last week>.json
    uv run python tools/capture_form.py --week 7     -> data/form/<end of week 7>.json

Run it with the rest of the attended capture, after the week ends. For each
fantasy team it asks xlift's player leaderboard for every player's value over
his last few games and over his usual window, both as of the week's last day,
and writes one file the ranking run reads. The run never talks to xlift, so a
week with no file just has no slump events, and replay reads the archived copy.

Values are xlift's expected weekly category wins added. They decide who is
slumping (see `slumps` in src/ccsv_rumble/rank/events.py) and are never
published.

--xlift-url defaults to the xlift dev server on cookinggeorge.local, whose
`/api` proxies to the backend; any xlift server works.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ccsv_rumble import config  # noqa: E402
from ccsv_rumble.cli import DEFAULT_SEASON_START  # noqa: E402
from ccsv_rumble.schedule import week_for_date, week_range  # noqa: E402

DEFAULT_XLIFT_URL = "http://cookinggeorge.local:5173"
DEFAULT_LEAGUE_KEY = "ccsv-2026"
#: xlift's leaderboard caps `top` at 50, far above any roster.
_TOP = 50


class CaptureError(RuntimeError):
    pass


def _call(base: str, path: str, body: dict | None = None) -> object:
    url = f"{base.rstrip('/')}/api{path}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        url, data=data, headers={"content-type": "application/json"} if data else {}
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.load(response)
    except (urllib.error.URLError, TimeoutError) as exc:
        raise CaptureError(f"xlift at {url} did not answer: {exc}") from exc


def _league(base: str, league_key: str) -> dict:
    for league in _call(base, "/leagues"):
        if league["league_key"] == league_key:
            return _call(base, f"/leagues/{league['league_id']}")
    raise CaptureError(f"xlift has no league {league_key!r}; check --league-key")


def _team_form(base: str, league_id: int, team_id: int, window: int, as_of: date) -> dict:
    """Every player on one fantasy team, by name, at one window."""
    board = _call(
        base,
        "/player-analysis/leaderboard",
        {
            "league_id": league_id,
            "team_id": team_id,
            "window": window,
            "as_of": as_of.isoformat(),
            "pool": team_id,
            "evaluate_for": "league",
            "top": _TOP,
            "min_games": 1,
        },
    )
    if board["total"] > _TOP:
        raise CaptureError(f"xlift team {team_id} has {board['total']} players, over {_TOP}")
    return {entry["name"]: entry for entry in board["entries"]}


def capture(base: str, league_key: str, week: int) -> dict:
    _, week_end = week_range(DEFAULT_SEASON_START, week)
    league = _league(base, league_key)
    players = []
    for team in sorted(league["teams"], key=lambda t: t["source_team_key"]):
        recent = _team_form(base, league["league_id"], team["team_id"], config.SLUMP_RECENT_WINDOW, week_end)
        usual = _team_form(base, league["league_id"], team["team_id"], config.SLUMP_USUAL_WINDOW, week_end)
        # A player with no games in one window has nothing to compare.
        for name in sorted(recent.keys() & usual.keys()):
            players.append(
                {
                    "team_id": team["source_team_key"],
                    "name": name,
                    "status": usual[name]["status"],
                    "recent_value": round(recent[name]["xlift"], 4),
                    "recent_games": recent[name]["games_found"],
                    "usual_value": round(usual[name]["xlift"], 4),
                    "usual_games": usual[name]["games_found"],
                }
            )
    if not players:
        raise CaptureError(f"xlift returned no players for {league_key} as of {week_end}")
    return {
        "week": week,
        "as_of": week_end.isoformat(),
        "source": base,
        "league_key": league_key,
        "windows": {"recent": config.SLUMP_RECENT_WINDOW, "usual": config.SLUMP_USUAL_WINDOW},
        "players": players,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--week", type=int, help="league week; defaults to the last one that ended")
    parser.add_argument("--xlift-url", default=DEFAULT_XLIFT_URL)
    parser.add_argument("--league-key", default=DEFAULT_LEAGUE_KEY)
    parser.add_argument("--out", default="data/form")
    args = parser.parse_args(argv)

    today = datetime.now(ZoneInfo(config.LEAGUE_TIMEZONE)).date()
    week = args.week or week_for_date(DEFAULT_SEASON_START, today) - 1
    if week < 1:
        print("no league week has ended yet", file=sys.stderr)
        return 1
    _, week_end = week_range(DEFAULT_SEASON_START, week)
    if week_end >= today:
        print(f"note: week {week} ends {week_end}; this form is as of a week in progress", file=sys.stderr)

    try:
        payload = capture(args.xlift_url, args.league_key, week)
    except CaptureError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{payload['as_of']}.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"week {week}: {len(payload['players'])} players -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
