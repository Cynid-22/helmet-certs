import re

from bs4 import BeautifulSoup

from helmet_scraper import attributes
from helmet_scraper.certifications import find_certifications
from helmet_scraper.claims import Claim, ClaimField, EvidenceLabel, rating_value
from helmet_scraper.fetching import FetchTarget
from helmet_scraper.names import collapse_whitespace
from helmet_scraper.regions import REGION_EU
from helmet_scraper.snapshots import Snapshot
from helmet_scraper.sources.base import ClaimFactory, FetchText, NotAHelmetPage, parse_sitemap, visible_text

SHARP_HELMET_SITEMAP = "https://sharp.dft.gov.uk/helmet-sitemap.xml"
SHARP_HELMET_PAGE = re.compile(r"^https://sharp\.dft\.gov\.uk/helmets/[^/]+/$")
STAR_RATING_SENTENCE = re.compile(r"received an? ([1-5]) Star safety rating", re.IGNORECASE)
DETAILS_SELECTOR = ".helmet-details table tr"
FEATURES_SELECTOR = ".helmet-features strong"


class SharpSource:
    source_id = "sharp"

    def discover(self, fetch_text: FetchText) -> list[FetchTarget]:
        pages, _ = parse_sitemap(fetch_text(FetchTarget(SHARP_HELMET_SITEMAP, self.source_id)))
        return [
            FetchTarget(url=page.url, source_id=self.source_id, source_last_modified=page.last_modified)
            for page in pages
            if SHARP_HELMET_PAGE.match(page.url)
        ]

    def extract(self, snapshot: Snapshot, html: str) -> list[Claim]:
        soup = BeautifulSoup(html, "lxml")
        details = {
            collapse_whitespace(row.th.get_text(" ")): row.td
            for row in soup.select(DETAILS_SELECTOR)
            if row.th is not None and row.td is not None
        }
        if "Manufacturer" not in details or "Model" not in details:
            raise NotAHelmetPage(snapshot.url)

        def cell_text(label: str) -> str:
            cell = details.get(label)
            return collapse_whitespace(cell.get_text(" ")) if cell is not None else ""

        brand, model = cell_text("Manufacturer"), cell_text("Model")
        test_date = cell_text("Test date")
        claim = ClaimFactory(
            self.source_id,
            snapshot,
            brand,
            model,
            EvidenceLabel.MANUFACTURER_CLAIMED,
            context=f"SHARP test date: {test_date}" if test_date else None,
            region=REGION_EU,
        )
        claims: list[Claim] = []

        rating = STAR_RATING_SENTENCE.search(visible_text(html))
        if rating:
            claims.append(
                claim(
                    ClaimField.RATING,
                    rating_value("sharp", rating.group(1)),
                    rating.group(0),
                    label=EvidenceLabel.INDEPENDENT_RATING,
                )
            )

        standard = cell_text("Standard")
        claims.extend(
            claim(ClaimField.CERTIFICATION, match.certification_id, standard)
            for match in find_certifications(standard)
        )

        helmet_type_text = cell_text("Helmet type")
        if helmet_type_match := attributes.helmet_type(helmet_type_text):
            claims.append(claim(ClaimField.HELMET_TYPE, helmet_type_match.value, helmet_type_text))

        weight_text = cell_text("Helmet weight")
        if weight_match := attributes.weight_grams(weight_text):
            claims.append(claim(ClaimField.WEIGHT_GRAMS, weight_match.value, weight_text, detail="size not stated"))

        if sizes_text := cell_text("Helmet sizes"):
            claims.append(claim(ClaimField.SIZES, ",".join(sizes_text.split()), sizes_text))

        retention_text = cell_text("Retention system")
        if retention_match := attributes.retention(retention_text):
            claims.append(claim(ClaimField.RETENTION, retention_match.value, retention_text))

        materials_text = cell_text("Materials")
        claims.extend(
            claim(ClaimField.SHELL_MATERIAL, material.value, materials_text)
            for material in attributes.shell_materials(materials_text)
        )

        for feature_element in soup.select(FEATURES_SELECTOR):
            feature_text = collapse_whitespace(feature_element.get_text(" "))
            claims.extend(
                claim(ClaimField.FEATURE, feature.value, feature_text) for feature in attributes.features(feature_text)
            )

        website_cell = details.get("Manufacturer's Website")
        website_link = website_cell.find("a") if website_cell is not None else None
        if website_link is not None and website_link.get("href"):
            claims.append(
                claim(ClaimField.PRODUCT_URL, website_link["href"].strip(), collapse_whitespace(website_link.get_text(" ")))
            )
        return claims
