from dataclasses import dataclass

from bs4 import BeautifulSoup

from helmet_scraper.certifications import find_certifications
from helmet_scraper.claims import Claim, ClaimField, EvidenceLabel
from helmet_scraper.fetching import FetchTarget
from helmet_scraper.names import collapse_whitespace
from helmet_scraper.snapshots import Snapshot
from helmet_scraper.sources.base import ClaimFactory, FetchText

FIM_PUBLIC_PAGE_BASE = "https://www.frhp.org/p/public/"
MANUFACTURER_ITEM_SELECTOR = ".mx-name-manufacturerList > ul > li"
PRODUCT_ITEM_SELECTOR = ".mx-name-manufacturerProductList > ul > li"
ALTERNATE_NAME_SEPARATOR = "|"


@dataclass(frozen=True)
class FimList:
    page_name: str
    certification_id: str
    helmet_type: str

    @property
    def url(self) -> str:
        return FIM_PUBLIC_PAGE_BASE + self.page_name


FIM_LISTS = (
    FimList("Public_Circuit_Helmets_Homologated_Helmets_FRHPhe_01", "fim_frhphe_01", "full-face"),
    FimList("Public_Circuit_Helmets_Homologated_Helmets_FRHPhe_02", "fim_frhphe_02_circuit", "full-face"),
    FimList("Public_Circuit_Helmets_Homologated_Helmets_FRHPhe_02_Off_Road", "fim_frhphe_02_offroad", "off-road"),
)

FIM_LISTS_BY_URL = {fim_list.url: fim_list for fim_list in FIM_LISTS}


class EmptyFimListing(Exception):
    pass


class FimSource:
    source_id = "fim"

    def discover(self, fetch_text: FetchText) -> list[FetchTarget]:
        return [
            FetchTarget(
                url=fim_list.url,
                source_id=self.source_id,
                render=True,
                wait_for_selector=f"{PRODUCT_ITEM_SELECTOR} h5",
            )
            for fim_list in FIM_LISTS
        ]

    def extract(self, snapshot: Snapshot, html: str) -> list[Claim]:
        fim_list = FIM_LISTS_BY_URL[snapshot.url]
        soup = BeautifulSoup(html, "lxml")
        heading_element = soup.find("h1")
        if heading_element is None:
            raise EmptyFimListing(f"No page heading in {snapshot.url}")
        heading = collapse_whitespace(heading_element.get_text(" "))

        claims: list[Claim] = []
        for manufacturer_item in soup.select(MANUFACTURER_ITEM_SELECTOR):
            brand_element = manufacturer_item.find("h3")
            if brand_element is None:
                continue
            brand = collapse_whitespace(brand_element.get_text(" "))
            for product_item in manufacturer_item.select(PRODUCT_ITEM_SELECTOR):
                model_element = product_item.find("h5")
                if model_element is None:
                    continue
                listing_entry = collapse_whitespace(model_element.get_text(" "))
                claims.extend(
                    self._claims_for_entry(snapshot, fim_list, heading, brand, listing_entry)
                )

        if not claims:
            raise EmptyFimListing(f"No helmets found in {snapshot.url}")
        return claims

    def _claims_for_entry(
        self,
        snapshot: Snapshot,
        fim_list: FimList,
        heading: str,
        brand: str,
        listing_entry: str,
    ) -> list[Claim]:
        names = [name.strip() for name in listing_entry.split(ALTERNATE_NAME_SEPARATOR) if name.strip()]
        primary_model, alternate_names = names[0], names[1:]
        claim = ClaimFactory(
            self.source_id, snapshot, brand, primary_model, EvidenceLabel.OFFICIAL_LISTING, f"{heading} / {brand}"
        )
        claims = [
            claim(ClaimField.CERTIFICATION, fim_list.certification_id, listing_entry),
            claim(ClaimField.HELMET_TYPE, fim_list.helmet_type, heading),
        ]
        claims.extend(claim(ClaimField.ALTERNATE_NAME, name, listing_entry) for name in alternate_names)
        claims.extend(
            claim(ClaimField.CERTIFICATION, match.certification_id, listing_entry)
            for match in find_certifications(listing_entry)
        )
        return claims
