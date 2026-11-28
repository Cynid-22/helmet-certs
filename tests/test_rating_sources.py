import pytest

from helmet_scraper.claims import ClaimField, EvidenceLabel
from helmet_scraper.fetching import FetchTarget
from helmet_scraper.sources.base import NotAHelmetPage, check_snippets
from helmet_scraper.sources.certimoov import CertimoovSource, _model_from_title
from helmet_scraper.sources.sharp import SHARP_HELMET_SITEMAP, SharpSource
from helmet_scraper.sources.snell import SNELL_LISTS, SnellSource

from conftest import no_network, read_fixture, save_snapshot

SHARP_PAGE_URL = "https://sharp.dft.gov.uk/helmets/acme-racer-one/"
SITEMAP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://sharp.dft.gov.uk/helmets/</loc></url>
  <url><loc>https://sharp.dft.gov.uk/helmets/acme-racer-one/</loc><lastmod>2026-05-01T10:00:00+00:00</lastmod></url>
</urlset>"""


def values(claims, field):
    return {claim.value for claim in claims if claim.field == field}


def extract_with_snippet_check(source, store, url, html):
    snapshot = save_snapshot(store, url, source.source_id, html)
    claims = source.extract(snapshot, html)
    assert check_snippets(claims, html).rejected == []
    return claims


def test_sharp_discovers_only_helmet_pages_with_lastmod():
    def fetch(target: FetchTarget) -> str:
        assert target.url == SHARP_HELMET_SITEMAP
        return SITEMAP_XML

    [target] = SharpSource().discover(fetch)
    assert target.url == SHARP_PAGE_URL
    assert target.source_last_modified.year == 2026


def test_sharp_extracts_rating_specs_and_standard(snapshot_store):
    claims = extract_with_snippet_check(SharpSource(), snapshot_store, SHARP_PAGE_URL, read_fixture("sharp_helmet_synthetic.html"))
    assert {(claim.brand, claim.model) for claim in claims} == {("ACME", "Racer One")}
    assert values(claims, ClaimField.RATING) == {"sharp:4"}
    assert values(claims, ClaimField.CERTIFICATION) == {"ece_22_06"}
    assert values(claims, ClaimField.WEIGHT_GRAMS) == {"1450"}
    assert values(claims, ClaimField.SIZES) == {"XS,S,M"}
    assert values(claims, ClaimField.HELMET_TYPE) == {"full-face"}
    assert values(claims, ClaimField.RETENTION) == {"double-d"}
    assert values(claims, ClaimField.SHELL_MATERIAL) == {"carbon"}
    assert values(claims, ClaimField.FEATURE) == {"pinlock_ready"}
    assert values(claims, ClaimField.PRODUCT_URL) == {"https://acme.example/racer-one"}
    rating = next(claim for claim in claims if claim.field == ClaimField.RATING)
    assert rating.label == EvidenceLabel.INDEPENDENT_RATING
    standard = next(claim for claim in claims if claim.field == ClaimField.CERTIFICATION)
    assert standard.label == EvidenceLabel.MANUFACTURER_CLAIMED


def test_sharp_non_helmet_page_is_skipped(snapshot_store):
    snapshot = save_snapshot(snapshot_store, SHARP_PAGE_URL, "sharp", "<html><body>News</body></html>")
    with pytest.raises(NotAHelmetPage):
        SharpSource().extract(snapshot, "<html><body>News</body></html>")


def test_snell_lists_are_static_and_cover_motorcycle_standards():
    urls = [target.url for target in SnellSource().discover(no_network)]
    assert urls == [snell_list.url for snell_list in SNELL_LISTS]
    assert any("M2025D" in url for url in urls)


def test_snell_extracts_each_row_with_certified_sizes(snapshot_store):
    claims = extract_with_snippet_check(
        SnellSource(), snapshot_store, SNELL_LISTS[0].url, read_fixture("snell_list_synthetic.html")
    )
    certifications = [claim for claim in claims if claim.field == ClaimField.CERTIFICATION]
    assert {(claim.brand, claim.model) for claim in certifications} == {
        ("ACME", "Racer One"),
        ("ACME Helmet, Ltd.", "Racer One"),
        ("Zeta Inc.", "Cruiser"),
    }
    assert all(claim.value == "snell_m2025d" for claim in certifications)
    assert {claim.detail for claim in certifications if claim.brand == "ACME Helmet, Ltd."} == {"certified sizes: XS/S, XL"}
    assert values(claims, ClaimField.HELMET_TYPE) == {"full-face", "open-face"}
    assert "ACTIVE LIST - 11/9/2026" in certifications[0].context


def test_certimoov_extracts_rating_and_strips_brand_from_title(snapshot_store):
    url = "https://www.certimoov.com/les-tests/moto/acme-racer-one"
    claims = extract_with_snippet_check(CertimoovSource(), snapshot_store, url, read_fixture("certimoov_test_synthetic.html"))
    assert {(claim.brand, claim.model) for claim in claims} == {("Acme", "RACER ONE")}
    assert values(claims, ClaimField.RATING) == {"certimoov:3.5"}
    assert values(claims, ClaimField.HELMET_TYPE) == {"full-face"}
    assert "Année de test 2024" in claims[0].context


@pytest.mark.parametrize(
    ("title", "brand", "model"),
    [
        ("6D HELMETS ATS-1", "6D Helmet", "ATS-1"),
        ("SHOEI NXR2", "Shoei", "NXR2"),
        ("LS2 - STREAM-II-M", "LS2", "STREAM-II-M"),
        ("ULTIMATE-SPEED - FLIP-UP-FF935SV", "Lidl", "ULTIMATE-SPEED - FLIP-UP-FF935SV"),
        ("Nolan X-Lite X-552", "Nolan", "X-Lite X-552"),
    ],
)
def test_certimoov_model_from_title(title, brand, model):
    assert _model_from_title(title, brand) == model


def test_certimoov_discovers_details_across_all_list_pages():
    list_page = '<a href="?page={last}">last</a><div class="les-test-title"><a href="/les-tests/moto/{slug}">x</a></div>'
    pages = {
        "https://www.certimoov.com/les-tests/moto": list_page.format(last=1, slug="first-helmet"),
        "https://www.certimoov.com/les-tests/moto?page=1": list_page.format(last=1, slug="second-helmet"),
    }
    targets = CertimoovSource().discover(lambda target: pages[target.url])
    assert [target.url.rsplit("/", 1)[-1] for target in targets] == ["first-helmet", "second-helmet"]
