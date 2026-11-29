import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, NavigableString
from pydantic import BaseModel

from helmet_scraper import attributes
from helmet_scraper.certifications import find_certifications
from helmet_scraper.claims import Claim, ClaimField, EvidenceLabel
from helmet_scraper.fetching import FetchTarget
from helmet_scraper.names import collapse_whitespace
from helmet_scraper.regions import region_for_market
from helmet_scraper.romanize import has_native_script, romanize
from helmet_scraper.snapshots import Snapshot
from helmet_scraper.sources.base import ClaimFactory, FetchText, NotAHelmetPage, breadcrumb_with_type, parse_sitemap

SOURCE_ID_PREFIX = "maker-"
EXCLUSION_MARKER = ""
SNIPPET_CONTEXT_CHARACTERS = 60
KEYWORD_WINDOW_CHARACTERS = 80
MAX_SITEMAP_DEPTH = 3

ACCESSORY_WORDS = re.compile(
    r"\b(?:visors?|shields?|pinlock\s+(?:insert|lens)|bags?|cheek\s*pads?|liners?|lens(?:es)?|spoilers?|"
    r"tear[\s-]?offs?|goggles?|intercoms?|smart[\s-]hjc|jackets?|gloves?|t-?shirts?|tees?|hoodies?|caps?|"
    r"stickers?|parts?|accessor(?:y|ies)|breath[\s-]guards?|chin[\s-]curtains?|gift[\s-]cards?|apparel)\b",
    re.IGNORECASE,
)
WEIGHT_KEYWORD = re.compile(
    r"weigh|\bpeso\b|\bpoids\b|gewicht|\bvikt\b|\bvægt\b|\bpaino\b|\bwaga\b|trọng\s+lượng|khối\s+lượng|น้ำหนัก|重量|\bberat\b|\bbobot\b",
    re.IGNORECASE,
)
SHELL_KEYWORD = re.compile(
    r"shell|calott|\bcalota\b|guscio|carcasa|\bcoque\b|schale\b|\bcasque\s+en\b|\bcasco\s*(?::|injetad|feito|em\b|extern)|シェル|\bberbahan\b|\bterbuat\s+dari\b|ผลิตจาก|vỏ\s+(?:mũ|nón|nhựa)|chất\s+liệu|\bhull\b|\bcoraza\b|helmschale|วัสดุ|材質|材质|เปลือก|外壳|外殼|帽體|帽体|帽殼|\bcangkang\b|\bskorupa\b",
    re.IGNORECASE,
)
RETENTION_KEYWORD = re.compile(
    r"retention|retenci[oó]n|chin\s*strap|quick[\s-]?release\s+straps?|buckle|fastener|chiusura|cierre|fermeture|verschluss|jugulaire|cinturino|\bkhóa\b|สายรัดคาง|釦環|扣環|扣环",
    re.IGNORECASE,
)


class ManufacturerSite(BaseModel):
    id: str
    brand: str
    market: str
    sitemaps: list[str] = []
    sitemap_child_include: str | None = None
    listing_pages: list[str] = []
    product_url_include: str
    product_url_exclude: str | None = None
    collapse_slug_variants: bool = False
    url_group_pattern: str | None = None
    url_group_limit: int = 1
    content_selector: str = "main"
    exclude_selectors: list[str] = []
    model_selector: str = "h1"
    model_strip_patterns: list[str] = []
    model_extract_pattern: str | None = None
    model_lines: list[str] = []
    render: bool = False
    min_interval_seconds: float | None = None
    enabled: bool = True
    note: str | None = None


def load_manufacturer_sites(config_path: Path) -> list[ManufacturerSite]:
    if not config_path.exists():
        return []
    sites = [ManufacturerSite.model_validate(entry) for entry in json.loads(config_path.read_text(encoding="utf-8"))]
    return [site for site in sites if site.enabled]


def _slug(url: str) -> str:
    last_segment = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    return last_segment.rsplit(".", 1)[0]


def collapse_slug_variants(urls: list[str]) -> list[str]:
    slugs = {_slug(url) for url in urls}
    return [
        url
        for url in urls
        if not any(_slug(url).startswith(f"{other}-") for other in slugs if other != _slug(url))
    ]


def limit_urls_per_group(urls: list[str], pattern: re.Pattern, limit: int) -> list[str]:
    kept_per_group: dict[str, int] = {}
    kept: list[str] = []
    for url in sorted(urls):
        match = pattern.search(url)
        if match is None:
            kept.append(url)
            continue
        key = match.group(1) if match.groups() else match.group(0)
        if kept_per_group.get(key, 0) < limit:
            kept_per_group[key] = kept_per_group.get(key, 0) + 1
            kept.append(url)
    return kept


def _model_lines_regex(lines: list[str]) -> re.Pattern | None:
    if not lines:
        return None
    alternatives = [
        r"\s+".join(re.escape(word) for word in line.split())
        for line in sorted(lines, key=lambda line: (-len(line), line))
    ]
    return re.compile("(?:" + "|".join(alternatives) + ")(?![A-Za-z0-9])", re.IGNORECASE)


def _snippet_around(text: str, start: int, end: int) -> str:
    window_start = max(0, start - SNIPPET_CONTEXT_CHARACTERS)
    window_end = min(len(text), end + SNIPPET_CONTEXT_CHARACTERS)
    if window_start > 0:
        window_start = text.find(" ", window_start, start) + 1 or window_start
    if window_end < len(text):
        last_space = text.rfind(" ", end, window_end)
        window_end = last_space if last_space > 0 else window_end
    window = text[window_start:window_end]
    left_marker = window.rfind(EXCLUSION_MARKER, 0, start - window_start)
    right_marker = window.find(EXCLUSION_MARKER, end - window_start)
    return window[left_marker + 1 if left_marker >= 0 else 0: right_marker if right_marker >= 0 else len(window)].strip()


def _keyword_windows(text: str, keyword: re.Pattern, other_parts: re.Pattern | None = None) -> list[str]:
    return [window.split(EXCLUSION_MARKER)[0].strip() for window in attributes.keyword_windows(text, keyword, other_parts)]


class ManufacturerSource:
    def __init__(self, site: ManufacturerSite):
        self.site = site
        self.source_id = f"{SOURCE_ID_PREFIX}{site.id}"
        self._include = re.compile(site.product_url_include)
        self._exclude = re.compile(site.product_url_exclude) if site.product_url_exclude else None
        self._child_include = re.compile(site.sitemap_child_include) if site.sitemap_child_include else None
        self._strip_patterns = [re.compile(pattern, re.IGNORECASE) for pattern in site.model_strip_patterns]
        self._extract_pattern = re.compile(site.model_extract_pattern) if site.model_extract_pattern else None
        self._model_lines = {line.casefold(): line for line in site.model_lines}
        self._known_models = set(self._model_lines) | {romanize(line).casefold() for line in site.model_lines}
        self._model_lines_pattern = _model_lines_regex(site.model_lines)

    def _target(self, url: str, last_modified=None, render: bool | None = None) -> FetchTarget:
        return FetchTarget(
            url=url,
            source_id=self.source_id,
            render=self.site.render if render is None else render,
            source_last_modified=last_modified,
            min_interval_seconds=self.site.min_interval_seconds,
        )

    def _is_product_url(self, url: str) -> bool:
        if not self._include.match(url):
            return False
        if self._exclude and self._exclude.search(url):
            return False
        return not ACCESSORY_WORDS.search(_slug(url).replace("-", " "))

    def _sitemap_entries(self, fetch_text: FetchText, sitemap_url: str, depth: int = 0):
        pages, children = parse_sitemap(fetch_text(self._target(sitemap_url, render=False)))
        yield from pages
        if depth >= MAX_SITEMAP_DEPTH:
            return
        for child in children:
            if self._child_include is None or self._child_include.match(child):
                yield from self._sitemap_entries(fetch_text, child, depth + 1)

    def discover(self, fetch_text: FetchText) -> list[FetchTarget]:
        last_modified_by_url = {}
        for sitemap_url in self.site.sitemaps:
            for entry in self._sitemap_entries(fetch_text, sitemap_url):
                if self._is_product_url(entry.url):
                    last_modified_by_url[entry.url] = entry.last_modified
        for listing_url in self.site.listing_pages:
            soup = BeautifulSoup(fetch_text(self._target(listing_url)), "lxml")
            for link in soup.find_all("a", href=True):
                url = urljoin(listing_url, link["href"]).split("#", 1)[0]
                if self._is_product_url(url):
                    last_modified_by_url.setdefault(url, None)
        urls = sorted(last_modified_by_url)
        if self.site.collapse_slug_variants:
            urls = collapse_slug_variants(urls)
        if self.site.url_group_pattern:
            urls = limit_urls_per_group(urls, re.compile(self.site.url_group_pattern), self.site.url_group_limit)
        return [self._target(url, last_modified_by_url[url]) for url in urls]

    def _model_name(self, soup: BeautifulSoup) -> str:
        element = soup.select_one(self.site.model_selector)
        if element is None:
            return ""
        model = collapse_whitespace(element.get_text(" "))
        for pattern in self._strip_patterns:
            model = pattern.sub("", model)
        if model.casefold().startswith(self.site.brand.casefold() + " "):
            model = model[len(self.site.brand) + 1:]
        model = model.strip(" -|")
        if self._extract_pattern is not None and (match := self._extract_pattern.search(model)):
            model = (match.group(1) if match.groups() else match.group(0)).strip(" -|")
        if self._model_lines_pattern is not None and (match := self._model_lines_pattern.match(model)):
            model = self._model_lines[re.sub(r"\s+", " ", match.group(0)).casefold()]
        return model

    def unmatched_models(self, models) -> list[str]:
        if not self._model_lines:
            return []
        return sorted({model for model in models if model.casefold() not in self._known_models})

    def extract(self, snapshot: Snapshot, html: str) -> list[Claim]:
        soup = BeautifulSoup(html, "lxml")
        model = self._model_name(soup)
        heading_element = soup.select_one(self.site.model_selector)
        heading = collapse_whitespace(heading_element.get_text(" ")) if heading_element is not None else model
        if not model:
            raise NotAHelmetPage(f"No model name at {self.site.model_selector}")
        if ACCESSORY_WORDS.search(model):
            raise NotAHelmetPage(f"Accessory: {model}")
        model_native = model if has_native_script(model) else None
        model = romanize(model)
        breadcrumb = breadcrumb_with_type(soup)

        content = soup.select_one(self.site.content_selector) or soup.body or soup
        for invisible in content.select("script, style, noscript, template"):
            invisible.decompose()
        if self.site.exclude_selectors:
            for excluded in content.select(", ".join(self.site.exclude_selectors)):
                excluded.replace_with(NavigableString(f" {EXCLUSION_MARKER} "))
        prose = collapse_whitespace(content.get_text(" "))
        image_alts = [collapse_whitespace(image["alt"]) for image in content.find_all("img", alt=True) if image["alt"].strip()]

        claim = ClaimFactory(
            self.source_id,
            snapshot,
            self.site.brand,
            model,
            EvidenceLabel.MANUFACTURER_CLAIMED,
            context=f"{self.site.brand} {self.site.market} website",
            region=region_for_market(self.site.market),
            model_native=model_native,
        )
        market_detail = f"stated on {self.site.brand} {self.site.market} site"

        claims: list[Claim] = []
        seen_certifications: set[str] = set()
        for match in find_certifications(prose):
            position = prose.find(match.matched_text)
            claims.append(
                claim(
                    ClaimField.CERTIFICATION,
                    match.certification_id,
                    _snippet_around(prose, position, position + len(match.matched_text)),
                    detail=market_detail,
                )
            )
            seen_certifications.add(match.certification_id)
        for alt_text in image_alts:
            for match in find_certifications(alt_text):
                if match.certification_id not in seen_certifications:
                    claims.append(
                        claim(ClaimField.CERTIFICATION, match.certification_id, alt_text, detail=f"{market_detail} (logo image)")
                    )
                    seen_certifications.add(match.certification_id)
        if not claims:
            raise NotAHelmetPage(f"No certification stated for {model}")

        type_text = heading if attributes.helmet_type(heading) else breadcrumb
        if type_text and (helmet_type_match := attributes.helmet_type(type_text)):
            claims.append(claim(ClaimField.HELMET_TYPE, helmet_type_match.value, type_text))

        for feature in attributes.features(prose):
            position = prose.find(feature.matched_text)
            claims.append(
                claim(ClaimField.FEATURE, feature.value, _snippet_around(prose, position, position + len(feature.matched_text)))
            )

        for window in _keyword_windows(prose, WEIGHT_KEYWORD):
            if weight := attributes.weight_grams(window):
                claims.append(claim(ClaimField.WEIGHT_GRAMS, weight.value, window.strip(), detail="size not stated"))
                break

        shell_materials_found: set[str] = set()
        for window in _keyword_windows(prose, SHELL_KEYWORD, attributes.OTHER_PART_WORDS):
            for material in attributes.shell_materials(window):
                if material.value not in shell_materials_found:
                    shell_materials_found.add(material.value)
                    claims.append(claim(ClaimField.SHELL_MATERIAL, material.value, window.strip()))

        if retention := attributes.unambiguous_retention(prose):
            position = prose.find(retention.matched_text)
            claims.append(
                claim(ClaimField.RETENTION, retention.value, _snippet_around(prose, position, position + len(retention.matched_text)))
            )
        else:
            for window in _keyword_windows(prose, RETENTION_KEYWORD, attributes.OTHER_PART_WORDS):
                if retention := attributes.retention(window):
                    claims.append(claim(ClaimField.RETENTION, retention.value, window.strip()))
                    break

        claims.append(claim(ClaimField.PRODUCT_URL, snapshot.url, heading))
        return claims
