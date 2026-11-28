import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

from helmet_scraper import attributes
from helmet_scraper.claims import Claim, ClaimField, EvidenceLabel
from helmet_scraper.fetching import FetchTarget
from helmet_scraper.names import collapse_whitespace
from helmet_scraper.regions import REGION_US
from helmet_scraper.snapshots import Snapshot
from helmet_scraper.sources.base import ClaimFactory, FetchText, NotAHelmetPage

SNELL_LIST_BASE = "https://smf.org/certlist/"
ACTIVE_LIST_DATE = re.compile(r"ACTIVE LIST\s*-\s*[\d/]+", re.IGNORECASE)
EXPECTED_HEADER = ["Make", "Model", "Size", "Config"]


@dataclass(frozen=True)
class SnellList:
    standard_code: str
    certification_id: str

    @property
    def url(self) -> str:
        return f"{SNELL_LIST_BASE}std_{self.standard_code}.php"


SNELL_LISTS = (
    SnellList("M2025D", "snell_m2025d"),
    SnellList("M2025R", "snell_m2025r"),
    SnellList("M2020D", "snell_m2020d"),
    SnellList("M2020R", "snell_m2020r"),
    SnellList("CMR2016", "snell_cmr_2016"),
    SnellList("CMS2016", "snell_cms_2016"),
)
SNELL_LISTS_BY_URL = {snell_list.url: snell_list for snell_list in SNELL_LISTS}


class SnellSource:
    source_id = "snell"

    def discover(self, fetch_text: FetchText) -> list[FetchTarget]:
        return [FetchTarget(url=snell_list.url, source_id=self.source_id) for snell_list in SNELL_LISTS]

    def extract(self, snapshot: Snapshot, html: str) -> list[Claim]:
        snell_list = SNELL_LISTS_BY_URL[snapshot.url]
        soup = BeautifulSoup(html, "lxml")
        table = soup.find("table")
        if table is None:
            raise NotAHelmetPage(f"No table in {snapshot.url}")
        rows = [[collapse_whitespace(cell.get_text(" ")) for cell in row.find_all(["td", "th"])] for row in table.find_all("tr")]
        if not rows or rows[0][: len(EXPECTED_HEADER)] != EXPECTED_HEADER:
            raise NotAHelmetPage(f"Unexpected Snell table header in {snapshot.url}: {rows[:1]}")

        list_date = ACTIVE_LIST_DATE.search(soup.get_text(" "))
        context = f"Snell {snell_list.standard_code} " + (list_date.group(0) if list_date else "list")
        claims: list[Claim] = []
        for make, model, sizes, config, *_ in (row for row in rows[1:] if len(row) >= len(EXPECTED_HEADER)):
            if not make or not model:
                continue
            claim = ClaimFactory(
                self.source_id, snapshot, make, model, EvidenceLabel.OFFICIAL_LISTING, context, region=REGION_US
            )
            claims.append(
                claim(ClaimField.CERTIFICATION, snell_list.certification_id, model, detail=f"certified sizes: {sizes}" if sizes else None)
            )
            if config and (helmet_type_match := attributes.helmet_type(config)):
                claims.append(claim(ClaimField.HELMET_TYPE, helmet_type_match.value, config))
        if not claims:
            raise NotAHelmetPage(f"No helmets in {snapshot.url}")
        return claims
