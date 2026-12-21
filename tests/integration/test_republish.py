"""Republish against a local Git remote with only public reports and articles."""

import json
from pathlib import Path

import pytest

from ccsv_rumble.archive.store import ArchiveStore
from ccsv_rumble.cli import EXIT_PUBLISH, EXIT_RENDER, main
from ccsv_rumble.pipeline import execute
from ccsv_rumble.publish import StagedSite, _git, publish
from ccsv_rumble.schedule import RunPlan
from tests.integration.conftest import FakeAnthropic, FakeProvider

SEASON = "2026-27"


@pytest.fixture
def site(tmp_path: Path, monkeypatch, fake_snapshot_builder):
    remote = tmp_path / "remote.git"
    _git(["init", "--bare", "-b", "pages", str(remote)], tmp_path)
    monkeypatch.setenv("GITHUB_REPOSITORY", "test/site")
    monkeypatch.setattr("ccsv_rumble.publish._remote_url", lambda *_: str(remote))
    store = ArchiveStore(tmp_path / "archive")
    result = execute(
        RunPlan(SEASON, (1, 2, 3), (), 3),
        provider=FakeProvider(),
        store=store,
        anthropic_client=FakeAnthropic(),
        generated_at="2026-11-08",
        projections_path=tmp_path / "missing.csv",
    )
    staged = StagedSite()
    expected = {}
    for page in result.pages:
        assert page.has_article
        expected[page.path] = page.html.replace(" algorithm=v1 ", " algorithm=old ")
        staged.files[page.path] = expected[page.path].replace(">Rankings</h2>", ">Old</h2>")
        # No inputs for a replay, plus a newer correction without a public report.
        store.paths(SEASON, page.week, page.entry_id).snapshot.unlink()
        store.create_entry(SEASON, page.week, "entry-002")
    staged.files["index.html"] = "old index"
    staged.files["CNAME"] = "example.org"
    publish(staged, repository="test/site", branch="pages", token=None, commit_message="seed")
    return remote, expected, ["republish", "--archive", str(store.root)]


def test_republish_one_then_all(site):
    remote, expected, args = site

    def read(path):
        return _git(["show", f"pages:{path}"], remote)

    assert main([*args, "--week", "2"]) == 0
    assert read("week-02.html") == expected["week-02.html"]
    assert ">Old</h2>" in read("week-01.html")
    assert read("index.html") == "old index"
    assert main([*args, "--all"]) == 0
    for path, html in expected.items():
        assert read(path) == html
        assert path in read("index.html")
    assert read("CNAME") == "example.org"
    assert main([*args, "--all"]) == 0
    assert _git(["rev-list", "--count", "pages"], remote).strip() == "3"


@pytest.mark.parametrize("missing", ["article.json", "publishable.json"])
def test_missing_archive_stops_entire_push(site, missing):
    remote, _, args = site
    (Path(args[-1]) / SEASON / "week-03" / "entry-001" / missing).unlink()
    assert main([*args, "--all"]) == EXIT_RENDER
    assert _git(["rev-list", "--count", "pages"], remote).strip() == "1"


def test_unpublished_week_is_not_added(site):
    remote, _, args = site
    assert main([*args, "--week", "4"]) == EXIT_PUBLISH
    assert _git(["rev-list", "--count", "pages"], remote).strip() == "1"


def test_republish_refuses_to_change_published_rankings(site):
    remote, _, args = site
    path = Path(args[-1]) / SEASON / "week-02" / "entry-001" / "publishable.json"
    report = json.loads(path.read_text())
    report["teams"][0], report["teams"][1] = report["teams"][1], report["teams"][0]
    path.write_text(json.dumps(report))
    assert main([*args, "--week", "2"]) == EXIT_RENDER
    assert _git(["rev-list", "--count", "pages"], remote).strip() == "1"


def test_republish_includes_only_the_published_entry_image(site):
    import base64
    import subprocess

    remote, _, args = site
    archive = Path(args[-1]) / SEASON
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUB"
        "AScY42YAAAAASUVORK5CYII="
    )
    (archive / "week-02/entry-001/image.png").write_bytes(png)
    (archive / "week-03/entry-002/image.png").write_bytes(png)
    assert main([*args, "--all"]) == 0
    html = _git(["show", "pages:week-02.html"], remote)
    assert html.index('<img src="week-02.png"') < html.index('id="standings-heading"')
    assert "<img" not in _git(["show", "pages:week-03.html"], remote)
    assert subprocess.check_output(["git", "show", "pages:week-02.png"], cwd=remote) == png

    # Publishing another week through the normal pipeline must retain the PNG.
    staged = StagedSite(files={"week-04.html": "new week"})
    publish(staged, repository="test/site", branch="pages", token=None, commit_message="next")
    assert subprocess.check_output(["git", "show", "pages:week-02.png"], cwd=remote) == png
