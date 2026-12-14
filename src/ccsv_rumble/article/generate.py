"""Article generation -- the one nondeterministic stage.

It is confined to ACQUISITION: its output is archived into the snapshot and
replayed from there, so rendering stays deterministic and regeneration never
calls a model (constitution Principle I).

This module accepts only `PublishableReport`. `InternalReport` must never become
importable here -- if the model is not given the component metrics, it cannot
leak them no matter how the prompt is worded.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from .. import config
from ..models import (
    Article,
    ArticleContent,
    DraftResults,
    PublishableReport,
    TeamNote,
    ValidationFailure,
    ValidationOutcome,
)
from .prompt import (
    DRAFT_SYSTEM_PROMPT,
    OUTPUT_SCHEMA,
    SYSTEM_PROMPT,
    build_draft_user_message,
    build_user_message,
)


class ArticleUnavailable(RuntimeError):
    """Generation failed. Handled as a degraded publish, never as a crash."""


_NOTE_HEADING_RE = re.compile(r"^\d+\.\s+[^—–]*\([^()]*\)\s*[—–]\s*")


def _failed(week: int, reason: str, model: str = config.ARTICLE_MODEL) -> Article:
    now = datetime.now(UTC)
    return Article(
        week=week,
        model=model,
        generated_at=now,
        content=None,
        validation=ValidationOutcome(
            passed=False,
            checked_at=now,
            failures=(ValidationFailure(check="generation", message=reason),),
        ),
    )


def _note_prose(raw: Any) -> str:
    """The note body, without a heading the model wrote into it.

    The page already heads every note with its rank, team and movement, so an
    opening like `1. Triton Aggies (Jung) — up 4` shows the team twice.
    """
    prose = _NOTE_HEADING_RE.sub("", str(raw).strip(), count=1)
    return prose[:1].upper() + prose[1:]


def parse_content(payload: dict[str, Any]) -> ArticleContent:
    return ArticleContent(
        headline=str(payload["headline"]).strip(),
        intro=str(payload["intro"]).strip(),
        outro=str(payload["outro"]).strip(),
        team_notes=tuple(
            TeamNote(
                team_id=str(note["team_id"]).strip(),
                prose=_note_prose(note["prose"]),
                attributed_event_ids=tuple(note.get("attributed_event_ids") or ()),
            )
            for note in payload["team_notes"]
            # The model has trailed off into an empty extra note (`"t.05 "`, no
            # prose). It says nothing to publish, and a real team left blank
            # still fails validation as "teams with no note".
            if _note_prose(note["prose"])
        ),
    )


def _request(week: int, system: str, user: str, client: Any) -> Article:
    """One model call, with every failure turned into an unpublishable Article.

    Shared by the weekly column and the week-0 draft recap: they differ only in
    the two prompt strings. The error handling below is the whole reason an
    article failure degrades one page instead of failing the run, so having it
    in one place matters more than the small amount of code it saves.
    """
    # A finished week-0 article is ~3k tokens, so a response that exhausts the
    # budget is a one-off runaway, not a size problem. Retry once before degrading.
    for _attempt in range(2):
        try:
            response = client.beta.messages.create(
                model=config.ARTICLE_MODEL,
                max_tokens=config.ARTICLE_MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
                betas=[config.ARTICLE_FALLBACK_BETA],
                fallbacks="default",
            )
        except Exception as exc:  # noqa: BLE001 -- any upstream failure degrades, never crashes
            return _failed(week, f"{type(exc).__name__}: {exc}")
        if getattr(response, "stop_reason", None) != "max_tokens":
            break

    # Check stop_reason BEFORE touching content. A refusal returns HTTP 200 with
    # possibly empty content, so indexing content[0] unconditionally would crash
    # the run rather than degrading it.
    stop_reason = getattr(response, "stop_reason", None)
    if stop_reason == "refusal":
        details = getattr(response, "stop_details", None)
        category = getattr(details, "category", None) if details else None
        return _failed(week, f"model declined the request (category={category})")
    if stop_reason == "max_tokens":
        return _failed(week, "response hit max_tokens and is incomplete")

    blocks = getattr(response, "content", None) or []
    text = next(
        (getattr(b, "text", None) for b in blocks if getattr(b, "type", "") == "text"),
        None,
    )
    if not text:
        return _failed(week, f"no text content in response (stop={stop_reason})")

    try:
        content = parse_content(json.loads(text))
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        return _failed(week, f"unparseable response: {type(exc).__name__}: {exc}")

    now = datetime.now(UTC)
    return Article(
        week=week,
        model=getattr(response, "model", config.ARTICLE_MODEL),
        generated_at=now,
        content=content,
        # Content validation runs separately and replaces this outcome.
        validation=ValidationOutcome(passed=True, checked_at=now),
    )


def generate_article(report: PublishableReport, client: Any) -> Article:
    """Ask Claude for the week's column.

    Never raises on an upstream problem: every failure becomes an Article with
    `content=None` and a recorded reason, because FR-029 makes a missing article
    a degraded publish rather than a failed run.
    """
    return _request(
        report.week, SYSTEM_PROMPT, build_user_message(report), client
    )


def generate_draft_recap(
    report: PublishableReport, draft: DraftResults, client: Any
) -> Article:
    """Ask Claude for the one league-wide draft recap (FR-041).

    Takes the PUBLISHABLE report, not the internal one. FR-043 requires the
    report to be fully determined before any prose is generated -- which is a
    sequencing rule, not licence to hand the model the decomposition. The
    component metrics stay out of reach here by construction, enforced by the
    import check in `tests/unit/test_architecture.py`.

    Degrades exactly like the weekly column: an unusable response becomes an
    Article with `content=None`, and FR-048 makes that a page without an
    article section rather than a failed run.
    """
    return _request(
        report.week,
        DRAFT_SYSTEM_PROMPT,
        build_draft_user_message(report, draft),
        client,
    )
