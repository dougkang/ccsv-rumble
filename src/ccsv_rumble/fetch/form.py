"""The week's xlift form file, the input to the slump rule.

`tools/capture_form.py` writes `data/form/<week_end>.json` during the attended
capture, from xlift's player leaderboard. The run only reads that file, so it
never needs xlift or the network, and archives it verbatim so replay never
reads `data/form/` either (Principle III).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from ..models import PlayerForm


class FormError(ValueError):
    pass


def week_file(directory: Path, week_end: date) -> Path:
    return directory / f"{week_end.isoformat()}.json"


def parse(text: str, source: str) -> tuple[PlayerForm, ...]:
    try:
        payload = json.loads(text)
        rows = payload["players"]
        form = tuple(
            PlayerForm(
                team_id=str(row["team_id"]),
                player_name=str(row["name"]),
                status=str(row.get("status") or ""),
                recent_value=float(row["recent_value"]),
                recent_games=int(row["recent_games"]),
                usual_value=float(row["usual_value"]),
                usual_games=int(row["usual_games"]),
            )
            for row in rows
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise FormError(f"{source}: not a form capture ({exc})") from exc
    return tuple(sorted(form, key=lambda f: (f.team_id, f.player_name)))


def load_week(directory: Path | None, week_end: date) -> tuple[tuple[PlayerForm, ...], str] | None:
    """The week's form and its raw text, or None when it was not captured."""
    if directory is None:
        return None
    path = week_file(directory, week_end)
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    return parse(text, str(path)), text
