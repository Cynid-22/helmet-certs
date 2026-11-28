import argparse
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import truststore

from helmet_scraper.build import build
from helmet_scraper.fetching import Fetcher, PolitenessPolicy
from helmet_scraper.paths import ProjectPaths
from helmet_scraper.pipeline import extract_source, fetch_source
from helmet_scraper.site_data import export_site_data
from helmet_scraper.snapshots import SnapshotStore
from helmet_scraper.sources import ALL_SOURCES

EXIT_OK = 0
EXIT_SOURCE_ERRORS = 1
EXIT_NEEDS_REVIEW = 2
EXIT_INTERRUPTED = 130

MAX_LISTED_ISSUES = 15
PROGRESS_EVERY_PAGES = 10
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"
WAIT_POLL_SECONDS = 0.25

_log_lock = threading.RLock()


def _log(message: str = "") -> None:
    stamp = datetime.now().strftime(TIMESTAMP_FORMAT)
    with _log_lock:
        for line in message.splitlines() or [""]:
            print(f"{stamp} {line}", flush=True)


def _selected_sources(source_ids: list[str] | None):
    if not source_ids:
        return list(ALL_SOURCES.values())
    unknown = [source_id for source_id in source_ids if source_id not in ALL_SOURCES]
    if unknown:
        sys.exit(f"Unknown source(s): {', '.join(unknown)}. Known: {', '.join(ALL_SOURCES)}")
    return [ALL_SOURCES[source_id] for source_id in source_ids]


def _print_limited(prefix: str, lines: list[str]) -> None:
    for line in lines[:MAX_LISTED_ISSUES]:
        _log(f"  {prefix} {line}")
    if len(lines) > MAX_LISTED_ISSUES:
        _log(f"  ... and {len(lines) - MAX_LISTED_ISSUES} more")


def _print_progress(source_id: str, done: int, total: int) -> None:
    if done % PROGRESS_EVERY_PAGES == 0 or done == total:
        _log(f"  {source_id}: {done}/{total}")


def _fetch_one_source(
    source,
    store: SnapshotStore,
    paths: ProjectPaths,
    politeness: PolitenessPolicy,
    stop: threading.Event,
    missing_only: bool = False,
) -> bool:
    is_already_saved = (lambda url: store.latest(url) is not None) if missing_only else None
    try:
        with Fetcher(store, politeness) as fetcher:
            report = fetch_source(
                source, fetcher, paths, progress=_print_progress, should_stop=stop.is_set, is_already_saved=is_already_saved
            )
    except Exception as error:
        _log(f"[fetch] {source.source_id}: crashed: {type(error).__name__}: {error}")
        return False
    with _log_lock:
        already_saved = f", {report.already_saved} already saved" if report.already_saved else ""
        stopped = " (stopped early)" if report.stopped else ""
        _log(f"[fetch] {source.source_id}: {report.fetched}/{report.discovered} page(s){already_saved}{stopped}")
        _print_limited("ERROR", [f"{source.source_id}: {error}" for error in report.errors])
    return not report.errors


def run_fetch(
    sources, store: SnapshotStore, paths: ProjectPaths, workers: int | None = None, missing_only: bool = False
) -> bool:
    politeness = PolitenessPolicy()
    stop = threading.Event()
    worker_count = max(1, min(workers or len(sources), len(sources)))
    executor = ThreadPoolExecutor(max_workers=worker_count)
    futures = [executor.submit(_fetch_one_source, source, store, paths, politeness, stop, missing_only) for source in sources]
    try:
        _wait_until_done(futures)
    except KeyboardInterrupt:
        stop.set()
        _log("Stopping: each site finishes its current page, then everything is saved. Press Ctrl+C again to quit at once.")
        try:
            _wait_until_done(futures)
        except KeyboardInterrupt:
            _log("Quit at once. Pages already downloaded are kept.")
            os._exit(EXIT_INTERRUPTED)
        executor.shutdown(wait=True)
        raise
    executor.shutdown(wait=True)
    return all(future.result() for future in futures)


def _wait_until_done(futures) -> None:
    while not all(future.done() for future in futures):
        time.sleep(WAIT_POLL_SECONDS)


def run_extract(sources, store: SnapshotStore, paths: ProjectPaths) -> bool:
    ok = True
    for source in sources:
        report = extract_source(source, store, paths)
        status = "written" if report.written else "NOT written"
        _log(
            f"[extract] {source.source_id}: {report.pages} page(s), {report.claim_count} claim(s) "
            f"(previous {report.previous_claim_count}, carried forward {report.carried_forward_claims}), {status}"
        )
        _print_limited("SKIPPED", report.skipped_pages)
        _print_limited("FAILED", report.failed_pages)
        _print_limited(
            "REJECTED",
            [f"{claim.brand} / {claim.model} {claim.field}={claim.value}: {reason}" for claim, reason in report.rejected_claims],
        )
        _print_limited("WARNING possible boilerplate", report.repeated_evidence)
        _print_limited("WARNING not in model_lines (new model, or a colour variant?)", report.unmatched_models)
        _print_limited("ERROR", report.errors)
        ok &= report.written
    return ok


def run_build(paths: ProjectPaths, apply_review: bool = False) -> bool:
    report = build(paths, date.today(), apply_review)
    change_set = report.change_set
    _log(f"[build] {report.claim_count} claim(s) -> {report.helmet_count} helmet(s)")
    if report.is_initial_build:
        _log("  initial build")
    else:
        _log(f"  added {len(change_set.added)}, removed {len(change_set.removed)}, changed {len(change_set.changed)}")
    decision_state = "applied" if report.decisions_applied else "proposed, not applied (use review --apply)"
    _log(
        f"  merge review: {report.auto_distinct} different helmets, {report.auto_merged} safe merges ({decision_state}), "
        f"{len(report.needs_human)} need a human"
    )
    _log(f"  helmets with conflicts: {report.helmets_with_conflicts}")
    if change_set.needs_review:
        _log("  NEEDS REVIEW: helmets or certifications were removed; see data/changelog.md")
    return not change_set.needs_review


def run_models(sources, store: SnapshotStore, paths: ProjectPaths) -> bool:
    from helmet_scraper.models import describe_models

    for source in sources:
        if not source.source_id.startswith("maker-"):
            continue
        for line in describe_models(source, store, paths):
            _log(line)
    return True


def _run(args: argparse.Namespace) -> int:
    paths = ProjectPaths()
    store = SnapshotStore(paths.snapshots)
    sources = _selected_sources(getattr(args, "sources", None))
    _log(f"[start] {args.command}")

    sources_ok = True
    build_ok = True
    if args.command == "models":
        run_models(sources, store, paths)
    if args.command in ("fetch", "run"):
        sources_ok &= run_fetch(
            sources, store, paths, getattr(args, "workers", None), getattr(args, "missing_only", False)
        )
    if args.command in ("extract", "run"):
        sources_ok &= run_extract(sources, store, paths)
    if args.command in ("build", "run", "review"):
        build_ok = run_build(paths, apply_review=args.command == "run" or getattr(args, "apply", False))
    if args.command in ("build", "run", "review", "site"):
        _log(f"  site data: {export_site_data(paths)}")
    _log(f"[done] {args.command}")

    if not sources_ok:
        return EXIT_SOURCE_ERRORS
    if not build_ok:
        return EXIT_NEEDS_REVIEW
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    truststore.inject_into_ssl()
    parser = argparse.ArgumentParser(prog="helmet-scraper")
    subcommands = parser.add_subparsers(dest="command", required=True)
    for name in ("fetch", "extract", "run"):
        subcommand = subcommands.add_parser(name)
        subcommand.add_argument("--source", action="append", dest="sources", help="source id; repeatable")
        if name != "extract":
            subcommand.add_argument(
                "--workers", type=int, help="sources fetched at once (default: one per source); requests per site stay throttled"
            )
            subcommand.add_argument(
                "--missing-only", action="store_true", help="skip pages that already have a saved snapshot, whatever their date"
            )
    subcommands.add_parser("build")
    subcommands.add_parser("site", help="write docs/data/helmets.json for the website from data/helmets.json")
    models_command = subcommands.add_parser("models", help="show model names per manufacturer site and suggest model_lines")
    models_command.add_argument("--source", action="append", dest="sources", help="source id; repeatable")
    review_command = subcommands.add_parser("review", help="classify similar model names and rebuild")
    review_command.add_argument("--apply", action="store_true", help="save the automatic decisions to data/overrides")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    try:
        return _run(args)
    except KeyboardInterrupt:
        _log("[stopped] Pages already downloaded are kept. Run: helmet-scraper extract, then helmet-scraper review --apply")
        return EXIT_INTERRUPTED


if __name__ == "__main__":
    sys.exit(main())
