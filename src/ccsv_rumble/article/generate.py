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
from .providers import ArticleProvider, ArticleResponseError, TokenLimitReached


class ArticleUnavailable(RuntimeError):
    """Generation failed. Handled as a degraded publish, never as a crash."""


_NOTE_HEADING_RE = re.compile(r"^\d+\.\s+[^—–]*\([^()]*\)\s*[—–]\s*")


def _failed(week: int, reason: str, model: str) -> Article:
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


def _event_ids(values: Any) -> tuple[str, ...]:
    # Validation compares these IDs as a set. Reject malformed values before that step.
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        raise TypeError("attributed_event_ids must be an array of strings")
    return tuple(values)


def parse_content(payload: dict[str, Any]) -> ArticleContent:
    return ArticleContent(
        headline=str(payload["headline"]).strip(),
        intro=str(payload["intro"]).strip(),
        outro=str(payload["outro"]).strip(),
        team_notes=tuple(
            TeamNote(
                team_id=str(note["team_id"]).strip(),
                prose=_note_prose(note["prose"]),
                attributed_event_ids=_event_ids(note.get("attributed_event_ids", [])),
            )
            for note in payload["team_notes"]
            # The model has trailed off into an empty extra note (`"t.05 "`, no
            # prose). It says nothing to publish, and a real team left blank
            # still fails validation as "teams with no note".
            if _note_prose(note["prose"])
        ),
    )


def _request(week: int, system: str, user: str, provider: ArticleProvider) -> Article:
    """One model call, with every failure turned into an unpublishable Article.

    Shared by the weekly column and the week-0 draft recap: they differ only in
    the two prompt strings. The error handling below is the whole reason an
    article failure degrades one page instead of failing the run, so having it
    in one place matters more than the small amount of code it saves.
    """
    # A finished week-0 article is ~3k tokens, so a response that exhausts the
    # budget is a one-off runaway, not a size problem. Retry once before degrading.
    for attempt in range(2):
        try:
            response = provider.generate(system, user, OUTPUT_SCHEMA, config.ARTICLE_MAX_TOKENS)
            break
        except TokenLimitReached:
            if attempt:
                return _failed(week, "response hit max_tokens and is incomplete", provider.model)
        except ArticleResponseError as exc:
            return _failed(week, str(exc), provider.model)
        except Exception as exc:
            # SDK error bodies can contain credentials or prompt excerpts.
            return _failed(week, f"article request failed ({type(exc).__name__})", provider.model)

    if not response.text:
        return _failed(week, "no text content in response", response.model)
    try:
        content = parse_content(json.loads(response.text))
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as exc:
        return _failed(week, f"unparseable response: {type(exc).__name__}: {exc}", response.model)

    now = datetime.now(UTC)
    return Article(
        week=week,
        model=response.model,
        generated_at=now,
        content=content,
        # Content validation runs separately and replaces this outcome.
        validation=ValidationOutcome(passed=True, checked_at=now),
    )


def generate_article(report: PublishableReport, provider: ArticleProvider) -> Article:
    """Generate the week's column.

    Never raises on an upstream problem: every failure becomes an Article with
    `content=None` and a recorded reason, because FR-029 makes a missing article
    a degraded publish rather than a failed run.
    """
    return _request(report.week, SYSTEM_PROMPT, build_user_message(report), provider)


def generate_draft_recap(
    report: PublishableReport, draft: DraftResults, provider: ArticleProvider
) -> Article:
    """Generate the one league-wide draft recap (FR-041).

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
        provider,
    )
