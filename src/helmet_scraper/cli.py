import argparse
import json
import os
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

import truststore

from helmet_scraper.build import build
from helmet_scraper.fetching import Fetcher, PolitenessPolicy
from helmet_scraper.fileio import write_text_atomic
from helmet_scraper.paths import ProjectPaths
from helmet_scraper.pipeline import extract_source, fetch_source
from helmet_scraper.research import TASK_KINDS, AttemptLedger, add_findings, probe_page, write_target_tasks, write_tasks
from helmet_scraper.sources.research import load_research_sites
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
DEFAULT_TASKS_DIR = "private/ai-notes/research/tasks"
DEFAULT_ATTEMPTED_LEDGER = "private/ai-notes/research/attempted.json"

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
        unverified = getattr(source, "unverified", None)
        if unverified:
            _print_limited("UNVERIFIED", unverified)
            _write_unverified(paths, unverified)
            unverified.clear()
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


def _write_unverified(paths: ProjectPaths, lines: list[str]) -> None:
    write_text_atomic(paths.review / "research_unverified.json", json.dumps(sorted(lines), indent=1, ensure_ascii=False) + "\n")


def run_research(args: argparse.Namespace, paths: ProjectPaths) -> bool:
    if args.action == "probe":
        render_hosts = frozenset(domain for site in load_research_sites(paths) if site.render for domain in site.domains)
        with tempfile.TemporaryDirectory() as scratch, Fetcher(SnapshotStore(Path(scratch))) as fetcher:
            for url in args.urls:
                for line in probe_page(fetcher, url, args.links, render_hosts, args.text):
                    print(line, flush=True)
        return True
    if args.action == "targets":
        written, stats = write_target_tasks(paths, Path(args.file), Path(args.out), args.per_task)
        _log(
            f"[research] {stats['targets']} target(s): {stats['not_in_database']} not in the database, "
            f"{stats['rows_complete']} of {stats['rows']} market row(s) complete; {len(written)} task file(s) in {args.out}"
        )
        return True
    if args.action == "tasks":
        out_dir = Path(args.out or f"{DEFAULT_TASKS_DIR}/{args.kind}")
        ledger = AttemptLedger.load(Path(args.attempted))
        try:
            written = write_tasks(
                paths, args.kind, out_dir, ledger, args.per_task, args.max_tasks, args.include_attempted,
                Path(args.groups) if args.groups else None, args.max_per_brand,
            )
        except ValueError as error:
            sys.exit(str(error))
        _log(f"[research] {len(written)} {args.kind} task file(s) in {out_dir}")
        return True
    report = add_findings(paths, [Path(name) for name in args.files])
    _log(f"[research] {report.files} file(s): {report.leads_added} lead(s) added, {report.leads_updated} updated")
    _print_limited("SITE ADDED", report.sites_added)
    _print_limited("SITE NEEDS REVIEW (add to config/research_sites.json by hand)", report.sites_to_review)
    _print_limited("REJECTED", report.rejected)
    if report.disputes:
        disputes_path = Path(args.disputes)
        write_text_atomic(disputes_path, json.dumps(report.disputes, indent=1, ensure_ascii=False) + "\n")
        _log(f"  {len(report.disputes)} reported disagreement(s) with stored values written to {disputes_path}")
    if report.parser_notes:
        notes_path = Path(args.parser_notes)
        write_text_atomic(notes_path, json.dumps(report.parser_notes, indent=1, ensure_ascii=False) + "\n")
        _log(f"  {len(report.parser_notes)} note(s) on wording the parsers miss written to {notes_path}")
    _log("  next: helmet-scraper run --source research")
    return True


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
    if args.command == "research":
        run_research(args, paths)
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
    research_command = subcommands.add_parser("research", help="gap tasks for research agents, and adding their findings as leads")
    research_actions = research_command.add_subparsers(dest="action", required=True)
    tasks_command = research_actions.add_parser("tasks", help="write task files for research agents")
    tasks_command.add_argument(
        "kind",
        nargs="?",
        default="gaps",
        choices=TASK_KINDS,
        help="gaps: no official page; quotes: official page with fields unread; weights: FIM or Snell mark, no weight; "
        "catalog: models an official site sells that the database lacks; discover: new brands per country group",
    )
    tasks_command.add_argument("--out", help=f"folder for the task files (default: {DEFAULT_TASKS_DIR}/<kind>)")
    tasks_command.add_argument("--per-task", type=int, help="helmets, sites or groups per task file")
    tasks_command.add_argument("--max-tasks", type=int, help="write at most this many task files")
    tasks_command.add_argument("--groups", help="discover: JSON list of {id, region, markets, examples, certs}")
    tasks_command.add_argument("--max-per-brand", type=int, help="gaps, quotes, weights: at most this many helmets per brand")
    tasks_command.add_argument(
        "--attempted", default=DEFAULT_ATTEMPTED_LEDGER, help="ledger of helmets and sites already given to agents"
    )
    tasks_command.add_argument("--include-attempted", action="store_true", help="also hand out what the ledger lists")
    probe_command = research_actions.add_parser("probe", help="fetch pages and print their heading and the values the parsers find")
    probe_command.add_argument("urls", nargs="+", help="page or sitemap URLs")
    probe_command.add_argument("--links", action="store_true", help="also list the page's links on the same site")
    probe_command.add_argument("--text", action="store_true", help="also print the page text that quotes are matched against")
    targets_command = research_actions.add_parser("targets", help="match a list of models to the database and write task files")
    targets_command.add_argument("file", help="JSON list of {brand, model, type}")
    targets_command.add_argument("--out", default="private/ai-notes/research/top", help="folder for the task files")
    targets_command.add_argument("--per-task", type=int, default=6, help="models per task file")
    add_command = research_actions.add_parser("add", help="check findings files and save them as leads to verify")
    add_command.add_argument("files", nargs="+", help="findings JSON files")
    add_command.add_argument(
        "--disputes", default="private/ai-notes/research/disputes.json", help="where to write reported disagreements"
    )
    add_command.add_argument(
        "--parser-notes", default="private/ai-notes/research/parser_notes.json", help="where to write notes on page wording"
    )
    review_command = subcommands.add_parser("review", help="classify similar model names and rebuild")
    review_command.add_argument("--apply", action="store_true", help="save the automatic decisions to data/overrides")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    try:
        return _run(args)
    except KeyboardInterrupt:
        _log("[stopped] Pages already downloaded are kept. Run: helmet-scraper extract, then helmet-scraper review --apply")
        return EXIT_INTERRUPTED


if __name__ == "__main__":
    sys.exit(main())
