"""Command-line entry point. The project's only external interface.

Exit codes (contracts/cli.md):

    0  success, including a correct no-op and a degraded (rankings-only) publish
    1  acquisition failure        -- nothing published
    2  report generation/validation failure -- nothing published
    3  render/HTML validation failure       -- nothing published
    4  publish failure                      -- previous site intact
    5  notification failure on a run that had something to report

Codes 1-4 all leave the previously published site live and untouched.
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
from datetime import date, datetime
from html import unescape
from pathlib import Path

from . import config
from .archive import serde
from .archive.store import ArchiveStore
from .article.generate import ArticleUnavailable  # noqa: F401 -- re-exported
from .article.providers import AnthropicProvider, ArticleProvider, OpenAIProvider
from .fetch.captured import CapturedProvider
from .fetch.projection_provider import ProjectionError
from .fetch.provider import ProviderError
from .fetch.yahoo import YahooProvider
from .models import PublishedPage, ValidationError
from .notify import GitHubIssueNotifier, Notification, NotifyError, NullNotifier
from .pipeline import LeagueSource, capture_source, execute, yahoo_source
from .publish import PublishError, StagedSite, publish, republish, resolve_repository
from .render.html import render_page
from .render.validate import PageInvalid, validate_page
from .schedule import build_plan

EXIT_OK = 0
EXIT_ACQUIRE = 1
EXIT_REPORT = 2
EXIT_RENDER = 3
EXIT_PUBLISH = 4
EXIT_NOTIFY = 5

log = logging.getLogger("ccsv_rumble")

DEFAULT_SEASON = "2026-27"
DEFAULT_SEASON_START = date(2026, 10, 20)


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _provider_from_env() -> YahooProvider:
    missing = [
        name
        for name in (
            "YAHOO_CLIENT_ID",
            "YAHOO_CLIENT_SECRET",
            "YAHOO_REFRESH_TOKEN",
            "YAHOO_LEAGUE_KEY",
        )
        if not os.environ.get(name)
    ]
    if missing:
        raise ProviderError(f"missing required environment variables: {missing}")
    return YahooProvider(
        client_id=os.environ["YAHOO_CLIENT_ID"],
        client_secret=os.environ["YAHOO_CLIENT_SECRET"],
        refresh_token=os.environ["YAHOO_REFRESH_TOKEN"],
        league_key=os.environ["YAHOO_LEAGUE_KEY"],
    )


def _rosters_dir(args: argparse.Namespace) -> Path:
    """`--rosters-dir`, else the `rosters/` directory beside `--rosters`.

    `data/rosters.csv` sits beside `data/rosters/`, so the default is the real
    daily files -- and a test that points `--rosters` at a temporary file never
    picks them up by accident.
    """
    explicit = getattr(args, "rosters_dir", None)
    return Path(explicit) if explicit else Path(args.rosters).parent / "rosters"


def _form_dir(args: argparse.Namespace) -> Path:
    """`--form-dir`, else the `form/` directory beside `--rosters`, for the
    same reason as `_rosters_dir`."""
    explicit = getattr(args, "form_dir", None)
    return Path(explicit) if explicit else Path(args.rosters).parent / "form"


def _league_source(args: argparse.Namespace) -> LeagueSource:
    """The one league data source for this run (FR-002, FR-003).

    The capture path never calls `_provider_from_env`: missing YAHOO_* variables
    are the normal state while the app awaits Yahoo's review, not an error.
    """
    if getattr(args, "source", "capture") == "yahoo":
        log.info("league source: yahoo")
        return yahoo_source(_provider_from_env())
    provider = CapturedProvider(
        Path(args.matchups),
        Path(args.rosters),
        season_start=DEFAULT_SEASON_START,
        allow_in_progress=getattr(args, "force", False),
        rosters_dir=_rosters_dir(args),
        form_dir=_form_dir(args),
    )
    log.info(
        "league source: capture (%s), weeks %s",
        args.matchups,
        provider.captured_weeks(),
    )
    return capture_source(provider)


def _article_provider(name: str) -> ArticleProvider | None:
    key = f"{name.upper()}_API_KEY"
    if not os.environ.get(key):
        log.info("%s not set; publishing rankings only", key)
        return None
    try:
        if name == "openai":
            import openai

            return OpenAIProvider(openai.OpenAI())
        import anthropic

        return AnthropicProvider(anthropic.Anthropic())
    except Exception as exc:
        log.warning("Cannot initialize %s (%s); publishing rankings only", name, type(exc).__name__)
        return None


def _notifier():
    repository = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GITHUB_TOKEN")
    if repository and token:
        return GitHubIssueNotifier(repository, token)
    log.info("GITHUB_REPOSITORY/GITHUB_TOKEN not set; notifications will not be sent")
    return NullNotifier()


def _notify_failure(message: str) -> None:
    """Report a run that published nothing and must not be silent (FR-038).

    Distinct from the pre-draft outcome, which is deliberately silent. A failed
    notification here is logged rather than raised: the run has already failed,
    and masking its cause with a second exception makes it harder to diagnose.
    """
    notification = Notification(run_failure=message)
    try:
        _notifier().send(notification)
    except NotifyError as exc:
        log.error("could not send failure notification: %s", exc)


def _store(root: Path | None = None) -> ArchiveStore:
    return ArchiveStore(root or Path("archive"))


# --- commands -----------------------------------------------------------------


def _scratch_archive(archive: Path) -> Path:
    """A throwaway copy of the archive, for a preview that must not persist.

    An in-progress week archived as week N would be superseded by the final
    capture only as a CORRECTION, and corrections are never republished -- so
    letting a preview touch the real archive would strand partial numbers on
    the published page for good.
    """
    import shutil
    import tempfile

    scratch = Path(tempfile.mkdtemp(prefix="ccsv-preview-")) / "archive"
    if archive.is_dir():
        shutil.copytree(archive, scratch)
    else:
        scratch.mkdir(parents=True)
    return scratch


def cmd_run(args: argparse.Namespace, *, dry_run: bool = False) -> int:
    if getattr(args, "force", False):
        if args.week is None:
            log.error("--force needs --week N: it applies to one named week")
            return EXIT_ACQUIRE
        if args.source != "capture":
            log.error("--force applies to --source capture only")
            return EXIT_ACQUIRE
        if dry_run:
            args.archive = _scratch_archive(args.archive)
            log.warning(
                "PREVIEW: week %s may be in progress; using a scratch archive at %s, "
                "the real archive is not written",
                args.week,
                args.archive,
            )
        else:
            log.warning(
                "FORCED: week %s may be in progress and will be archived and published. "
                "Its final capture will be a correction, which is never republished; "
                "rerun with --week %s after the week ends to replace the page.",
                args.week,
                args.week,
            )
    store = _store(args.archive)
    generated_at = datetime.now().astimezone().strftime("%Y-%m-%d")

    if args.from_archive:
        return _run_from_archive(args, store, generated_at, dry_run=True)

    # Plan BEFORE provider: week 0 is built from rosters and projections and
    # never touches the league API, so demanding credentials for it would block
    # the one path that works while the Yahoo app is pending approval.
    plan = build_plan(
        store,
        args.season,
        DEFAULT_SEASON_START,
        explicit_week=args.week,
        backfill=not args.no_backfill,
        recheck_weeks=args.recheck_weeks,
    )
    log.info(
        "plan: publish weeks %s; re-check %s",
        list(plan.weeks_to_publish),
        list(plan.recheck_weeks),
    )

    needs_league_data = any(w > 0 for w in (*plan.weeks_to_publish, *plan.recheck_weeks))
    source = None
    if needs_league_data:
        try:
            source = _league_source(args)
        except ProviderError as exc:
            log.error("%s", exc)
            _notify_failure(f"league data unavailable: {exc}")
            return EXIT_ACQUIRE
    else:
        log.info("week 0 only: no league data needed, using rosters and projections")

    try:
        result = execute(
            plan,
            source=source,
            store=store,
            article_provider=None if args.no_article else _article_provider(args.article_provider),
            generated_at=generated_at,
            projections_path=Path(args.projections),
            rosters_path=Path(args.rosters) if getattr(args, "rosters", None) else None,
            draft_results_path=(
                Path(args.draft_results)
                if getattr(args, "draft_results", None)
                else None
            ),
        )
    except ProjectionError as exc:
        # FR-038: projections unavailable, or coverage below either floor.
        # Publish nothing, leave the previous page live, exit non-zero, notify.
        # A ranking computed from mostly-missing inputs is a broken page, not a
        # degraded one -- so this is a failure, unlike the pre-draft case below.
        log.error("projection acquisition failed: %s", exc)
        _notify_failure(f"projections unavailable: {exc}")
        return EXIT_ACQUIRE
    except ProviderError as exc:
        # Notified like a projection failure: nothing was published, and a
        # defective capture is invisible on the page that stays live (FR-038).
        log.error("acquisition failed: %s", exc)
        _notify_failure(f"acquisition failed: {exc}")
        return EXIT_ACQUIRE
    except (ValidationError, ValueError) as exc:
        log.error("report generation failed: %s", exc)
        return EXIT_REPORT
    except PageInvalid as exc:
        log.error("render validation failed: %s", exc)
        return EXIT_RENDER

    if result.withheld is not None:
        # The THIRD outcome (FR-003, FR-004). Checked BEFORE `has_pages`, which
        # would otherwise report an undrafted league as a failure and exit 2 --
        # exactly what FR-004 forbids: "An undrafted league MUST NOT be reported
        # as a failure, and MUST NOT trigger a failure notification."
        #
        # info, not error. Exit zero. No notification. The reason is the only
        # signal a deliberately silent outcome has, so it is always logged.
        log.info(
            "publishing nothing: %s (%s). This is a normal state, not a failure.",
            result.withheld.state.value,
            result.withheld.reason,
        )
        return EXIT_OK

    if not result.has_pages:
        log.error("no pages were produced; publishing nothing")
        return EXIT_REPORT

    staged = StagedSite()
    for page in result.pages:
        staged.add_page(page)
    published_weeks = sorted(set(store.archived_weeks(args.season)) | set(result.weeks_published))
    staged.finalize(season=args.season, weeks=published_weeks)

    if dry_run:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        staged.write_to(out)
        log.info("dry run complete; wrote %s files to %s", len(staged.files), out)
        _report_summary(result)
        return EXIT_OK

    try:
        committed = publish(
            staged,
            repository=resolve_repository(os.environ.get("GITHUB_REPOSITORY")),
            branch=args.branch,
            token=os.environ.get("GITHUB_TOKEN"),
            commit_message=(
                f"Publish weeks {', '.join(str(w) for w in result.weeks_published)}"
            ),
        )
    except PublishError as exc:
        log.error("publish failed: %s", exc)
        return EXIT_PUBLISH

    log.info("published" if committed else "no changes; no commit created")
    _report_summary(result)

    if result.notification.has_content:
        try:
            _notifier().send(result.notification)
        except NotifyError as exc:
            # The page carries no sign of a degraded article (FR-030a), so an
            # unreported event is invisible. Do not call that a success.
            log.error("notification failed after publishing: %s", exc)
            return EXIT_NOTIFY

    return EXIT_OK


def _report_summary(result) -> None:
    log.info("weeks published: %s", result.weeks_published)
    if result.notification.backfilled_weeks:
        log.info("backfilled: %s", result.notification.backfilled_weeks)
    if result.notification.corrections:
        log.info("corrections: %s", result.notification.corrections)
    if result.notification.article_failures:
        log.info("article failures: %s", result.notification.article_failures)


def _run_from_archive(
    args: argparse.Namespace, store: ArchiveStore, generated_at: str, *, dry_run: bool
) -> int:
    """Validate against archived data with no network and no model."""
    weeks = store.archived_weeks(args.season)
    if args.week:
        weeks = [w for w in weeks if w <= args.week]
    if not weeks:
        log.error("no archived weeks for season %s", args.season)
        return EXIT_REPORT
    try:
        page = _render_archived(store, args.season, weeks[-1], generated_at, None)
    except (PageInvalid, ValidationError, ValueError) as exc:
        log.error("archive dry run failed: %s", exc)
        return EXIT_RENDER
    log.info("archive dry run OK for week %s (%s bytes)", page.week, len(page.html))
    return EXIT_OK


def _render_archived(
    store: ArchiveStore,
    season: str,
    week: int,
    generated_at: str,
    entry_id: str | None,
):
    """Rebuild one week's page from the archive. No network, no model."""
    from .pipeline import build_week_page

    weeks = [w for w in store.archived_weeks(season) if w <= week]
    history = [store.latest_entry(season, w) for w in weeks[:-1]]
    final = (
        store.entry(season, week, entry_id)
        if entry_id
        else store.latest_entry(season, week)
    )
    history.append(final)

    # The same history rule as `execute` (FR-022): week 0 is not a played week,
    # and week 1's movement is against week 0's PUBLISHED ranks.
    from .pipeline import carried_ranks, played

    results = played(history)
    previous_ranks = None
    if len(weeks) > 1:
        # The previous week's PUBLISHED ranks, exactly as `execute` carries
        # them; a recomputation only for a week that was never published.
        # previous_ranks only annotates movement -- it never influences the
        # computed ORDER -- so threading it week by week is unnecessary.
        previous_ranks = carried_ranks(store, season, weeks[-2], history[:-1], None)

    archived_article = store.read_article(season, week, final.entry_id)
    content = (
        archived_article.content
        if archived_article and archived_article.is_publishable
        else None
    )

    # Rebuild the ranking from ARCHIVED projections, never the live file.
    #
    # Without this, replay silently differs from what was published: the prior
    # changes the computed ORDER, so dropping it reproduces a different table.
    # Week 0 is worse than different -- its ranking never came from
    # `build_ranking` at all, so replay had no way to reproduce it.
    #
    # Reading the snapshot rather than data/projections.csv is also what makes
    # FR-013 true: a source that has since revised its numbers cannot alter an
    # already-published page.
    from .fetch.projection_provider import ProjectionError
    from .notify import Notification
    from .rank import draft_score as _ds
    from .rank import projected as _pg
    from .rank.events import derive_events
    from .rank.score import build_ranking as _br
    from .report import internal as _ir
    from .report import publishable as _pr

    archived_projections = store.read_projections(season, week, final.entry_id)
    draft_entries = None
    if archived_projections is not None and final.rosters:
        grid = _pg.build_projected_grid(final.rosters, archived_projections)
        draft_entries = _ds.score(grid)

    if week == 0:
        if draft_entries is None:
            raise ProjectionError(
                f"cannot replay {season} week 0: entry {final.entry_id} has no "
                "archived projection snapshot, so its ranking is unreproducible"
            )
        ranking = _ds.build_draft_ranking(draft_entries, week=week)
    else:
        prior = _ds.as_prior(draft_entries) if draft_entries else None
        ranking = _br(results, previous_ranks=previous_ranks, roster_prior=prior)
    events = derive_events(final, results[:-1], archived_projections)
    ir = _ir.build(
        season=season, week=week, entry_id=final.entry_id, ranking=ranking, events=events
    )

    # Presentation flags are properties of the RUN that published the page, not
    # of the snapshot -- a week published late carries a "published late" badge
    # forever. Recover them from the archived publishable report rather than
    # recomputing, or replay silently re-renders a backfilled week as current
    # and SC-005's byte-identity claim fails.
    archived_flags = store.read_publishable_raw(season, week, final.entry_id) or {}
    pr = _pr.build(
        internal=ir,
        history=history if week == 0 else results,
        is_projection=bool(archived_flags.get("is_projection", False)),
        is_current_week=bool(archived_flags.get("is_current_week", True)),
        is_provisional=bool(archived_flags.get("is_provisional", False)),
        # The chart's earlier weeks as archived, not re-read from the weeks'
        # own entries: a later correction must not redraw a published page.
        prior_ranks=serde.rank_history_from_list(archived_flags.get("rank_history", [])),
    )
    page = render_page(
        report=pr,
        image=store.read_image(season, week, final.entry_id),
        entry_id=final.entry_id,
        generated_at=generated_at,
        article=content,
        draft_algorithm_version=ranking.draft_algorithm_version,
    )
    validate_page(page)
    _ = Notification, build_week_page  # keep imports meaningful for callers
    return page


def _restyle_published(
    store: ArchiveStore, season: str, week: int, html: str
) -> PublishedPage:
    """Use the exact entry, algorithms and date readers saw, even after corrections."""
    provenance = re.search(
        r"<!-- provenance: entry=(entry-\d+) algorithm=([\w.-]+)"
        r"(?: draft-algorithm=([\w.-]+))? -->", html
    )
    updated = re.search(r'<p class="meta">Updated (\d{4}-\d{2}-\d{2})</p>', html)
    dateline = re.search(rf"{re.escape(season)} &middot; Week {week}\b", html)
    if not provenance or not updated or not dateline:
        raise PageInvalid(f"cannot verify published metadata for {season} week {week}")
    entry, algorithm, draft_algorithm = provenance.groups()
    raw = store.read_publishable_raw(season, week, entry)
    if not raw:
        raise PageInvalid(f"missing publishable.json for {season} week {week} {entry}")
    report = serde.publishable_from_dict(raw)
    if report.season != season or report.week != week or not report.teams:
        raise PageInvalid(f"invalid report for {season} week {week} {entry}")

    # A manually uploaded replay may have recalculated a different order
    # while retaining the same entry ID. Never silently undo that change.
    rows = re.findall(
        r'<th scope="row">(\d+)</th>\s*<td>([^<]*)</td>', html.partition("</table>")[0]
    )
    published = [(int(rank), unescape(name)) for rank, name in rows]
    if published != [(team.rank, team.team_name) for team in report.teams]:
        raise PageInvalid(f"published rankings differ from {season} week {week} {entry}")

    content = None
    if 'id="writeup-heading"' in html:
        article = store.read_article(season, week, entry)
        if not article or article.week != week or not article.is_publishable:
            raise PageInvalid(f"missing or invalid article for {season} week {week} {entry}")
        content = article.content
    page = render_page(
        report=report,
        image=store.read_image(season, week, entry),
        entry_id=entry,
        generated_at=updated.group(1),
        algorithm_version=algorithm,
        draft_algorithm_version=draft_algorithm or "",
        article=content,
    )
    validate_page(page)
    return page


def cmd_republish(args: argparse.Namespace) -> int:
    store = _store(args.archive)
    try:
        committed = republish(
            lambda week, html: _restyle_published(store, args.season, week, html),
            week=args.week,
            season=args.season,
            repository=resolve_repository(os.environ.get("GITHUB_REPOSITORY")),
            branch=args.branch,
            token=os.environ.get("GITHUB_TOKEN"),
        )
    except (PageInvalid, ValueError, KeyError, TypeError) as exc:
        log.error("cannot render archived page: %s", exc)
        return EXIT_RENDER
    except (PublishError, OSError) as exc:
        log.error("republish failed: %s", exc)
        return EXIT_PUBLISH
    log.info("republished" if committed else "no changes; no commit created")
    return EXIT_OK


def cmd_replay(args: argparse.Namespace) -> int:
    """Regenerate a past week from the archive. No network. No model."""
    store = _store(args.archive)
    entry_id = args.entry
    if args.latest:
        entry_id = None
    elif entry_id is None:
        entry_id = _published_entry_id(args) or None

    try:
        page = _render_archived(
            store, args.season, args.week, args.generated_at, entry_id
        )
    except (PageInvalid, ValidationError, ValueError) as exc:
        log.error("replay failed: %s", exc)
        return EXIT_RENDER

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    staged = StagedSite()
    staged.add_page(page)
    staged.write_to(out)
    log.info("replayed week %s from %s -> %s", page.week, page.entry_id, out / page.path)
    return EXIT_OK


def _published_entry_id(args: argparse.Namespace) -> str | None:
    """Read the entry_id recorded in the published page, if reachable."""
    if not args.against:
        return None
    candidate = Path(args.against) / f"week-{args.week:02d}.html"
    if not candidate.is_file():
        return None
    match = re.search(r"provenance: entry=(\S+)", candidate.read_text(encoding="utf-8"))
    return match.group(1) if match else None


def cmd_leagues(args: argparse.Namespace) -> int:
    """List the leagues this account can actually see, with their exact keys."""
    from .diagnose import explain_403, list_leagues

    try:
        provider = _provider_from_env()
    except ProviderError as exc:
        log.error("%s", exc)
        return EXIT_ACQUIRE

    try:
        leagues = list_leagues(provider)
    except ProviderError as exc:
        log.error("could not list leagues: %s", exc)
        return EXIT_ACQUIRE

    configured = os.environ.get("YAHOO_LEAGUE_KEY", "")
    if not leagues:
        log.error("Yahoo returned no NBA leagues for this account.")
    for league in leagues:
        marker = "  <-- YAHOO_LEAGUE_KEY" if league["league_key"] == configured else ""
        log.info(
            "%s  %s (%s season, %s teams, %s)%s",
            league["league_key"],
            league["name"] or "(unnamed)",
            league["season"] or "?",
            league["teams"] or "?",
            league["scoring"] or "?",
            marker,
        )

    for note in explain_403(configured, leagues):
        log.warning("%s", note)

    return EXIT_OK


def cmd_verify(args: argparse.Namespace) -> int:
    """Compare a replayed week byte-for-byte against what is published."""
    if not args.against:
        log.error("verify needs --against <path> to a checkout of the pages branch")
        return EXIT_RENDER
    published = Path(args.against) / f"week-{args.week:02d}.html"
    if not published.is_file():
        log.error("no published page at %s", published)
        return EXIT_RENDER

    store = _store(args.archive)
    entry_id = _published_entry_id(args)
    try:
        page = _render_archived(
            store, args.season, args.week, args.generated_at, entry_id
        )
    except (PageInvalid, ValidationError, ValueError) as exc:
        log.error("verify failed to render: %s", exc)
        return EXIT_RENDER

    if page.image is not None:
        image = published.with_suffix(".png")
        if not image.is_file() or image.read_bytes() != page.image:
            log.error("week %s artwork differs from what is published", args.week)
            return EXIT_RENDER
    if page.html == published.read_text(encoding="utf-8"):
        log.info("week %s matches what is published", args.week)
        return EXIT_OK
    log.error("week %s differs from what is published", args.week)
    return EXIT_RENDER


# --- argument parsing ----------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ccsv-rumble")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--season", default=DEFAULT_SEASON)
        p.add_argument("--archive", type=Path, default=Path("archive"))
        p.add_argument("--projections", default="data/projections.csv")
        # League data, separate from projections: a projections file cannot
        # express a rostered player who has no projection, and FR-025 needs
        # exactly those counted (research D12).
        p.add_argument("--rosters", default="data/rosters.csv")
        # Needed only by the week-0 recap. Absent is a normal state: the page
        # publishes the ranking and omits the article entirely (FR-049).
        p.add_argument("--draft-results", default="data/draft-results.csv")

    def league_source(p: argparse.ArgumentParser) -> None:
        # Where weeks >= 1 come from (contracts/cli.md). Capture by default:
        # the Yahoo app is gated behind Yahoo's review (specs/004, Decision).
        p.add_argument("--source", choices=("capture", "yahoo"), default="capture")
        # A directory of daily snapshots, YYYY-MM-DD.csv; a single file also works.
        p.add_argument("--matchups", default="data/matchups")
        # Daily roster files, diffed into transaction events (spec 007).
        p.add_argument("--rosters-dir", default=None)
        # xlift form files from tools/capture_form.py, read for slump events.
        p.add_argument("--form-dir", default=None)
        p.add_argument(
            "--force",
            action="store_true",
            help="rank --week N from its latest snapshot even if the week has not ended",
        )

    run = sub.add_parser("run", help="fetch, rank, write, and publish")
    common(run)
    league_source(run)
    run.add_argument("--week", type=int)
    run.add_argument("--no-backfill", action="store_true")
    run.add_argument("--recheck-weeks", type=int, default=None)
    run.add_argument("--branch", default=config.PUBLISH_BRANCH_DEFAULT)
    run.set_defaults(from_archive=False, out="build")

    dry = sub.add_parser("dry-run", help="everything except publishing")
    common(dry)
    league_source(dry)
    dry.add_argument("--week", type=int)
    dry.add_argument("--no-backfill", action="store_true")
    dry.add_argument("--recheck-weeks", type=int, default=None)
    dry.add_argument("--from-archive", action="store_true")
    for command in (run, dry):
        articles = command.add_mutually_exclusive_group()
        articles.add_argument("--no-article", action="store_true", help="skip article generation")
        articles.add_argument(
            "--article-provider", choices=("anthropic", "openai"), default="anthropic",
            help="write weekly columns and draft recaps with this provider (default: anthropic)",
        )
    dry.add_argument("--out", default="build")
    dry.set_defaults(branch=config.PUBLISH_BRANCH_DEFAULT)

    refresh = sub.add_parser("republish", help="rerender published pages from saved reports")
    refresh.add_argument("--season", default=DEFAULT_SEASON)
    refresh.add_argument("--archive", type=Path, default=Path("archive"))
    refresh.add_argument("--branch", default=config.PUBLISH_BRANCH_DEFAULT)
    target = refresh.add_mutually_exclusive_group(required=True)
    target.add_argument("--week", type=int, help="update one published week")
    target.add_argument("--all", action="store_true", help="update every published week and index")

    replay = sub.add_parser("replay", help="regenerate a past week from the archive")
    common(replay)
    replay.add_argument("--week", type=int, required=True)
    group = replay.add_mutually_exclusive_group()
    group.add_argument("--entry", help="render this specific archived entry")
    group.add_argument(
        "--latest",
        action="store_true",
        help="render the newest entry; output is NOT expected to match what was published",
    )
    replay.add_argument("--against", type=Path, default=None)
    replay.add_argument("--out", default="build")
    replay.add_argument("--generated-at", dest="generated_at", default="")

    sub.add_parser(
        "leagues",
        help="list the leagues this account can see, with their exact league keys",
    )

    verify = sub.add_parser("verify", help="compare a replay against the published page")
    common(verify)
    verify.add_argument("--week", type=int, required=True)
    verify.add_argument("--against", type=Path, required=True)
    verify.add_argument("--generated-at", dest="generated_at", default="")

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_logging()
    args = build_parser().parse_args(argv)
    if args.command == "run":
        return cmd_run(args, dry_run=False)
    if args.command == "dry-run":
        return cmd_run(args, dry_run=True)
    if args.command == "leagues":
        return cmd_leagues(args)
    if args.command == "republish":
        return cmd_republish(args)
    if args.command == "replay":
        return cmd_replay(args)
    if args.command == "verify":
        return cmd_verify(args)
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
