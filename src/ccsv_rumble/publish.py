"""Publishing: stage every week, diff, then ONE commit and ONE push.

Two rules from Principle II shape this module:

  All-or-nothing. Every week a run produced is staged before anything is pushed,
  so a partial backfill is never visible. A failure before this point publishes
  nothing and leaves the previous site live.

  No commit when unchanged. A run whose staged output is byte-identical to what
  is published must not create a commit, or the publish branch accrues an empty
  commit every week forever.

The target is a BRANCH of this same repository, not a separate repo, so the
Actions-provided GITHUB_TOKEN suffices -- there is no stored PAT to rotate.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from .models import PublishedPage
from .render.html import render_index, robots_txt

#: A published week page, e.g. `week-00.html`. See `render.html.page_filename`.
_WEEK_PAGE = re.compile(r"week-\d{2}\.html")


_AUTHOR_NAME = "github-actions[bot]"
_AUTHOR_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"


class PublishError(RuntimeError):
    pass


@dataclass
class StagedSite:
    """The complete site content for this run, keyed by published path."""

    files: dict[str, str | bytes] = field(default_factory=dict)

    def add_page(self, page: PublishedPage) -> None:
        self.files[page.path] = page.html
        if page.image is not None:
            self.files[Path(page.path).with_suffix(".png").name] = page.image

    def write_to(self, directory: Path) -> None:
        for relative, content in sorted(self.files.items()):
            target = directory / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                target.write_bytes(content)
            else:
                target.write_text(content, encoding="utf-8")

    def finalize(self, *, season: str, weeks: Sequence[int]) -> None:
        self.files["index.html"] = render_index(season=season, weeks=weeks)
        self.files["robots.txt"] = robots_txt()
        # Disable Jekyll so files beginning with _ are served verbatim.
        self.files.setdefault(".nojekyll", "")


def _git(args: Sequence[str], cwd: Path) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        # Clone arguments can include the GitHub token in the remote URL.
        detail = result.stderr.strip() or result.stdout.strip()
        detail = re.sub(r"https://[^/\s]+@", "https://", detail)
        raise PublishError(f"git {args[0]} failed ({result.returncode}): {detail}")
    return result.stdout


def resolve_repository(explicit: str | None, cwd: Path | None = None) -> str:
    """`owner/name` of the repository to publish to.

    Actions sets GITHUB_REPOSITORY; a local run does not, so fall back to the
    GitHub `origin` of the checkout we are running from. Without either, the
    remote URL would degrade to `https://github.com/.git` and fail only at push.
    """
    if explicit:
        return explicit
    try:
        origin = _git(["remote", "get-url", "origin"], cwd=cwd or Path.cwd()).strip()
    except PublishError:
        origin = ""
    match = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", origin)
    if match:
        return match.group(1)
    raise PublishError(
        "no repository to publish to: set GITHUB_REPOSITORY=owner/name "
        "or run from a checkout whose origin is on github.com"
    )


def _remote_url(repository: str, token: str | None) -> str:
    if token:
        return f"https://x-access-token:{token}@github.com/{repository}.git"
    return f"https://github.com/{repository}.git"


def publish(
    staged: StagedSite,
    *,
    repository: str,
    branch: str,
    token: str | None,
    commit_message: str,
    author_name: str = _AUTHOR_NAME,
    author_email: str = _AUTHOR_EMAIL,
    workdir: Path | None = None,
) -> bool:
    """Push the staged site. Returns True if a commit was created.

    Returns False -- without erroring -- when the staged output matches what is
    already published.
    """
    temp_root = Path(tempfile.mkdtemp(prefix="ccsv-publish-")) if workdir is None else workdir
    checkout = temp_root / "site"
    try:
        url = _remote_url(repository, token)
        try:
            _git(
                ["clone", "--depth", "1", "--branch", branch, url, str(checkout)],
                cwd=temp_root,
            )
        except PublishError:
            # The branch does not exist yet -- create it as an orphan.
            checkout.mkdir(parents=True, exist_ok=True)
            _git(["init", "-q", "-b", branch], cwd=checkout)
            _git(["remote", "add", "origin", url], cwd=checkout)

        # Replace tracked content wholesale so a removed page actually disappears
        # -- EXCEPT week pages this run did not stage. A run stages only the
        # weeks it published, so wiping them deleted every earlier week from the
        # site while the index still linked to them.
        for existing in checkout.iterdir():
            if existing.name == ".git":
                continue
            # Keep prior weeks' artwork with their HTML.
            owner = existing.with_suffix(".html").name
            if (existing.suffix in {".png", ".html"} and _WEEK_PAGE.fullmatch(owner)
                    and owner not in staged.files):
                continue
            if existing.is_dir():
                shutil.rmtree(existing)
            else:
                existing.unlink()

        staged.write_to(checkout)
        return _commit_and_push(checkout, branch, commit_message, author_name, author_email)
    finally:
        if workdir is None:
            shutil.rmtree(temp_root, ignore_errors=True)


def _commit_and_push(
    checkout: Path, branch: str, commit_message: str, author_name: str, author_email: str
) -> bool:
    _git(["add", "-A"], cwd=checkout)
    status = _git(["status", "--porcelain"], cwd=checkout).strip()
    if not status:
        return False
    _git(["-c", f"user.name={author_name}", "-c", f"user.email={author_email}",
          "commit", "-q", "-m", commit_message], cwd=checkout)
    _git(["push", "origin", f"HEAD:{branch}"], cwd=checkout)
    return True


def republish(
    render_week: Callable[[int, str], PublishedPage],
    *,
    week: int | None,
    season: str,
    repository: str,
    branch: str,
    token: str | None,
) -> bool:
    """Update only existing pages in the same checkout used to identify them."""
    with tempfile.TemporaryDirectory(prefix="ccsv-republish-") as root:
        checkout = Path(root) / "site"
        url = _remote_url(repository, token)
        _git(["clone", "--depth", "1", "--branch", branch, url, str(checkout)], cwd=Path(root))
        weeks = sorted(
            int(path.stem[5:]) for path in checkout.iterdir() if _WEEK_PAGE.fullmatch(path.name)
        )
        if not weeks or (week is not None and week not in weeks):
            raise PublishError(f"no matching published weeks on {branch}")
        selected = weeks if week is None else [week]
        staged = StagedSite()
        for number in selected:
            path = checkout / f"week-{number:02d}.html"
            page = render_week(number, path.read_text(encoding="utf-8"))
            staged.add_page(page)
        if week is None:
            staged.files["index.html"] = render_index(season=season, weeks=weeks)
        staged.write_to(checkout)
        return _commit_and_push(
            checkout, branch, f"Republish weeks {', '.join(map(str, selected))}",
            _AUTHOR_NAME, _AUTHOR_EMAIL,
        )
