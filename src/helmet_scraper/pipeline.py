import json
import threading
from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from helmet_scraper.certifications import CERTIFICATIONS_BY_ID
from helmet_scraper.claims import Claim, ClaimField, read_claims, split_rating_value, write_claims
from helmet_scraper.fetching import FetchBlockedByRobots, FetchFailed, Fetcher, FetchTarget
from helmet_scraper.fileio import write_text_atomic
from helmet_scraper.paths import ProjectPaths
from helmet_scraper.snapshots import SnapshotStore
from helmet_scraper.sources.base import NotAHelmetPage, Source, check_snippets

MAX_CLAIM_DROP_FRACTION = 0.3
MAX_FAILED_PAGE_FRACTION = 0.05
BOILERPLATE_MIN_PAGES = 5
BOILERPLATE_MIN_SHARE = 0.5
BOILERPLATE_MIN_SNIPPET_LENGTH = 40
DISCOVERY_DIRECTORY_NAME = "discovery"
MAX_PARALLEL_HOSTS = 8


@dataclass
class FetchReport:
    source_id: str
    discovered: int = 0
    fetched: int = 0
    already_saved: int = 0
    stopped: bool = False
    errors: list[str] = field(default_factory=list)


@dataclass
class ExtractReport:
    source_id: str
    pages: int = 0
    skipped_pages: list[str] = field(default_factory=list)
    failed_pages: list[str] = field(default_factory=list)
    claim_count: int = 0
    previous_claim_count: int = 0
    carried_forward_claims: int = 0
    rejected_claims: list[tuple[Claim, str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    repeated_evidence: list[str] = field(default_factory=list)
    unmatched_models: list[str] = field(default_factory=list)
    written: bool = False


def claims_path(paths: ProjectPaths, source_id: str) -> Path:
    return paths.claims / f"{source_id}.jsonl"


def discovery_path(paths: ProjectPaths, source_id: str) -> Path:
    return paths.snapshots / DISCOVERY_DIRECTORY_NAME / f"{source_id}.json"


def save_discovered_targets(paths: ProjectPaths, source_id: str, targets: list[FetchTarget]) -> None:
    path = discovery_path(paths, source_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [
        asdict(target) | {"source_last_modified": target.source_last_modified.isoformat() if target.source_last_modified else None}
        for target in targets
    ]
    write_text_atomic(path, json.dumps(payload, indent=1))


def load_discovered_targets(paths: ProjectPaths, source_id: str) -> list[FetchTarget] | None:
    path = discovery_path(paths, source_id)
    if not path.exists():
        return None
    targets = []
    for entry in json.loads(path.read_text(encoding="utf-8")):
        last_modified = entry.pop("source_last_modified")
        targets.append(FetchTarget(**entry, source_last_modified=datetime.fromisoformat(last_modified) if last_modified else None))
    return targets


def fetch_source(
    source: Source,
    fetcher: Fetcher,
    paths: ProjectPaths,
    progress=None,
    should_stop: Callable[[], bool] | None = None,
    is_already_saved: Callable[[str], bool] | None = None,
) -> FetchReport:
    report = FetchReport(source.source_id)
    try:
        targets = source.discover(fetcher.fetch_text)
    except (FetchBlockedByRobots, FetchFailed) as error:
        report.errors.append(f"Discovery failed: {type(error).__name__}: {error}")
        return report
    save_discovered_targets(paths, source.source_id, targets)
    report.discovered = len(targets)
    if getattr(source, "fetch_hosts_in_parallel", False):
        _fetch_hosts_in_parallel(source, fetcher, targets, report, progress, should_stop, is_already_saved)
        return report
    for index, target in enumerate(targets, start=1):
        if should_stop is not None and should_stop():
            report.stopped = True
            break
        if is_already_saved is not None and is_already_saved(target.url):
            report.already_saved += 1
        else:
            _fetch_target(fetcher, target, report)
        if progress:
            progress(source.source_id, index, len(targets))
    return report


def _fetch_hosts_in_parallel(source, fetcher, targets, report, progress, should_stop, is_already_saved) -> None:
    targets_by_host: dict[str, list[FetchTarget]] = defaultdict(list)
    for target in targets:
        targets_by_host[urlsplit(target.url).netloc].append(target)
    lock = threading.Lock()
    done = 0

    def fetch_host(host_targets: list[FetchTarget]) -> None:
        nonlocal done
        with Fetcher(fetcher.store, fetcher.politeness) as host_fetcher:
            for target in host_targets:
                if should_stop is not None and should_stop():
                    report.stopped = True
                    return
                if is_already_saved is not None and is_already_saved(target.url):
                    with lock:
                        report.already_saved += 1
                else:
                    host_report = FetchReport(source.source_id)
                    _fetch_target(host_fetcher, target, host_report)
                    with lock:
                        report.fetched += host_report.fetched
                        report.errors.extend(host_report.errors)
                with lock:
                    done += 1
                    if progress:
                        progress(source.source_id, done, len(targets))

    plain = [group for group in targets_by_host.values() if not any(target.render for target in group)]
    rendered = [group for group in targets_by_host.values() if any(target.render for target in group)]
    with ThreadPoolExecutor(max_workers=max(1, min(MAX_PARALLEL_HOSTS, len(plain)))) as pool:
        list(pool.map(fetch_host, plain))
    for group in rendered:
        fetch_host(group)


def _fetch_target(fetcher: Fetcher, target: FetchTarget, report: FetchReport) -> None:
    try:
        fetcher.fetch(target)
        report.fetched += 1
    except (FetchBlockedByRobots, FetchFailed) as error:
        report.errors.append(f"{type(error).__name__}: {error}")
    except Exception as error:
        report.errors.append(f"Unexpected error for {target.url}: {error}")


def find_repeated_evidence(claims: list[Claim]) -> list[str]:
    snippets_by_value: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    for claim in claims:
        if claim.field == ClaimField.CERTIFICATION and len(claim.snippet) >= BOILERPLATE_MIN_SNIPPET_LENGTH:
            snippets_by_value[(claim.source_id, claim.value)][claim.snippet] += 1
    totals = Counter((claim.source_id, claim.value) for claim in claims if claim.field == ClaimField.CERTIFICATION)
    findings = []
    for key, counter in sorted(snippets_by_value.items()):
        snippet, count = counter.most_common(1)[0]
        if count >= BOILERPLATE_MIN_PAGES and count / totals[key] >= BOILERPLATE_MIN_SHARE:
            findings.append(f"{key[1]} on {count} of {totals[key]} pages quotes the same text: {snippet[:100]!r}")
    return findings


def repeated_certification_snippets(claims: list[Claim]) -> set[tuple[str, str, str]]:
    snippets_by_value: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    for claim in claims:
        if claim.field == ClaimField.CERTIFICATION:
            snippets_by_value[(claim.source_id, claim.value)][claim.snippet] += 1
    repeated = set()
    for (source_id, value), counter in snippets_by_value.items():
        total = sum(counter.values())
        for snippet, count in counter.items():
            if len(snippet) >= BOILERPLATE_MIN_SNIPPET_LENGTH and count >= BOILERPLATE_MIN_PAGES and count / total >= BOILERPLATE_MIN_SHARE:
                repeated.add((source_id, value, snippet))
    return repeated


def _is_repeated(claim: Claim, repeated: set[tuple[str, str, str]]) -> bool:
    return claim.field == ClaimField.CERTIFICATION and (claim.source_id, claim.value, claim.snippet) in repeated


def _is_known_value(claim: Claim) -> bool:
    if claim.field == ClaimField.CERTIFICATION:
        return claim.value in CERTIFICATIONS_BY_ID
    if claim.field == ClaimField.RATING:
        return split_rating_value(claim.value)[0] in CERTIFICATIONS_BY_ID
    return True


def extract_source(source: Source, store: SnapshotStore, paths: ProjectPaths) -> ExtractReport:
    report = ExtractReport(source.source_id)
    destination = claims_path(paths, source.source_id)
    previous_claims = read_claims(destination)
    report.previous_claim_count = len(previous_claims)

    targets = load_discovered_targets(paths, source.source_id)
    if targets is None:
        report.errors.append("No discovered pages; run fetch first")
        return report
    report.pages = len(targets)

    claims: list[Claim] = []
    failed_urls: set[str] = set()
    for target in targets:
        snapshot = store.latest(target.url)
        if snapshot is None:
            failed_urls.add(target.url)
            report.failed_pages.append(f"{target.url}: no snapshot")
            continue
        html = store.read_text(snapshot)
        try:
            extracted = source.extract(snapshot, html)
        except NotAHelmetPage as error:
            report.skipped_pages.append(f"{target.url}: {error}")
            continue
        except Exception as error:
            failed_urls.add(target.url)
            report.failed_pages.append(f"{target.url}: {type(error).__name__}: {error}")
            continue
        snippet_check = check_snippets(extracted, html)
        report.rejected_claims.extend((claim, "snippet not found in page") for claim in snippet_check.rejected)
        for claim in snippet_check.kept:
            if _is_known_value(claim):
                claims.append(claim)
            else:
                report.rejected_claims.append((claim, "unknown certification or rating id"))

    carried_forward = [claim for claim in previous_claims if claim.source_url in failed_urls]
    report.carried_forward_claims = len(carried_forward)
    report.repeated_evidence = find_repeated_evidence(claims)
    if getattr(source, "drops_repeated_evidence", False):
        repeated = repeated_certification_snippets(claims)
        report.rejected_claims.extend((claim, "same text on many pages of this site") for claim in claims if _is_repeated(claim, repeated))
        dropped_pages = {claim.source_url for claim in claims if _is_repeated(claim, repeated)}
        claims = [claim for claim in claims if not _is_repeated(claim, repeated)]
        keeps_uncertified_page = getattr(source, "keeps_uncertified_page", lambda url: True)
        certified_pages = {claim.source_url for claim in claims if claim.field == ClaimField.CERTIFICATION}
        orphaned_pages = {url for url in dropped_pages - certified_pages if not keeps_uncertified_page(url)}
        report.rejected_claims.extend(
            (claim, "new model whose only certification is repeated site text") for claim in claims if claim.source_url in orphaned_pages
        )
        claims = [claim for claim in claims if claim.source_url not in orphaned_pages]
    unmatched_models = getattr(source, "unmatched_models", None)
    if unmatched_models is not None:
        report.unmatched_models = unmatched_models({claim.model for claim in claims})
    claims.extend(carried_forward)
    report.claim_count = len(claims)

    if targets and len(report.failed_pages) > len(targets) * MAX_FAILED_PAGE_FRACTION:
        report.errors.append(
            f"{len(report.failed_pages)} of {len(targets)} pages failed; kept previous claims"
        )
        return report
    if report.claim_count < report.previous_claim_count * (1 - MAX_CLAIM_DROP_FRACTION):
        report.errors.append(
            f"Claim count dropped from {report.previous_claim_count} to {report.claim_count}; kept previous claims"
        )
        return report
    write_claims(destination, claims)
    report.written = True
    return report
