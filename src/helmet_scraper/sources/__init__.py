from helmet_scraper.paths import ProjectPaths
from helmet_scraper.sources.base import Source
from helmet_scraper.sources.certimoov import CertimoovSource
from helmet_scraper.sources.fim import FimSource
from helmet_scraper.sources.manufacturer import ManufacturerSource, load_manufacturer_sites
from helmet_scraper.sources.research import ResearchSource
from helmet_scraper.sources.sharp import SharpSource
from helmet_scraper.sources.snell import SnellSource

CENTRAL_SOURCES: tuple[Source, ...] = (FimSource(), SharpSource(), SnellSource(), CertimoovSource())
MANUFACTURER_SOURCES: tuple[Source, ...] = tuple(
    ManufacturerSource(site) for site in load_manufacturer_sites(ProjectPaths().manufacturers_config)
)
RESEARCH_SOURCE = ResearchSource()
ALL_SOURCES: dict[str, Source] = {
    source.source_id: source for source in (*CENTRAL_SOURCES, *MANUFACTURER_SOURCES, RESEARCH_SOURCE)
}
