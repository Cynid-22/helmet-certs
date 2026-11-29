import json
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from pydantic import BaseModel, ValidationError

from helmet_scraper import attributes
from helmet_scraper.attributes import MAX_PLAUSIBLE_HELMET_GRAMS, MIN_PLAUSIBLE_HELMET_GRAMS
from helmet_scraper.certifications import CERTIFICATIONS_BY_ID, CertificationKind
from helmet_scraper.claims import ClaimField
from helmet_scraper.fetching import FetchBlockedByRobots, Fetcher, FetchFailed, FetchTarget
from helmet_scraper.fileio import write_text_atomic
from helmet_scraper.names import NameOverrides, brand_base_key, collapse_whitespace, name_key, slug
from helmet_scraper.paths import ProjectPaths
from helmet_scraper.regions import region_for_market
from rapidfuzz import fuzz

from helmet_scraper.site_data import official_link
from helmet_scraper.sources.base import breadcrumb_text, breadcrumb_with_type, parse_sitemap
from helmet_scraper.sources.manufacturer import SOURCE_ID_PREFIX
from helmet_scraper.sources.research import (
    PAGE_CHROME_SELECTORS,
    RESEARCH_SOURCE_ID,
    Lead,
    ResearchSite,
    bare_host,
    host_matches,
    leads_path,
    load_added_research_sites,
    load_leads,
    load_research_sites,
    research_sites_path,
    scanned_values,
)

HELMET_TASK_KINDS = ("gaps", "quotes", "weights")
TASK_KINDS = (*HELMET_TASK_KINDS, "catalog", "discover")
DEFAULT_PER_TASK = {"gaps": 20, "quotes": 15, "weights": 15, "catalog": 1, "discover": 1}
MAX_PROBE_LINKS = 300
MAX_PROBE_TEXT_CHARACTERS = 8000
GAP_FIELDS = {
    "certification": lambda helmet: not any(cert["kind"] == CertificationKind.REGULATORY for cert in helmet["certifications"]),
    "weight_grams": lambda helmet: not helmet["specs"]["weight_grams"],
    "shell_material": lambda helmet: not helmet["specs"]["shell_material"],
    "retention": lambda helmet: not helmet["specs"]["retention"],
    "helmet_type": lambda helmet: not helmet["helmet_type"],
}
MIN_GAPS_FOR_A_TASK = 2
TARGET_FIELDS = {**GAP_FIELDS, "official_page": lambda helmet: not _has_maker_page(helmet)}
TARGET_MATCH_MIN_SCORE = 90
ALLOWED_VALUES = {
    ClaimField.SHELL_MATERIAL: {"carbon", "fibreglass", "composite", "aramid", "polycarbonate", "thermoplastic"},
    ClaimField.RETENTION: {"double-d", "micrometric", "other"},
    ClaimField.HELMET_TYPE: {"full-face", "modular", "open-face", "off-road", "adventure"},
    ClaimField.FEATURE: {"mips", "pinlock_ready", "eqrs"},
}
FINDING_KEYS = {
    "certifications": ClaimField.CERTIFICATION,
    "weight_grams": ClaimField.WEIGHT_GRAMS,
    "shell_material": ClaimField.SHELL_MATERIAL,
    "retention": ClaimField.RETENTION,
    "helmet_type": ClaimField.HELMET_TYPE,
    "features": ClaimField.FEATURE,
}


def probe_page(
    fetcher: Fetcher, url: str, list_links: bool = False, render_hosts: frozenset[str] = frozenset(), show_text: bool = False
) -> list[str]:
    is_sitemap = urlsplit(url).path.endswith(".xml")
    render = not is_sitemap and any(host_matches(bare_host(url), host) for host in render_hosts)
    try:
        html = fetcher.fetch_text(FetchTarget(url=url, source_id=RESEARCH_SOURCE_ID, render=render))
    except (FetchBlockedByRobots, FetchFailed, OSError) as error:
        return [f"== {url}", f"FAILED {type(error).__name__}: {error}"]
    lines = [f"== {url}"]
    if html.lstrip().startswith("<?xml") or "<urlset" in html[:500] or "<sitemapindex" in html[:500]:
        pages, children = parse_sitemap(html)
        lines += [f"sitemap: {child}" for child in children]
        lines += [f"page: {page.url}" for page in pages[:MAX_PROBE_LINKS]]
        if len(pages) > MAX_PROBE_LINKS:
            lines.append(f"... {len(pages) - MAX_PROBE_LINKS} more pages")
        return lines
    soup = BeautifulSoup(html, "lxml")
    heading_element = soup.select_one("h1")
    title_element = soup.select_one("title")
    lines.append(f"h1: {collapse_whitespace(heading_element.get_text(' ')) if heading_element else '(none)'}")
    lines.append(f"title: {collapse_whitespace(title_element.get_text(' ')) if title_element else '(none)'}")
    links = [urljoin(url, link["href"]).split("#", 1)[0] for link in soup.find_all("a", href=True)]
    heading = collapse_whitespace(heading_element.get_text(" ")) if heading_element else ""
    breadcrumb = breadcrumb_text(soup)
    if breadcrumb:
        lines.append(f"breadcrumb: {breadcrumb}")
    type_text = heading if attributes.helmet_type(heading) else breadcrumb_with_type(soup) or heading
    for chrome in soup.select(PAGE_CHROME_SELECTORS):
        chrome.decompose()
    prose = collapse_whitespace((soup.body or soup).get_text(" "))
    for claim_field, values in scanned_values(prose, type_text).items():
        lines.append(f"{claim_field}: {', '.join(values)}")
    if show_text:
        lines.append(f"text: {prose[:MAX_PROBE_TEXT_CHARACTERS]}")
    if list_links:
        same_site = sorted({link for link in links if bare_host(link) == bare_host(url)})
        lines += [f"link: {link}" for link in same_site[:MAX_PROBE_LINKS]]
    return lines


class ProposedSite(BaseModel):
    brand: str
    market: str
    domains: list[str]
    note: str | None = None


class Finding(BaseModel):
    url: str
    brand: str | None = None
    model: str | None = None
    market: str | None = None
    helmet_id: str | None = None
    certifications: list[str] = []
    weight_grams: int | str | None = None
    shell_material: str | list[str] | None = None
    retention: str | None = None
    helmet_type: str | None = None
    features: list[str] = []
    quotes: dict[str, str] = {}


class FindingsFile(BaseModel):
    sites: list[ProposedSite] = []
    leads: list[Finding] = []
    disputes: list[dict] = []
    parser_notes: list[dict] = []


@dataclass
class AddReport:
    files: int = 0
    leads_added: int = 0
    leads_updated: int = 0
    sites_added: list[str] = field(default_factory=list)
    sites_to_review: list[str] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)
    disputes: list[dict] = field(default_factory=list)
    parser_notes: list[dict] = field(default_factory=list)


def _helmets(paths: ProjectPaths) -> list[dict]:
    return json.loads(paths.helmets_json.read_text(encoding="utf-8"))["helmets"] if paths.helmets_json.exists() else []


def _domains_by_brand(sites: list[ResearchSite], overrides: NameOverrides) -> dict[str, list[str]]:
    domains: dict[str, set[str]] = defaultdict(set)
    for site in sites:
        domains[overrides.brand_key(site.brand)].update(f"{site.market}: {domain}" for domain in site.domains)
    return {brand: sorted(values) for brand, values in domains.items()}


def _maker_pages(helmet: dict) -> list[str]:
    entries = [*helmet["certifications"], *helmet["features"], *(value for values in helmet["specs"].values() for value in values)]
    return sorted(
        {
            evidence["source_url"]
            for entry in entries
            for evidence in entry["evidence"]
            if evidence["source_id"].startswith(SOURCE_ID_PREFIX)
        }
    )


def _has_maker_page(helmet: dict) -> bool:
    return bool(_maker_pages(helmet))


def _missing(helmet: dict) -> list[str]:
    return [name for name, is_missing in GAP_FIELDS.items() if is_missing(helmet)]


def _stored_values(helmet: dict) -> dict:
    specs = helmet["specs"]
    return {
        "certifications": [cert["id"] for cert in helmet["certifications"]],
        "weight_grams": [entry["value"] for entry in specs["weight_grams"]],
        "shell_material": [entry["value"] for entry in specs["shell_material"]],
        "retention": [entry["value"] for entry in specs["retention"]],
        "helmet_type": helmet["helmet_type"]["value"] if helmet["helmet_type"] else None,
        "features": [entry["value"] for entry in helmet["features"]],
    }


def _row_identity(helmet: dict) -> dict:
    return {"helmet_id": helmet["id"], "brand": helmet["brand"], "model": helmet["model"], "region": helmet["region"]}


def _gap_row(helmet: dict) -> dict | None:
    missing = _missing(helmet)
    if len(missing) < MIN_GAPS_FOR_A_TASK or _has_maker_page(helmet):
        return None
    return _row_identity(helmet) | {"missing": missing, "known_pages": helmet["product_urls"]}


def _quote_row(helmet: dict) -> dict | None:
    pages = _maker_pages(helmet)
    missing = _missing(helmet)
    if not pages or not missing:
        return None
    return _row_identity(helmet) | {"pages": pages, "missing": missing, "stored": _stored_values(helmet)}


def _has_racing_or_snell_mark(helmet: dict) -> bool:
    return any(cert["kind"] == CertificationKind.RACING or cert["id"].startswith("snell_") for cert in helmet["certifications"])


def _weight_row(helmet: dict) -> dict | None:
    if helmet["specs"]["weight_grams"] or not _has_racing_or_snell_mark(helmet) or _has_maker_page(helmet):
        return None
    return _row_identity(helmet) | {
        "certifications": [cert["id"] for cert in helmet["certifications"]],
        "known_pages": helmet["product_urls"],
    }


HELMET_ROWS: dict[str, Callable[[dict], dict | None]] = {"gaps": _gap_row, "quotes": _quote_row, "weights": _weight_row}


@dataclass
class AttemptLedger:
    path: Path
    helmets: set[str] = field(default_factory=set)
    sites: set[str] = field(default_factory=set)

    @classmethod
    def load(cls, path: Path) -> "AttemptLedger":
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        return cls(path, set(data.get("helmets", [])), set(data.get("sites", [])))

    def save(self) -> None:
        write_text_atomic(self.path, json.dumps({"helmets": sorted(self.helmets), "sites": sorted(self.sites)}, indent=1) + "\n")


class DiscoveryGroup(BaseModel):
    id: str
    region: str
    markets: str
    examples: str = ""
    certs: str = ""


def _chunks(items: list, size: int) -> list[list]:
    return [items[start: start + size] for start in range(0, len(items), size)]


def _brand_batches(rows: list[dict], per_task: int) -> list[list[dict]]:
    by_brand: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_brand[row["brand"]].append(row)
    batches: list[list[dict]] = []
    batch: list[dict] = []
    for brand in sorted(by_brand, key=lambda brand: (-len(by_brand[brand]), brand)):
        for row in by_brand[brand]:
            batch.append(row)
            if len(batch) >= per_task:
                batches.append(batch)
                batch = []
        if len(batch) >= per_task // 2:
            batches.append(batch)
            batch = []
    return [*batches, batch] if batch else batches


def _helmet_tasks(
    paths: ProjectPaths, kind: str, skip: set[str], per_task: int, max_per_brand: int | None
) -> list[tuple[dict, set[str]]]:
    overrides = NameOverrides.load(paths.overrides)
    domains = _domains_by_brand(load_research_sites(paths), overrides)
    rows = [row for helmet in _helmets(paths) if helmet["id"] not in skip and (row := HELMET_ROWS[kind](helmet))]
    if max_per_brand:
        taken: dict[str, int] = defaultdict(int)
        capped = []
        for row in rows:
            taken[row["brand"]] += 1
            if taken[row["brand"]] <= max_per_brand:
                capped.append(row)
        rows = capped
    tasks = []
    for batch in _brand_batches(rows, per_task):
        brands = sorted({row["brand"] for row in batch})
        task = {"official_sites_on_file": {brand: domains.get(overrides.brand_key(brand), []) for brand in brands}, "helmets": batch}
        tasks.append((task, {row["helmet_id"] for row in batch}))
    return tasks


def _catalog_tasks(paths: ProjectPaths, skip: set[str], per_task: int) -> list[tuple[dict, set[str]]]:
    overrides = NameOverrides.load(paths.overrides)
    helmets = _helmets(paths)
    entries = []
    for site in sorted(load_added_research_sites(paths), key=lambda site: site.id):
        if site.id in skip:
            continue
        region = region_for_market(site.market)
        models = sorted(
            {
                helmet["model"]
                for helmet in helmets
                if overrides.brand_key(helmet["brand"]) == overrides.brand_key(site.brand)
                and (region is None or helmet["region"] in (region, None))
            },
            key=str.lower,
        )
        entries.append({"site_id": site.id, "brand": site.brand, "market": site.market, "domains": site.domains, "models_in_database": models})
    return [({"sites": batch}, {entry["site_id"] for entry in batch}) for batch in _chunks(entries, per_task)]


def _distinct_brands(names: list[str], overrides: NameOverrides) -> list[str]:
    by_key: dict[str, str] = {}
    for name in sorted(names, key=str.lower):
        by_key.setdefault(overrides.brand_key(name), name)
    return sorted(by_key.values(), key=str.lower)


def _discover_tasks(paths: ProjectPaths, groups_file: Path, per_task: int) -> list[tuple[dict, set[str]]]:
    overrides = NameOverrides.load(paths.overrides)
    groups = [DiscoveryGroup.model_validate(entry) for entry in json.loads(groups_file.read_text(encoding="utf-8"))]
    with_site = _distinct_brands([site.brand for site in load_research_sites(paths)], overrides)
    site_keys = {overrides.brand_key(brand) for brand in with_site}
    without_site = [
        brand for brand in _distinct_brands([helmet["brand"] for helmet in _helmets(paths)], overrides)
        if overrides.brand_key(brand) not in site_keys
    ]
    return [
        (
            {
                "groups": [group.model_dump() for group in batch],
                "brands_with_official_site": with_site,
                "brands_in_database_without_official_site": without_site,
            },
            set(),
        )
        for batch in _chunks(groups, per_task)
    ]


def _next_task_path(out_dir: Path, kind: str) -> Path:
    numbers = [int(match.group(1)) for path in out_dir.glob(f"{kind}-*.json") if (match := re.fullmatch(rf"{kind}-(\d+)\.json", path.name))]
    return out_dir / f"{kind}-{max(numbers, default=0) + 1:03d}.json"


def write_tasks(
    paths: ProjectPaths,
    kind: str,
    out_dir: Path,
    ledger: AttemptLedger,
    per_task: int | None = None,
    max_tasks: int | None = None,
    include_attempted: bool = False,
    groups_file: Path | None = None,
    max_per_brand: int | None = None,
) -> list[Path]:
    per_task = per_task or DEFAULT_PER_TASK[kind]
    if kind == "discover":
        if groups_file is None:
            raise ValueError("discover tasks need a groups file (--groups)")
        tasks = _discover_tasks(paths, groups_file, per_task)
    elif kind == "catalog":
        tasks = _catalog_tasks(paths, set() if include_attempted else ledger.sites, per_task)
    else:
        tasks = _helmet_tasks(paths, kind, set() if include_attempted else ledger.helmets, per_task, max_per_brand)
    written = []
    for task, attempted_ids in tasks[:max_tasks] if max_tasks else tasks:
        path = _next_task_path(out_dir, kind)
        write_text_atomic(path, json.dumps(task, indent=1, ensure_ascii=False) + "\n")
        written.append(path)
        (ledger.sites if kind == "catalog" else ledger.helmets).update(attempted_ids)
    if kind != "discover":
        ledger.save()
    return written


class Target(BaseModel):
    brand: str
    model: str
    type: str | None = None


def _row_summary(helmet: dict) -> dict:
    official = official_link(helmet)
    return {
        "helmet_id": helmet["id"],
        "model": helmet["model"],
        "region": helmet["region"],
        **_stored_values(helmet),
        "official_page":official["url"] if official and official["kind"] == "product" else None,
        "missing": [name for name, is_missing in TARGET_FIELDS.items() if is_missing(helmet)],
    }


def match_targets(paths: ProjectPaths, targets: list[Target]) -> list[tuple[Target, list[dict]]]:
    overrides = NameOverrides.load(paths.overrides)
    helmets = _helmets(paths)
    matched = []
    for target in targets:
        brand_key = overrides.brand_key(target.brand)
        model_key = overrides.model_key(target.brand, target.model)
        same_brand = [helmet for helmet in helmets if overrides.brand_key(helmet["brand"]) == brand_key]
        rows = [helmet for helmet in same_brand if overrides.model_key(helmet["brand"], helmet["model"]) == model_key]
        if not rows:
            rows = [
                helmet
                for helmet in same_brand
                if fuzz.ratio(model_key, overrides.model_key(helmet["brand"], helmet["model"])) >= TARGET_MATCH_MIN_SCORE
                and re.findall(r"\d+", model_key) == re.findall(r"\d+", overrides.model_key(helmet["brand"], helmet["model"]))
            ]
        matched.append((target, rows))
    return matched


def write_target_tasks(paths: ProjectPaths, targets_file: Path, out_dir: Path, per_task: int) -> tuple[list[Path], dict]:
    targets = [Target.model_validate(entry) for entry in json.loads(targets_file.read_text(encoding="utf-8"))]
    overrides = NameOverrides.load(paths.overrides)
    domains = _domains_by_brand(load_research_sites(paths), overrides)
    entries = []
    stats = {"targets": len(targets), "not_in_database": 0, "rows": 0, "rows_complete": 0}
    for target, rows in match_targets(paths, targets):
        summaries = [_row_summary(helmet) for helmet in rows]
        stats["not_in_database"] += not summaries
        stats["rows"] += len(summaries)
        stats["rows_complete"] += sum(1 for summary in summaries if not summary["missing"])
        entries.append({"brand": target.brand, "model": target.model, "type": target.type, "rows_in_database": summaries})
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for start in range(0, len(entries), per_task):
        batch = entries[start: start + per_task]
        brands = sorted({entry["brand"] for entry in batch})
        task = {
            "official_sites_on_file": {brand: domains.get(overrides.brand_key(brand), []) for brand in brands},
            "targets": batch,
        }
        path = out_dir / f"top-{len(written) + 1:03d}.json"
        write_text_atomic(path, json.dumps(task, indent=1, ensure_ascii=False) + "\n")
        written.append(path)
    return written, stats


def _normalised_values(finding: Finding) -> tuple[dict[ClaimField, list[str]], list[str]]:
    values: dict[ClaimField, list[str]] = {}
    problems: list[str] = []
    for key, claim_field in FINDING_KEYS.items():
        raw = getattr(finding, key)
        if raw in (None, "", []):
            continue
        items = [str(item).strip() for item in (raw if isinstance(raw, list) else [raw])]
        kept = []
        for item in items:
            if claim_field == ClaimField.CERTIFICATION:
                certification = CERTIFICATIONS_BY_ID.get(item)
                if certification is None or certification.kind not in (CertificationKind.REGULATORY, CertificationKind.VOLUNTARY):
                    problems.append(f"certification {item!r} is not a known standard id")
                    continue
            elif claim_field == ClaimField.WEIGHT_GRAMS:
                if not item.isdigit() or not MIN_PLAUSIBLE_HELMET_GRAMS <= int(item) <= MAX_PLAUSIBLE_HELMET_GRAMS:
                    problems.append(f"weight {item!r} is not whole grams in range")
                    continue
            elif item not in ALLOWED_VALUES[claim_field]:
                problems.append(f"{key} {item!r} is not an allowed value")
                continue
            kept.append(item)
        if kept:
            values[claim_field] = sorted(set(kept))
    return values, problems


def _quotes(finding: Finding) -> dict[ClaimField, str]:
    quotes = {}
    for key, text in finding.quotes.items():
        claim_field = FINDING_KEYS.get(key) or (ClaimField(key) if key in ClaimField._value2member_map_ else None)
        if claim_field is not None and text.strip():
            quotes[claim_field] = text.strip()
    return quotes


def _brand_in_domain(brand: str, domain: str) -> bool:
    brand_word = brand_base_key(brand).lower()
    return len(brand_word) >= 3 and brand_word in name_key(domain).lower()


def _accept_sites(proposed: list[ProposedSite], sites: list[ResearchSite], overrides: NameOverrides, report: AddReport) -> list[ResearchSite]:
    added: list[ResearchSite] = []
    known_ids = {site.id for site in sites}
    for proposal in proposed:
        domains = sorted({bare_host(domain if "//" in domain else f"https://{domain}") for domain in proposal.domains if domain.strip()})
        label = f"{proposal.brand} {proposal.market}: {', '.join(domains)}"
        owners = {
            overrides.brand_key(site.brand)
            for site in [*sites, *added]
            for domain in domains
            if any(host_matches(domain, existing) for existing in site.domains)
        }
        if owners and owners != {overrides.brand_key(proposal.brand)}:
            report.rejected.append(f"site {label}: domain already belongs to another brand")
            continue
        if any(
            overrides.brand_key(site.brand) == overrides.brand_key(proposal.brand)
            and site.market.upper() == proposal.market.upper()
            and set(domains) <= set(site.domains)
            for site in [*sites, *added]
        ):
            continue
        if not domains or not all(_brand_in_domain(proposal.brand, domain) for domain in domains):
            report.sites_to_review.append(label + (f" ({proposal.note})" if proposal.note else ""))
            continue
        site_id = slug(f"{proposal.brand} {proposal.market}")
        while site_id in known_ids:
            site_id += "-web"
        known_ids.add(site_id)
        added.append(ResearchSite(id=site_id, brand=proposal.brand, market=proposal.market.upper(), domains=domains, note=proposal.note))
        report.sites_added.append(label)
    return added


def _site_for(url: str, brand: str, market: str | None, sites: list[ResearchSite], overrides: NameOverrides) -> ResearchSite | None:
    host = bare_host(url)
    matching = [
        site
        for site in sites
        if any(host_matches(host, domain) for domain in site.domains)
        and overrides.brand_key(site.brand) == overrides.brand_key(brand)
    ]
    if market:
        matching.sort(key=lambda site: site.market.upper() != market.upper())
    return matching[0] if matching else None


def add_findings(paths: ProjectPaths, files: list[Path]) -> AddReport:
    report = AddReport()
    overrides = NameOverrides.load(paths.overrides)
    sites = load_research_sites(paths)
    helmets_by_id = {helmet["id"]: helmet for helmet in _helmets(paths)}
    added_path = research_sites_path(paths)
    added_sites = load_added_research_sites(paths)
    leads ={(lead.url, lead.site, name_key(lead.model)): lead for lead in load_leads(paths)}

    for path in files:
        try:
            findings = FindingsFile.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValidationError, ValueError) as error:
            report.rejected.append(f"{path.name}: not a findings file ({str(error).splitlines()[0]})")
            continue
        report.files += 1
        report.disputes.extend(dispute | {"findings_file": path.name} for dispute in findings.disputes)
        report.parser_notes.extend(note | {"findings_file": path.name} for note in findings.parser_notes)
        new_sites = _accept_sites(findings.sites, sites, overrides, report)
        sites.extend(new_sites)
        added_sites.extend(new_sites)

        for finding in findings.leads:
            helmet = helmets_by_id.get(finding.helmet_id) if finding.helmet_id else None
            if finding.helmet_id and helmet is None:
                report.rejected.append(f"{finding.url}: unknown helmet_id {finding.helmet_id}")
                continue
            brand = helmet["brand"] if helmet else finding.brand
            model = helmet["model"] if helmet else finding.model
            if not brand or not model or not finding.url.startswith(("http://", "https://")):
                report.rejected.append(f"{finding.url}: needs a brand, a model and a full URL")
                continue
            site = _site_for(finding.url, brand, finding.market, sites, overrides)
            if site is None:
                report.rejected.append(f"{finding.url}: not an official {brand} site on file")
                continue
            values, problems = _normalised_values(finding)
            report.rejected.extend(f"{finding.url}: {problem}" for problem in problems)
            key = (finding.url, site.id, name_key(model))
            existing = leads.get(key)
            if existing is None:
                leads[key] = Lead(url=finding.url, site=site.id, model=model, values=values, quotes=_quotes(finding), helmet_id=finding.helmet_id)
                report.leads_added += 1
            else:
                for claim_field, field_values in values.items():
                    existing.values[claim_field] = sorted(set(existing.values.get(claim_field, [])) | set(field_values))
                existing.quotes.update(_quotes(finding))
                report.leads_updated += 1

    if added_sites:
        write_text_atomic(
            added_path,
            json.dumps(
                [site.model_dump(exclude_defaults=True) for site in sorted(added_sites, key=lambda site: site.id)],
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
        )
    ordered = sorted(leads.values(), key=lambda lead: (lead.site, lead.model, lead.url))
    write_text_atomic(leads_path(paths), "".join(lead.model_dump_json(exclude_defaults=True) + "\n" for lead in ordered))
    return report
