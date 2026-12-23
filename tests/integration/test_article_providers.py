"""Exercise the OpenAI SDK through an offline HTTP transport."""

import json
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock

import anthropic
import httpx
import openai
import pytest

from ccsv_rumble import cli, config
from ccsv_rumble.archive.store import ArchiveStore
from ccsv_rumble.article.prompt import OUTPUT_SCHEMA
from ccsv_rumble.article.providers import AnthropicProvider, OpenAIProvider
from ccsv_rumble.pipeline import execute
from ccsv_rumble.schedule import RunPlan
from tests.conftest import DISPLAY_NAMES, write_draft_csv, write_rosters_csv
from tests.integration.conftest import FakeAnthropic, FakeProvider

SEASON = "2026-27"
DATE = "2026-10-27"


@pytest.mark.parametrize("command", ["run", "dry-run"])
def test_provider_selection(command, monkeypatch):
    constructors = [Mock(), Mock()]
    monkeypatch.setattr(anthropic, "Anthropic", constructors[0])
    monkeypatch.setattr(openai, "OpenAI", constructors[1])
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    parser = cli.build_parser()
    name = parser.parse_args([command, "--article-provider", "openai"]).article_provider
    assert cli._article_provider(name) is None
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    assert isinstance(cli._article_provider(name), OpenAIProvider)
    constructors[0].assert_not_called()
    assert isinstance(
        cli._article_provider(parser.parse_args([command]).article_provider), AnthropicProvider
    )
    for constructor in constructors:
        constructor.assert_called_once()


@pytest.fixture
def responses(monkeypatch):
    requests = []
    replies = []

    def respond(request):
        requests.append(json.loads(request.content))
        reply = replies.pop(0)
        if reply == "error":
            return httpx.Response(400, json={"error": {"message": "private details"}})
        body = {"status": "completed", "model": "returned-model", "output": []}
        if reply == "truncated":
            body.update(status="incomplete", incomplete_details={"reason": "max_output_tokens"})
        else:
            block = (
                {"type": "refusal", "refusal": "declined"}
                if reply == "refusal"
                else {"type": "output_text", "text": reply, "annotations": []}
            )
            body["output"] = [{"type": "message", "role": "assistant", "content": [block]}]
        return httpx.Response(200, json=body)

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    with openai.OpenAI(http_client=httpx.Client(transport=httpx.MockTransport(respond))) as client:
        monkeypatch.setattr(openai, "OpenAI", lambda: client)
        yield cli._article_provider("openai"), requests, replies


def run_weeks(tmp_path, provider, weeks):
    store = ArchiveStore(tmp_path / "archive")
    result = execute(
        RunPlan(SEASON, weeks, (), weeks[-1]),
        provider=FakeProvider(),
        store=store,
        article_provider=provider,
        generated_at=DATE,
        projections_path=tmp_path / "missing.csv",
    )
    return result, store


@pytest.mark.parametrize("week", [0, 1])
def test_same_prompt_and_offline_archive(
    week, tmp_path, responses, fake_snapshot_builder, monkeypatch
):
    def run(provider, name):
        if week:
            return run_weeks(tmp_path / name, provider, (1,))
        store = ArchiveStore(tmp_path / name)
        result = execute(
            RunPlan(SEASON, (), (), 0),
            provider=FakeProvider(),
            store=store,
            article_provider=provider,
            generated_at=DATE,
            projections_path=Path("tests/fixtures/projections-valid.csv"),
            rosters_path=write_rosters_csv(tmp_path / "rosters.csv", team_names=DISPLAY_NAMES),
            draft_results_path=write_draft_csv(tmp_path / "draft.csv", team_names=DISPLAY_NAMES),
        )
        return result, store

    reference = FakeAnthropic(behavior="ok" if week else "recap")
    original, archive = run(reference, "original")
    assert original.pages[0].has_article
    article = archive.read_article(SEASON, week, original.pages[0].entry_id)
    assert article.model == reference.model
    provider, requests, replies = responses
    replies.append(json.dumps(asdict(article.content)))
    result, store = run(provider, "openai")
    page = result.pages[0]
    assert page.has_article
    assert store.read_article(SEASON, week, page.entry_id).model == "returned-model"
    (request,) = requests
    assert request["model"] == config.OPENAI_ARTICLE_MODEL
    assert request["instructions"] == reference.systems[0]
    assert request["input"] == reference.prompts[0]
    assert request["text"]["format"]["schema"] == OUTPUT_SCHEMA
    assert request["text"]["format"]["strict"] is True
    assert request["store"] is False
    monkeypatch.delenv("OPENAI_API_KEY")
    assert cli._render_archived(store, SEASON, week, DATE, entry_id=None).html == page.html
    assert cli._restyle_published(store, SEASON, week, page.html).html == page.html
    assert len(requests) == 1


@pytest.mark.parametrize(
    "failure",
    [
        "error",
        "refusal",
        "truncated",
        "",
        "{",
        "{}",
        '{"headline":"a","intro":"b","outro":"c","team_notes":'
        '[{"team_id":"1","prose":"Quiet.","attributed_event_ids":[{}]}]}',
        '{"headline":"a","intro":"b","outro":"c","team_notes":[]}',
    ],
)
def test_failed_week_does_not_block_backfill(failure, tmp_path, responses, fake_snapshot_builder):
    provider, requests, replies = responses
    attempts = 2 if failure == "truncated" else 1
    replies.extend([failure] * attempts)
    original, archive = run_weeks(tmp_path / "reference", FakeAnthropic(), (1, 2))
    article = archive.read_article(SEASON, 2, original.pages[1].entry_id)
    replies.append(json.dumps(asdict(article.content)))
    result, _ = run_weeks(tmp_path, provider, (1, 2))
    assert [p.has_article for p in result.pages] == [False, True]
    assert len(requests) == attempts + 1
    assert len(result.notification.article_failures) == 1
    assert "private details" not in result.notification.article_failures[0]
