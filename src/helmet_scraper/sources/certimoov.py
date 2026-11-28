import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from helmet_scraper import attributes
from helmet_scraper.claims import Claim, ClaimField, EvidenceLabel, rating_value
from helmet_scraper.fetching import FetchTarget
from helmet_scraper.names import collapse_whitespace, strip_company_words
from helmet_scraper.regions import REGION_EU
from helmet_scraper.snapshots import Snapshot
from helmet_scraper.sources.base import ClaimFactory, FetchText, NotAHelmetPage

CERTIMOOV_LIST_URL = "https://www.certimoov.com/les-tests/moto"
DETAIL_PATH = re.compile(r"^/les-tests/moto/[a-z0-9-]+$")
PAGE_LINK = re.compile(r"[?&]page=(\d+)")
SCORE = re.compile(r"^[0-5](?:\.5)?$")
BRAND_PREFIX_SEPARATORS = " -"


def _list_page_url(page_number: int) -> str:
    return CERTIMOOV_LIST_URL if page_number == 0 else f"{CERTIMOOV_LIST_URL}?page={page_number}"


def _detail_urls(list_html: str) -> list[str]:
    soup = BeautifulSoup(list_html, "lxml")
    return [
        urljoin(CERTIMOOV_LIST_URL, link["href"])
        for link in soup.select(".les-test-title a[href]")
        if DETAIL_PATH.match(link["href"])
    ]


def _last_page_number(list_html: str) -> int:
    page_numbers = [int(match.group(1)) for match in PAGE_LINK.finditer(list_html)]
    return max(page_numbers, default=0)


def _model_from_title(title: str, brand: str) -> str:
    for brand_variant in dict.fromkeys([brand, strip_company_words(brand)]):
        if not brand_variant:
            continue
        prefix = re.match(rf"^{re.escape(brand_variant)}s?(?=[\s-]|$)", title, re.IGNORECASE)
        if prefix:
            remainder = title[prefix.end():].lstrip(BRAND_PREFIX_SEPARATORS)
            if remainder:
                return remainder
    return title


class CertimoovSource:
    source_id = "certimoov"

    def discover(self, fetch_text: FetchText) -> list[FetchTarget]:
        first_page = fetch_text(FetchTarget(_list_page_url(0), self.source_id))
        detail_urls = _detail_urls(first_page)
        for page_number in range(1, _last_page_number(first_page) + 1):
            detail_urls.extend(_detail_urls(fetch_text(FetchTarget(_list_page_url(page_number), self.source_id))))
        unique_urls = list(dict.fromkeys(detail_urls))
        return [FetchTarget(url=url, source_id=self.source_id) for url in unique_urls]

    def extract(self, snapshot: Snapshot, html: str) -> list[Claim]:
        soup = BeautifulSoup(html, "lxml")
        title_element = soup.find("h1")
        fields = {
            collapse_whitespace(field.select_one(".field--label").get_text(" ")): collapse_whitespace(
                field.select_one(".field--item").get_text(" ")
            )
            for field in soup.select(".paragraph--type--dropdown .field")
            if field.select_one(".field--label") and field.select_one(".field--item")
        }
        rating_element = soup.select_one(".field--name-field-rating")
        if title_element is None or "Marque" not in fields or rating_element is None:
            raise NotAHelmetPage(snapshot.url)

        title = collapse_whitespace(title_element.get_text(" "))
        brand = fields["Marque"]
        score = collapse_whitespace(rating_element.get_text(" "))
        context_parts = [
            f"{label} {fields[label]}" for label in ("Année de test", "Taille testée", "Catégorie") if label in fields
        ]
        claim = ClaimFactory(
            self.source_id,
            snapshot,
            brand,
            _model_from_title(title, brand),
            EvidenceLabel.INDEPENDENT_RATING,
            context="Certimoov: " + ", ".join(context_parts) if context_parts else None,
            region=REGION_EU,
        )
        claims: list[Claim] = []
        if SCORE.match(score):
            claims.append(claim(ClaimField.RATING, rating_value("certimoov", score), f"{title} {score}"))
        type_text = fields.get("Type", "")
        if type_text and (helmet_type_match := attributes.helmet_type(type_text)):
            claims.append(
                claim(ClaimField.HELMET_TYPE, helmet_type_match.value, type_text, label=EvidenceLabel.INDEPENDENT_RATING)
            )
        return claims
