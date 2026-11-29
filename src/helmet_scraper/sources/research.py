import json
import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from pydantic import BaseModel

from helmet_scraper import attributes
from helmet_scraper.attributes import AttributeMatch
from helmet_scraper.certifications import find_certifications
from helmet_scraper.claims import Claim, ClaimField, EvidenceLabel
from helmet_scraper.fetching import FetchTarget
from helmet_scraper.names import collapse_whitespace
from helmet_scraper.paths import ProjectPaths
from helmet_scraper.regions import region_for_market
from helmet_scraper.romanize import has_native_script, romanize
from helmet_scraper.snapshots import Snapshot
from helmet_scraper.sources.base import ClaimFactory, FetchText, NotAHelmetPage, breadcrumb_with_type
from helmet_scraper.sources.manufacturer import (
    RETENTION_KEYWORD,
    SHELL_KEYWORD,
    SOURCE_ID_PREFIX,
    WEIGHT_KEYWORD,
    load_manufacturer_sites,
)

RESEARCH_SOURCE_ID = "research"
MAX_QUOTE_CHARACTERS = 300
SNIPPET_CONTEXT_CHARACTERS = 60
KEYWORD_WINDOW_CHARACTERS = 80
PAGE_CHROME_SELECTORS = "script, style, noscript, template, footer, nav"
UNIT_WEIGHT = re.compile(
    r"(?<![\d.,])\d[\d.,]{0,5}\s*(?:\(?\s*(?:±|\+/-|\+-)\s*\d{1,3}\s*)?(?:g|gr|grs|grams?|kg|lbs?|pounds?)\b", re.IGNORECASE
)
FIM_LABEL = re.compile(r"\s*FIM\s+RACING\s*#?\s*\d+\s*$", re.IGNORECASE)
SIZE_NAMED = re.compile(
    r"(?:\bsize\s*:?\s*|\(\s*(?:size\s*)?)(XXS|XS|SM|S|MD|M|LG|L|XL|XXL|[2-4]XL)\b", re.IGNORECASE
)
TITLE_SELECTORS = "h1, title, meta[property='og:title']"
VERSION_WORD = re.compile(r"[0-9]{1,2}|ii|iii|iv|evo|pro|plus|max")
ROMAN_VERSION_NUMBERS = {"i": "1", "ii": "2", "iii": "3", "iv": "4"}
MATERIAL_KEYWORD = re.compile(rf"material|construction|outer|{SHELL_KEYWORD.pattern}", re.IGNORECASE)
RESEARCHED_FIELDS = (
    ClaimField.CERTIFICATION,
    ClaimField.WEIGHT_GRAMS,
    ClaimField.SHELL_MATERIAL,
    ClaimField.RETENTION,
    ClaimField.HELMET_TYPE,
    ClaimField.FEATURE,
)


class ResearchSite(BaseModel):
    id: str
    brand: str
    market: str
    domains: list[str]
    render: bool = False
    min_interval_seconds: float | None = None
    heading_selector: str = "h1"
    exclude_selectors: list[str] = []
    note: str | None = None

    @property
    def source_id(self) -> str:
        return f"{SOURCE_ID_PREFIX}{self.id}"


class Lead(BaseModel):
    url: str
    site: str
    model: str
    values: dict[ClaimField, list[str]]
    quotes: dict[ClaimField, str] = {}
    helmet_id: str | None = None


def bare_host(url: str) -> str:
    return urlsplit(url).netloc.lower().removeprefix("www.")


def host_matches(host: str, domain: str) -> bool:
    domain = domain.lower().removeprefix("www.")
    return host == domain or host.endswith(f".{domain}")


def research_sites_path(paths: ProjectPaths) -> Path:
    return paths.root / "config" / "research_sites.json"


def leads_path(paths: ProjectPaths) -> Path:
    return paths.data / "research" / "leads.jsonl"


def _manufacturer_research_sites(paths: ProjectPaths) -> list[ResearchSite]:
    if not paths.manufacturers_config.exists():
        return []
    sites = []
    for entry in json.loads(paths.manufacturers_config.read_text(encoding="utf-8")):
        domains = sorted({bare_host(url) for url in entry.get("sitemaps", []) + entry.get("listing_pages", [])})
        if domains:
            sites.append(
                ResearchSite(
                    id=entry["id"],
                    brand=entry["brand"],
                    market=entry["market"],
                    domains=domains,
                    render=entry.get("render", False),
                    min_interval_seconds=entry.get("min_interval_seconds"),
                    exclude_selectors=entry.get("exclude_selectors", []),
                )
            )
    return sites


def load_added_research_sites(paths: ProjectPaths) -> list[ResearchSite]:
    path = research_sites_path(paths)
    return [ResearchSite.model_validate(entry) for entry in json.loads(path.read_text(encoding="utf-8"))] if path.exists() else []


def load_research_sites(paths: ProjectPaths) -> list[ResearchSite]:
    return [*load_added_research_sites(paths), *_manufacturer_research_sites(paths)]


def load_leads(paths: ProjectPaths) -> list[Lead]:
    path = leads_path(paths)
    if not path.exists():
        return []
    return [Lead.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


Parser = Callable[[str], list[AttributeMatch]]


def _certifications(text: str) -> list[AttributeMatch]:
    return [AttributeMatch(match.certification_id, match.matched_text) for match in find_certifications(text)]


def _optional(parser: Callable[[str], AttributeMatch | None]) -> Parser:
    return lambda text: [match] if (match := parser(text)) else []


PARSERS: dict[ClaimField, Parser] = {
    ClaimField.CERTIFICATION: _certifications,
    ClaimField.WEIGHT_GRAMS: _optional(attributes.weight_grams),
    ClaimField.SHELL_MATERIAL: attributes.shell_materials,
    ClaimField.RETENTION: _optional(attributes.retention),
    ClaimField.HELMET_TYPE: _optional(attributes.helmet_type),
    ClaimField.FEATURE: attributes.features,
}
KEYWORDS: dict[ClaimField, re.Pattern] = {
    ClaimField.WEIGHT_GRAMS: WEIGHT_KEYWORD,
    ClaimField.SHELL_MATERIAL: MATERIAL_KEYWORD,
    ClaimField.RETENTION: RETENTION_KEYWORD,
}
OTHER_PARTS_BY_FIELD: dict[ClaimField, re.Pattern] = {
    ClaimField.SHELL_MATERIAL: attributes.OTHER_PART_WORDS,
    ClaimField.RETENTION: attributes.OTHER_PART_WORDS,
}


def _folded(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", romanize(text).lower())
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def _name_tokens(text: str) -> str:
    return "".join(re.findall(r"[a-z0-9]+", _folded(text)))


def _version_number(word: str) -> str:
    return ROMAN_VERSION_NUMBERS.get(word, word)


def _repeats_model_version(model_words: list[str], word: str) -> bool:
    if not model_words:
        return False
    trailing = re.search(r"\d+$", model_words[-1])
    model_version = trailing.group(0) if trailing else _version_number(model_words[-1])
    return model_version.isdigit() and _version_number(word) == model_version


def names_model(model: str, heading: str) -> bool:
    letters = _name_tokens(model)
    if not letters:
        return False
    model_words = re.findall(r"[a-z0-9]+", _folded(model))
    pattern = re.compile("[^a-z0-9]*".join(re.escape(letter) for letter in letters))
    text = _folded(heading)
    for match in pattern.finditer(text):
        before, after = text[: match.start()], text[match.end():]
        if before[-1:].isalnum() and before[-1:].isalpha() == letters[0].isalpha():
            continue
        if after[:1].isalnum():
            continue
        next_word = re.match(r"[^a-z0-9]*([a-z0-9]+)", after)
        if next_word and VERSION_WORD.fullmatch(next_word.group(1)) and not _repeats_model_version(model_words, next_word.group(1)):
            continue
        return True
    heading_words = re.findall(r"[a-z0-9]+", text)
    extra_words = set(heading_words) - set(model_words)
    return (
        len(model_words) > 1
        and set(model_words) <= set(heading_words)
        and not any(VERSION_WORD.fullmatch(word) for word in extra_words)
    )


def _snippet_around(text: str, start: int, end: int) -> str:
    window_start = max(0, start - SNIPPET_CONTEXT_CHARACTERS)
    window_end = min(len(text), end + SNIPPET_CONTEXT_CHARACTERS)
    if window_start > 0:
        window_start = text.find(" ", window_start, start) + 1 or window_start
    if window_end < len(text):
        last_space = text.rfind(" ", end, window_end)
        window_end = last_space if last_space > 0 else window_end
    return text[window_start:window_end].strip()


def _has_value(parser: Parser, text: str, value: str) -> AttributeMatch | None:
    return next((match for match in parser(text) if match.value == value), None)


def find_evidence(field: ClaimField, value: str, prose: str, heading: str, quote: str | None) -> str | None:
    parser = PARSERS[field]
    if quote and len(quote) <= MAX_QUOTE_CHARACTERS:
        letters = [character for character in quote if not character.isspace()]
        pattern = re.compile(r"\s*".join(re.escape(character) for character in letters), re.IGNORECASE)
        if letters and (match := pattern.search(prose)) and _has_value(parser, match.group(0), value):
            return match.group(0)
    if field == ClaimField.HELMET_TYPE:
        return heading if _has_value(parser, heading, value) else None
    if field == ClaimField.RETENTION and (found := attributes.unambiguous_retention(prose)) and found.value == value:
        position = prose.find(found.matched_text)
        return _snippet_around(prose, position, position + len(found.matched_text))
    keyword = KEYWORDS.get(field)
    if keyword is not None:
        for window in attributes.keyword_windows(prose, keyword, OTHER_PARTS_BY_FIELD.get(field)):
            if _has_value(parser, window.strip(), value):
                return window.strip()
        if field == ClaimField.WEIGHT_GRAMS:
            for match in UNIT_WEIGHT.finditer(prose):
                if _has_value(parser, match.group(0), value):
                    return _snippet_around(prose, match.start(), match.end())
        return None
    if found := _has_value(parser, prose, value):
        position = prose.find(found.matched_text)
        return _snippet_around(prose, position, position + len(found.matched_text))
    return None


def size_detail(snippet: str) -> str:
    sizes = {match.group(1).upper() for match in SIZE_NAMED.finditer(snippet)}
    return f"size {sizes.pop()}" if len(sizes) == 1 else "size not stated"


def scanned_values(prose: str, heading: str) -> dict[ClaimField, list[str]]:
    found: dict[ClaimField, list[str]] = {}
    for field in RESEARCHED_FIELDS:
        keyword = KEYWORDS.get(field)
        if field == ClaimField.HELMET_TYPE:
            texts = [heading]
        elif keyword is not None:
            texts = attributes.keyword_windows(prose, keyword, OTHER_PARTS_BY_FIELD.get(field))
        else:
            texts = [prose]
        if field == ClaimField.RETENTION and (retention := attributes.unambiguous_retention(prose)):
            found[field] = [retention.value]
            continue
        values = list(dict.fromkeys(match.value for text in texts for match in PARSERS[field](text)))
        if field in (ClaimField.WEIGHT_GRAMS, ClaimField.RETENTION, ClaimField.HELMET_TYPE):
            values = values[:1]
        if values:
            found[field] = values
    return found


class ResearchSource:
    source_id = RESEARCH_SOURCE_ID
    fetch_hosts_in_parallel = True
    drops_repeated_evidence = True

    def __init__(self, paths: ProjectPaths | None = None):
        self.paths = paths or ProjectPaths()
        self.unverified: list[str] = []

    def _sites(self) -> dict[str, ResearchSite]:
        return {site.id: site for site in load_research_sites(self.paths)}

    def keeps_uncertified_page(self, url: str) -> bool:
        return any(lead.helmet_id for lead in self._leads_by_url().get(url, []))

    def _leads_by_url(self) -> dict[str, list[Lead]]:
        grouped: dict[str, list[Lead]] = defaultdict(list)
        for lead in load_leads(self.paths):
            grouped[lead.url].append(lead)
        return grouped

    def discover(self, fetch_text: FetchText) -> list[FetchTarget]:
        sites = self._sites()
        targets = []
        for url, leads in sorted(self._leads_by_url().items()):
            site = sites.get(leads[0].site)
            if site is None:
                continue
            targets.append(
                FetchTarget(url=url, source_id=self.source_id, render=site.render, min_interval_seconds=site.min_interval_seconds)
            )
        return targets

    def extract(self, snapshot: Snapshot, html: str) -> list[Claim]:
        sites = self._sites()
        leads = self._leads_by_url().get(snapshot.url, [])
        if not leads:
            raise NotAHelmetPage("No research lead for this page")
        soup = BeautifulSoup(html, "lxml")
        page_site = sites.get(leads[0].site)
        heading_selector = page_site.heading_selector if page_site else "h1"
        main_headings = [element.get_text(" ") for element in soup.select(heading_selector) if element.get_text(strip=True)]
        titles = main_headings or [
            element.get("content", "") if element.name == "meta" else element.get_text(" ")
            for element in soup.select(TITLE_SELECTORS)
        ]
        title_text = " ".join(titles)
        heading_element = soup.select_one(heading_selector) or soup.select_one("title")
        heading = collapse_whitespace(heading_element.get_text(" ")) if heading_element is not None else ""
        type_text = heading if attributes.helmet_type(heading) else breadcrumb_with_type(soup) or heading
        for chrome in soup.select(PAGE_CHROME_SELECTORS):
            chrome.decompose()
        if page_site and page_site.exclude_selectors:
            for excluded in soup.select(", ".join(page_site.exclude_selectors)):
                excluded.decompose()
        prose = collapse_whitespace((soup.body or soup).get_text(" "))

        claims: list[Claim] = []
        for lead in leads:
            site = sites.get(lead.site)
            if site is None:
                self.unverified.append(f"{snapshot.url}: unknown site {lead.site}")
                continue
            if not any(names_model(FIM_LABEL.sub("", name), title_text) for name in lead.model.split(" / ")):
                self.unverified.append(f"{snapshot.url}: page title does not name {lead.model}")
                continue
            claims.extend(self._lead_claims(lead, site, snapshot, prose, heading, type_text))
        if not claims:
            raise NotAHelmetPage("No research lead verified on this page")
        return claims

    def _lead_claims(
        self, lead: Lead, site: ResearchSite, snapshot: Snapshot, prose: str, heading: str, type_text: str
    ) -> list[Claim]:
        claim = ClaimFactory(
            site.source_id,
            snapshot,
            site.brand,
            romanize(lead.model),
            EvidenceLabel.MANUFACTURER_CLAIMED,
            context=f"{site.brand} {site.market} website",
            region=region_for_market(site.market),
            model_native=lead.model if has_native_script(lead.model) else None,
        )
        claims = []
        values_by_field = scanned_values(prose, type_text)
        for field, values in lead.values.items():
            values_by_field[field] = list(dict.fromkeys([*values_by_field.get(field, []), *values]))
        for field, values in values_by_field.items():
            for value in values:
                snippet = find_evidence(field, value, prose, type_text, lead.quotes.get(field))
                if snippet is None:
                    self.unverified.append(f"{snapshot.url}: {lead.model} {field}={value} not found on page")
                    continue
                detail = None
                if field == ClaimField.CERTIFICATION:
                    detail = f"stated on {site.brand} {site.market} site"
                elif field == ClaimField.WEIGHT_GRAMS:
                    detail = size_detail(snippet)
                claims.append(claim(field, value, snippet, detail=detail))
        if lead.helmet_id is None and not any(item.field == ClaimField.CERTIFICATION for item in claims):
            self.unverified.append(f"{snapshot.url}: {lead.model} page states no certification")
            return []
        if claims:
            claims.append(claim(ClaimField.PRODUCT_URL, snapshot.url, heading or lead.model))
        return claims
