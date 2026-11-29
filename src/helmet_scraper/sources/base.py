from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol
from xml.etree import ElementTree

from bs4 import BeautifulSoup

from helmet_scraper import attributes
from helmet_scraper.claims import Claim, ClaimField, EvidenceLabel
from helmet_scraper.fetching import FetchTarget
from helmet_scraper.names import collapse_whitespace
from helmet_scraper.snapshots import Snapshot

FetchText = Callable[[FetchTarget], str]
SITEMAP_NAMESPACE = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
BREADCRUMB_SELECTORS = "[class*='breadcrumb'], [id*='breadcrumb'], [aria-label*='readcrumb']"
MAX_BREADCRUMB_CHARACTERS = 300


class Source(Protocol):
    source_id: str

    def discover(self, fetch_text: FetchText) -> list[FetchTarget]: ...

    def extract(self, snapshot: Snapshot, html: str) -> list[Claim]: ...


class NotAHelmetPage(Exception):
    pass


def breadcrumb_text(soup: BeautifulSoup) -> str | None:
    for element in soup.select(BREADCRUMB_SELECTORS):
        text = collapse_whitespace(element.get_text(" "))
        if text and len(text) <= MAX_BREADCRUMB_CHARACTERS:
            return text
    return None


def breadcrumb_with_type(soup: BeautifulSoup) -> str | None:
    for element in soup.select(BREADCRUMB_SELECTORS):
        text = collapse_whitespace(element.get_text(" "))
        if len(text) <= MAX_BREADCRUMB_CHARACTERS and attributes.helmet_type(text):
            return text
    return None


@dataclass
class SnippetCheck:
    kept: list[Claim] = field(default_factory=list)
    rejected: list[Claim] = field(default_factory=list)


@dataclass(frozen=True)
class SitemapEntry:
    url: str
    last_modified: datetime | None


def visible_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for invisible in soup(["script", "style", "noscript", "template"]):
        invisible.decompose()
    image_alts = [image["alt"] for image in soup.find_all("img", alt=True) if image["alt"].strip()]
    return collapse_whitespace(" ".join([soup.get_text(" "), *image_alts]))


def check_snippets(claims: list[Claim], html: str) -> SnippetCheck:
    page_text = visible_text(html)
    check = SnippetCheck()
    for claim in claims:
        if collapse_whitespace(claim.snippet) in page_text:
            check.kept.append(claim)
        else:
            check.rejected.append(claim)
    return check


def _parse_sitemap_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def parse_sitemap(xml_text: str) -> tuple[list[SitemapEntry], list[str]]:
    root = ElementTree.fromstring(xml_text.encode("utf-8"))
    pages = [
        SitemapEntry(
            url=url_element.findtext("sm:loc", "", SITEMAP_NAMESPACE).strip(),
            last_modified=_parse_sitemap_date(url_element.findtext("sm:lastmod", None, SITEMAP_NAMESPACE)),
        )
        for url_element in root.findall("sm:url", SITEMAP_NAMESPACE)
    ]
    child_sitemaps = [
        sitemap_element.findtext("sm:loc", "", SITEMAP_NAMESPACE).strip()
        for sitemap_element in root.findall("sm:sitemap", SITEMAP_NAMESPACE)
    ]
    return pages, child_sitemaps


class ClaimFactory:
    def __init__(
        self,
        source_id: str,
        snapshot: Snapshot,
        brand: str,
        model: str,
        label: EvidenceLabel,
        context: str | None = None,
        region: str | None = None,
        model_native: str | None = None,
    ):
        self.source_id = source_id
        self.snapshot = snapshot
        self.brand = brand
        self.model = model
        self.label = label
        self.context = context
        self.region = region
        self.model_native = model_native

    def __call__(
        self,
        field: ClaimField,
        value: str,
        snippet: str,
        detail: str | None = None,
        label: EvidenceLabel | None = None,
    ) -> Claim:
        return Claim(
            source_id=self.source_id,
            brand=self.brand,
            model=self.model,
            model_native=self.model_native,
            region=self.region,
            field=field,
            value=value,
            detail=detail,
            source_url=self.snapshot.url,
            snapshot_sha256=self.snapshot.sha256,
            snippet=snippet,
            context=self.context,
            verified_at=self.snapshot.fetched_at.date(),
            label=label or self.label,
        )
