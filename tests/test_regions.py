import json

import pytest

from helmet_scraper.claims import ClaimField
from helmet_scraper.names import NameOverrides
from helmet_scraper.regions import region_for_market
from helmet_scraper.resolve import resolve_helmets
from helmet_scraper.sources.base import check_snippets
from helmet_scraper.sources.certimoov import CertimoovSource
from helmet_scraper.sources.manufacturer import ManufacturerSite, ManufacturerSource
from helmet_scraper.sources.sharp import SharpSource
from helmet_scraper.sources.snell import SNELL_LISTS, SnellSource

from conftest import make_claim, read_fixture, save_snapshot


def overrides_with(tmp_path, equivalents=None) -> NameOverrides:
    (tmp_path / "equivalent_models.json").write_text(json.dumps(equivalents or []))
    return NameOverrides.load(tmp_path)


def certification(model, region, value, source_id="s", brand="Shoei"):
    return make_claim(brand=brand, model=model, region=region, value=value, source_id=source_id, snippet=model)


@pytest.mark.parametrize(
    ("market", "region"),
    [("US", "US"), ("us", "US"), ("EU", "EU"), ("UK", "EU"), ("DE", "EU"), ("Global", None), ("AU", "AU")],
)
def test_region_for_market(market, region):
    assert region_for_market(market) == region


def test_same_model_name_in_two_markets_becomes_two_rows(tmp_path):
    claims = [certification("Neotec 3", "US", "dot"), certification("Neotec 3", "EU", "ece_22_06")]
    helmets = resolve_helmets(claims, overrides_with(tmp_path))
    by_region = {helmet.region: [c.id for c in helmet.certifications] for helmet in helmets}
    assert by_region == {"US": ["dot"], "EU": ["ece_22_06"]}


def test_same_name_rows_link_to_each_other(tmp_path):
    claims = [certification("Neotec 3", "US", "dot"), certification("Neotec 3", "EU", "ece_22_06")]
    us, eu = sorted(resolve_helmets(claims, overrides_with(tmp_path)), key=lambda helmet: helmet.region)[::-1]
    assert [equivalent.id for equivalent in eu.equivalents] == [us.id]
    assert eu.equivalents[0].region == "US"


def test_global_claims_attach_to_every_regional_row(tmp_path):
    claims = [
        certification("Neotec 3", "US", "dot"),
        certification("Neotec 3", "EU", "ece_22_06"),
        make_claim(brand="SHOEI", model="NEOTEC 3", region=None, value="fim_frhphe_01", source_id="fim", snippet="x"),
    ]
    helmets = resolve_helmets(claims, overrides_with(tmp_path))
    assert len(helmets) == 2
    assert all("fim_frhphe_01" in [c.id for c in helmet.certifications] for helmet in helmets)


def test_global_claim_without_regional_row_stays_one_regionless_row(tmp_path):
    helmets = resolve_helmets([certification("X-Fourteen", None, "fim_frhphe_01", "fim")], overrides_with(tmp_path))
    assert [(helmet.region, helmet.id) for helmet in helmets] == [(None, "shoei-x-fourteen")]


def test_manual_equivalent_links_different_names_across_markets(tmp_path):
    claims = [certification("X-Fifteen", "US", "dot"), certification("X-SPR Pro", "EU", "ece_22_06")]
    equivalents = [{"brand": "Shoei", "models": ["X-Fifteen", "X-SPR Pro"], "note": "US and EU names of one design"}]
    helmets = {helmet.model: helmet for helmet in resolve_helmets(claims, overrides_with(tmp_path, equivalents))}
    assert helmets["X-Fifteen"].equivalents[0].model == "X-SPR Pro"
    assert helmets["X-Fifteen"].equivalents[0].note == "US and EU names of one design"
    assert helmets["X-SPR Pro"].equivalents[0].region == "US"
    assert [c.id for c in helmets["X-Fifteen"].certifications] == ["dot"]


def test_unlinked_helmets_have_no_equivalents(tmp_path):
    helmets = resolve_helmets([certification("Neotec 3", "EU", "ece_22_06")], overrides_with(tmp_path))
    assert helmets[0].equivalents == []


def test_sources_set_their_region(snapshot_store):
    sharp_html = read_fixture("sharp_helmet_synthetic.html")
    snapshot = save_snapshot(snapshot_store, "https://sharp.dft.gov.uk/helmets/acme-racer-one/", "sharp", sharp_html)
    assert {claim.region for claim in SharpSource().extract(snapshot, sharp_html)} == {"EU"}

    certimoov_html = read_fixture("certimoov_test_synthetic.html")
    snapshot = save_snapshot(snapshot_store, "https://www.certimoov.com/les-tests/moto/x", "certimoov", certimoov_html)
    assert {claim.region for claim in CertimoovSource().extract(snapshot, certimoov_html)} == {"EU"}

    snell_html = read_fixture("snell_list_synthetic.html")
    snapshot = save_snapshot(snapshot_store, SNELL_LISTS[0].url, "snell", snell_html)
    assert {claim.region for claim in SnellSource().extract(snapshot, snell_html)} == {"US"}


@pytest.mark.parametrize(("market", "region"), [("US", "US"), ("UK", "EU"), ("Global", None)])
def test_manufacturer_claims_take_region_from_market(snapshot_store, market, region):
    site = ManufacturerSite(id="acme", brand="ACME", market=market, product_url_include=".*")
    source = ManufacturerSource(site)
    html = read_fixture("manufacturer_product_synthetic.html")
    snapshot = save_snapshot(snapshot_store, "https://acme.example/products/racer-one.html", source.source_id, html)
    claims = source.extract(snapshot, html)
    assert {claim.region for claim in claims} == {region}
    assert check_snippets(claims, html).rejected == []
    assert any(claim.field == ClaimField.CERTIFICATION for claim in claims)
