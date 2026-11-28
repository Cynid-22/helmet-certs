import pytest

from helmet_scraper.claims import ClaimField, EvidenceLabel
from helmet_scraper.sources.base import NotAHelmetPage, check_snippets
from helmet_scraper.sources.manufacturer import ManufacturerSite, ManufacturerSource, collapse_slug_variants

from conftest import read_fixture, save_snapshot

PRODUCT_URL = "https://acme.example/products/racer-one.html"


def make_source(**overrides) -> ManufacturerSource:
    defaults = dict(
        id="acme-us",
        brand="ACME",
        market="US",
        sitemaps=["https://acme.example/sitemap.xml"],
        product_url_include=r"^https://acme\.example/products/[a-z0-9-]+\.html$",
        exclude_selectors=[".related"],
        model_strip_patterns=[r"\s*\|.*$"],
    )
    return ManufacturerSource(ManufacturerSite(**(defaults | overrides)))


def values(claims, field):
    return {claim.value for claim in claims if claim.field == field}


@pytest.fixture
def product_claims(snapshot_store):
    html = read_fixture("manufacturer_product_synthetic.html")
    source = make_source()
    claims = source.extract(save_snapshot(snapshot_store, PRODUCT_URL, source.source_id, html), html)
    assert check_snippets(claims, html).rejected == []
    return claims


def test_model_name_has_brand_and_graphic_removed(product_claims):
    assert {claim.model for claim in product_claims} == {"Racer One"}


def test_certifications_come_only_from_scoped_content(product_claims):
    assert values(product_claims, ClaimField.CERTIFICATION) == {"snell_m2025d", "dot"}


def test_certifications_record_market_and_label(product_claims):
    certification = next(claim for claim in product_claims if claim.field == ClaimField.CERTIFICATION)
    assert certification.label == EvidenceLabel.MANUFACTURER_CLAIMED
    assert certification.detail == "stated on ACME US site"


def test_specs_and_features_are_extracted(product_claims):
    assert values(product_claims, ClaimField.WEIGHT_GRAMS) == {"1450"}
    assert values(product_claims, ClaimField.SHELL_MATERIAL) == {"carbon"}
    assert values(product_claims, ClaimField.RETENTION) == {"double-d"}
    assert values(product_claims, ClaimField.FEATURE) == {"pinlock_ready", "eqrs"}
    assert values(product_claims, ClaimField.PRODUCT_URL) == {PRODUCT_URL}


def test_logo_alt_text_is_used_when_prose_has_no_certification(snapshot_store):
    html = '<main><h1>Racer Two</h1><img alt="Snell DOT Logo" src="l.png"></main>'
    source = make_source()
    claims = source.extract(save_snapshot(snapshot_store, PRODUCT_URL, source.source_id, html), html)
    [certification] = [claim for claim in claims if claim.field == ClaimField.CERTIFICATION]
    assert certification.value == "dot"
    assert certification.snippet == "Snell DOT Logo"
    assert check_snippets(claims, html).rejected == []


def test_page_without_certification_is_skipped(snapshot_store):
    html = "<main><h1>Racer Three</h1><p>A great helmet.</p></main>"
    source = make_source()
    with pytest.raises(NotAHelmetPage):
        source.extract(save_snapshot(snapshot_store, PRODUCT_URL, source.source_id, html), html)


def test_accessory_page_is_skipped(snapshot_store):
    html = "<main><h1>Racer One Pinlock Insert Lens</h1><p>ECE 22.06</p></main>"
    source = make_source()
    with pytest.raises(NotAHelmetPage):
        source.extract(save_snapshot(snapshot_store, PRODUCT_URL, source.source_id, html), html)


def test_discovery_filters_sitemap_and_collapses_graphic_variants():
    sitemap = """<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://acme.example/products/racer-one.html</loc></url>
      <url><loc>https://acme.example/products/racer-one-midnight.html</loc></url>
      <url><loc>https://acme.example/products/racer-one-visor.html</loc></url>
      <url><loc>https://acme.example/about.html</loc></url>
    </urlset>"""
    source = make_source(collapse_slug_variants=True)
    targets = source.discover(lambda target: sitemap)
    assert [target.url for target in targets] == [PRODUCT_URL]


def test_discovery_reads_listing_pages():
    listing = '<a href="/products/racer-one.html">Racer</a><a href="/news.html">News</a>'
    source = make_source(sitemaps=[], listing_pages=["https://acme.example/helmets"])
    assert [target.url for target in source.discover(lambda target: listing)] == [PRODUCT_URL]


def test_collapse_keeps_distinct_models_with_shared_suffix():
    urls = ["https://a.test/corsair-x-variation", "https://a.test/corsair-x-rc-variation"]
    assert collapse_slug_variants(urls) == urls


def test_sitemaps_are_never_rendered_but_product_pages_follow_the_site_setting():
    sitemap = """<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://acme.example/products/racer-one.html</loc></url></urlset>"""
    fetched = []

    def fetch_text(target):
        fetched.append(target)
        return sitemap

    source = make_source(render=True)
    [product] = source.discover(fetch_text)
    assert [target.render for target in fetched] == [False]
    assert product.render is True


def test_evidence_quotes_the_original_heading_even_when_the_model_name_is_cleaned(snapshot_store):
    html = "<main><h1>K3 DOT(E2206) - MONO MATT CARBON</h1><p>Certified DOT FMVSS 218.</p></main>"
    source = make_source(model_strip_patterns=[r"\s+DOT\(E2206\)"])
    claims = source.extract(save_snapshot(snapshot_store, PRODUCT_URL, source.source_id, html), html)
    assert {claim.model for claim in claims} == {"K3 - MONO MATT CARBON"}
    assert check_snippets(claims, html).rejected == []
    product_url_claim = next(claim for claim in claims if claim.field == ClaimField.PRODUCT_URL)
    assert product_url_claim.snippet == "K3 DOT(E2206) - MONO MATT CARBON"


def test_model_extract_pattern_keeps_only_the_model_part_of_the_heading(snapshot_store):
    html = "<main><h1>AX9 MPLK - MONO GLOSSY CARBON</h1><p>DOT FMVSS 218</p></main>"
    source = make_source(model_extract_pattern=r"^(.+?)\s+-\s+")
    claims = source.extract(save_snapshot(snapshot_store, PRODUCT_URL, source.source_id, html), html)
    assert {claim.model for claim in claims} == {"AX9 MPLK"}


def test_model_extract_pattern_that_does_not_match_leaves_the_name_alone(snapshot_store):
    html = "<main><h1>Racer One</h1><p>DOT FMVSS 218</p></main>"
    source = make_source(model_extract_pattern=r"^(.+?)\s+-\s+")
    claims = source.extract(save_snapshot(snapshot_store, PRODUCT_URL, source.source_id, html), html)
    assert {claim.model for claim in claims} == {"Racer One"}


def lines_source(lines):
    return make_source(model_lines=lines)


def model_of(source, snapshot_store, heading):
    html = f"<main><h1>{heading}</h1><p>DOT FMVSS 218</p></main>"
    claims = source.extract(save_snapshot(snapshot_store, PRODUCT_URL, source.source_id, html), html)
    return claims[0].model


def test_model_lines_cut_colour_names_down_to_the_listed_model(snapshot_store):
    source = lines_source(["AX9", "K1 S"])
    assert model_of(source, snapshot_store, "AX9 STEPPA MATT CARBON/GREY/SAND") == "AX9"
    assert model_of(source, snapshot_store, "k1   s bezzecchi 2023") == "K1 S"


def test_model_lines_prefer_the_longest_matching_line(snapshot_store):
    source = lines_source(["K5", "K5 Jet Evo"])
    assert model_of(source, snapshot_store, "K5 JET EVO SPEED") == "K5 Jet Evo"
    assert model_of(source, snapshot_store, "K5 BLACK") == "K5"


def test_model_lines_need_a_word_boundary(snapshot_store):
    source = lines_source(["K1"])
    assert model_of(source, snapshot_store, "K1S BLACK") == "K1S BLACK"


def test_unlisted_names_are_reported_as_unmatched(snapshot_store):
    source = lines_source(["AX9"])
    assert source.unmatched_models({"AX9", "Corsa R RED", "AX9 extra"}) == ["AX9 extra", "Corsa R RED"]
    assert make_source().unmatched_models({"Anything"}) == []


def test_excluded_menu_does_not_break_the_quoted_evidence(snapshot_store):
    html = (
        '<main><div class="swiper-wrapper">K6 S BRAVEN HELMET DOT (E2206) K7 DAMASCUS HELMET DOT (E2206)</div>'
        "<h1>K1 S BLACK</h1><p>Certified DOT FMVSS 218 for the US market.</p></main>"
    )
    source = make_source(exclude_selectors=[".swiper-wrapper"])
    claims = source.extract(save_snapshot(snapshot_store, PRODUCT_URL, source.source_id, html), html)
    dot = next(claim for claim in claims if claim.value == "dot")
    assert "BRAVEN" not in dot.snippet and "\ue000" not in dot.snippet
    assert "DOT FMVSS 218" in dot.snippet
    assert check_snippets(claims, html).rejected == []


def test_a_certification_only_inside_an_excluded_box_is_not_a_claim(snapshot_store):
    html = '<main><div class="swiper-wrapper">Other helmet DOT FMVSS 218</div><h1>K1 S</h1><p>Nothing here.</p></main>'
    source = make_source(exclude_selectors=[".swiper-wrapper"])
    with pytest.raises(NotAHelmetPage):
        source.extract(save_snapshot(snapshot_store, PRODUCT_URL, source.source_id, html), html)


def test_chinese_model_name_is_kept_and_romanized(snapshot_store):
    html = "<main><h1>野马 YM-829</h1><p>符合GB811-2022标准</p></main>"
    source = make_source()
    claims = source.extract(save_snapshot(snapshot_store, PRODUCT_URL, source.source_id, html), html)
    assert claims[0].model == "Yema YM-829"
    assert claims[0].model_native == "野马 YM-829"
    assert values(claims, ClaimField.CERTIFICATION) == {"gb_811"}


def test_thai_model_name_is_kept_and_romanized(snapshot_store):
    html = "<main><h1>อินเด็กซ์ ไททั่น</h1><p>มอก. 369-2557</p></main>"
    source = make_source()
    claims = source.extract(save_snapshot(snapshot_store, PRODUCT_URL, source.source_id, html), html)
    assert claims[0].model_native == "อินเด็กซ์ ไททั่น"
    assert claims[0].model.isascii() and claims[0].model


def test_latin_model_name_has_no_native_name(snapshot_store):
    source = make_source()
    html = "<main><h1>Titan</h1><p>DOT</p></main>"
    claims = source.extract(save_snapshot(snapshot_store, PRODUCT_URL, source.source_id, html), html)
    assert claims[0].model == "Titan" and claims[0].model_native is None


def test_native_model_lines_count_as_covered_after_romanizing():
    source = lines_source(["野马"])
    assert source.unmatched_models({"Yema", "Other"}) == ["Other"]
