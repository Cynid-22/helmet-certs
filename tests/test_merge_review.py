import json
from datetime import date

import pytest

from helmet_scraper.build import build
from helmet_scraper.claims import ClaimField, write_claims
from helmet_scraper.merge_review import Verdict, apply_decisions, canonical_url, review_merges
from helmet_scraper.names import NameOverrides
from helmet_scraper.pipeline import claims_path
from helmet_scraper.resolve import resolve_helmets

from conftest import make_claim

FIM_PAGE_01 = "https://www.frhp.org/p/public/page_01"
FIM_PAGE_02 = "https://www.frhp.org/p/public/page_02"


def certification(model, source_id, source_url, value="fim_frhphe_01", brand="ARAI"):
    return make_claim(brand=brand, model=model, source_id=source_id, source_url=source_url, value=value, snippet=model)


def rating(model, source_id, source_url, brand="HJC"):
    return make_claim(
        brand=brand, model=model, source_id=source_id, source_url=source_url,
        field=ClaimField.RATING, value="sharp:4", snippet=model,
    )


def product_url(model, source_id, url, brand="HJC"):
    return make_claim(
        brand=brand, model=model, source_id=source_id, source_url=url,
        field=ClaimField.PRODUCT_URL, value=url, snippet=model,
    )


def review(claims, tmp_path):
    overrides = NameOverrides.load(tmp_path / "overrides")
    return review_merges(resolve_helmets(claims, overrides), overrides), overrides


def verdicts(reviews):
    return {review.models: review.verdict for review in reviews}


def test_rule1_two_entries_on_same_fim_page_are_different_helmets(tmp_path):
    claims = [
        certification("S-M10 FIM RACING #2", "fim", FIM_PAGE_02, "fim_frhphe_02_circuit", "Alpinestars"),
        certification("S-R10 FIM RACING #2", "fim", FIM_PAGE_02, "fim_frhphe_02_circuit", "Alpinestars"),
    ]
    [result], _ = review(claims, tmp_path)
    assert result.verdict == Verdict.DISTINCT
    assert any("same fim list page" in reason for reason in result.reasons)


def test_rule1_one_sharp_page_per_helmet_means_different_helmets(tmp_path):
    claims = [rating("RPHA 11", "sharp", "https://sharp/rpha-11/"), rating("RPHA 12", "sharp", "https://sharp/rpha-12/")]
    [result], _ = review(claims, tmp_path)
    assert result.verdict == Verdict.DISTINCT
    assert any("sharp has a separate page" in reason for reason in result.reasons)


def test_rule1_same_helmet_on_two_fim_pages_is_not_distinct_for_that_reason(tmp_path):
    claims = [
        certification("RX-7X FIM Racing #1", "fim", FIM_PAGE_01),
        certification("RX-7X FIM Racing#2", "fim", FIM_PAGE_02, "fim_frhphe_02_circuit"),
    ]
    [result], _ = review(claims, tmp_path)
    assert result.verdict == Verdict.SAFE_MERGE
    assert any("label" in reason for reason in result.reasons)


@pytest.mark.parametrize(
    ("first", "second"),
    [("S-M10 FIM RACING #2", "S-R10 FIM RACING #2"), ("RPHA 1", "RPHA 1N"), ("RPHA 11", "RPHA 12"), ("CK-6", "CK-6K"), ("Chaser", "Chaser X"),
     ("DEREK Ⅲ", "DEREK Ⅳ"), ("LENNON", "LENNON Ⅱ")],
)
def test_rule2_different_model_codes_are_different_helmets(tmp_path, first, second):
    claims = [rating(first, "sharp", "https://sharp/a"), make_claim(brand="HJC", model=second, source_id="certimoov", source_url="https://c/b")]
    [result], _ = review(claims, tmp_path)
    assert result.verdict == Verdict.DISTINCT
    assert any("model codes differ" in reason for reason in result.reasons)


def test_rule2_word_difference_is_left_to_a_human(tmp_path):
    claims = [
        rating("FF320 Stream", "sharp", "https://sharp/a", "LS2"),
        make_claim(brand="LS2", model="FF320 Stream Evo", source_id="certimoov", source_url="https://c/b"),
    ]
    [result], _ = review(claims, tmp_path)
    assert result.verdict == Verdict.NEEDS_REVIEW


def test_rule3_shared_product_page_merges_even_when_names_are_unalike(tmp_path):
    url = "https://www.hjchelmets.eu/products/f100-modular/"
    claims = [
        product_url("F100", "sharp", url),
        product_url("F100 Modular Motorcycle Helmet Black", "maker-hjc-eu", url.replace("www.", "").rstrip("/")),
    ]
    [result], _ = review(claims, tmp_path)
    assert result.verdict == Verdict.SAFE_MERGE
    assert any("same product page" in reason for reason in result.reasons)


def test_rule3_page_shared_by_three_helmets_is_ignored(tmp_path):
    url = "https://hjchelmets.eu/collections/all"
    claims = [product_url(model, f"s{index}", url) for index, model in enumerate(["Alpha 1", "Bravo 2", "Charlie 3"])]
    reviews, _ = review(claims, tmp_path)
    assert reviews == []


def test_conflicting_rules_go_to_a_human(tmp_path):
    url = "https://hjchelmets.eu/products/shared"
    claims = [
        rating("RPHA 11", "sharp", "https://sharp/rpha-11/"),
        product_url("RPHA 11", "sharp", url),
        rating("RPHA 12", "sharp", "https://sharp/rpha-12/"),
        product_url("RPHA 12", "sharp", url),
    ]
    [result], _ = review(claims, tmp_path)
    assert result.verdict == Verdict.NEEDS_REVIEW
    assert result.reasons[0] == "conflicting signals"


def test_canonical_url_ignores_scheme_www_query_and_trailing_slash():
    assert canonical_url("http://www.Example.com/a/b/?x=1") == canonical_url("https://example.com/a/b") == "example.com/a/b"
    assert canonical_url("https://example.com/") is None


def test_apply_saves_decisions_and_is_idempotent(tmp_path):
    claims = [
        rating("RPHA 11", "sharp", "https://sharp/rpha-11/"),
        rating("RPHA 12", "sharp", "https://sharp/rpha-12/"),
        certification("RX-7X FIM Racing #1", "fim", FIM_PAGE_01),
        certification("RX-7X FIM Racing#2", "fim", FIM_PAGE_02),
    ]
    reviews, _ = review(claims, tmp_path)
    overrides_directory = tmp_path / "overrides"
    assert apply_decisions(overrides_directory, reviews) == 2

    distinct = json.loads((overrides_directory / "distinct_models.json").read_text(encoding="utf-8"))
    aliases = json.loads((overrides_directory / "model_aliases.json").read_text(encoding="utf-8"))
    assert distinct[0]["models"] == ["RPHA 11", "RPHA 12"] and distinct[0]["auto"] is True
    assert aliases[0]["brand"] == "ARAI" and len(aliases[0]["aliases"]) == 1

    reloaded = NameOverrides.load(overrides_directory)
    assert reloaded.are_known_distinct("HJC", "RPHA 11", "RPHA 12")
    assert reloaded.model_key("ARAI", "RX-7X FIM Racing #1") == reloaded.model_key("ARAI", "RX-7X FIM Racing#2")
    assert apply_decisions(overrides_directory, reviews) == 0


def test_alias_chain_joins_into_one_entry(tmp_path):
    claims = [
        certification("RX-7X FIM Racing #1", "fim", FIM_PAGE_01),
        certification("RX-7X FIM Racing#2", "fim", FIM_PAGE_02),
        certification("RX-7X FIM Racing #3", "fim", "https://www.frhp.org/p/public/page_03"),
    ]
    reviews, _ = review(claims, tmp_path)
    assert len(reviews) == 3
    apply_decisions(tmp_path / "overrides", [review for review in reviews if review.verdict == Verdict.SAFE_MERGE])
    aliases = json.loads((tmp_path / "overrides" / "model_aliases.json").read_text(encoding="utf-8"))
    assert len(aliases) == 1 and len(aliases[0]["aliases"]) == 2


def test_name_that_only_lacks_the_fim_label_is_compared_and_merged(tmp_path):
    claims = [
        certification("RX-7X", "fim", FIM_PAGE_01),
        certification("RX-7X FIM Racing #1", "fim", FIM_PAGE_02, "fim_frhphe_02_circuit"),
    ]
    [result], _ = review(claims, tmp_path)
    assert result.verdict == Verdict.SAFE_MERGE


def test_build_with_apply_merges_helmets_and_hides_decided_pairs(project_paths):
    write_claims(
        claims_path(project_paths, "test"),
        [
            rating("RPHA 11", "sharp", "https://sharp/rpha-11/"),
            rating("RPHA 12", "sharp", "https://sharp/rpha-12/"),
            certification("RX-7X FIM Racing #1", "fim", FIM_PAGE_01),
            certification("RX-7X FIM Racing#2", "fim", FIM_PAGE_02),
        ],
    )
    preview = build(project_paths, date(2026, 11, 1))
    assert preview.helmet_count == 4 and not preview.decisions_applied
    assert preview.auto_distinct == 1 and preview.auto_merged == 1 and preview.needs_human == []
    assert not (project_paths.overrides / "distinct_models.json").exists()

    applied = build(project_paths, date(2026, 11, 2), apply_review=True)
    assert applied.helmet_count == 3
    assert applied.auto_distinct == 1 and applied.auto_merged == 1 and applied.needs_human == []
    assert (project_paths.overrides / "distinct_models.json").exists()

    again = build(project_paths, date(2026, 11, 3), apply_review=True)
    assert again.helmet_count == 3 and again.auto_decisions == []
