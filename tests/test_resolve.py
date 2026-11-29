import json

from helmet_scraper.claims import ClaimField
from helmet_scraper.names import NameOverrides, name_key
from helmet_scraper.resolve import resolve_helmets, suggest_merges

from conftest import make_claim


def overrides_with(tmp_path, brand_aliases=None, model_aliases=None, distinct_models=None) -> NameOverrides:
    (tmp_path / "brand_aliases.json").write_text(json.dumps(brand_aliases or {}))
    (tmp_path / "model_aliases.json").write_text(json.dumps(model_aliases or []))
    (tmp_path / "distinct_models.json").write_text(json.dumps(distinct_models or []))
    return NameOverrides.load(tmp_path)


def test_name_key_ignores_case_and_punctuation():
    assert name_key("RX-7V Evo") == name_key("rx 7v EVO") == "RX7VEVO"


def test_name_key_reads_roman_numeral_words_as_digits():
    assert name_key("IS Max II") == name_key("IS MAX 2")
    assert name_key("X Spirit lll") == name_key("X-Spirit III") == name_key("X Spirit 3")
    assert name_key("J-Force IV") == "JFORCE4"
    assert name_key("Profile V") == "PROFILEV"
    assert name_key("Viii") == "VIII"


def test_brand_aliases_merge_spellings_from_different_sources(tmp_path):
    overrides = overrides_with(tmp_path, {"Scorpion": ["SCORPION EXO"]})
    claims = [
        make_claim(source_id="fim", brand="SCORPION EXO", model="EXO-R1", value="fim_frhphe_01"),
        make_claim(source_id="maker", brand="Scorpion", model="EXO R1", value="dot"),
    ]
    [helmet] = resolve_helmets(claims, overrides)
    assert helmet.brand == "Scorpion"
    assert [certification.id for certification in helmet.certifications] == ["dot", "fim_frhphe_01"]


def test_model_aliases_merge_renamed_models(tmp_path):
    overrides = overrides_with(
        tmp_path, model_aliases=[{"brand": "ACME", "model": "Racer One", "aliases": ["Racer 1"]}]
    )
    claims = [make_claim(model="Racer One"), make_claim(model="Racer 1", value="dot")]
    assert len(resolve_helmets(claims, overrides)) == 1


def test_list_only_row_shows_the_alias_main_name(tmp_path):
    overrides = overrides_with(
        tmp_path,
        model_aliases=[{"brand": "ACME", "model": "Racer GP", "aliases": ["Racer GP (Version ECE 22-05)", "Racer GP ECE 22-06"]}],
    )
    claims = [
        make_claim(source_id="fim", model="Racer GP (Version ECE 22-05)", value="fim_frhphe_01"),
        make_claim(source_id="fim", model="Racer GP ECE 22-06", value="fim_frhphe_01", snippet="b"),
    ]
    [helmet] = resolve_helmets(claims, overrides)
    assert helmet.model == "Racer GP"


def test_maker_name_wins_over_the_alias_main_name(tmp_path):
    overrides = overrides_with(
        tmp_path, model_aliases=[{"brand": "ACME", "model": "Racer Air", "aliases": ["Racer Warp"]}]
    )
    claims = [make_claim(source_id="maker-acme-us", region="US", model="Racer Warp", value="dot")]
    [helmet] = resolve_helmets(claims, overrides)
    assert helmet.model == "Racer Warp"


def test_alias_main_name_wins_when_a_source_uses_it(tmp_path):
    overrides = overrides_with(
        tmp_path, model_aliases=[{"brand": "ACME", "model": "Oxo", "aliases": ["OXO Dashed Red", "OXO Gang Silver"]}]
    )
    claims = [
        make_claim(source_id="maker-acme-eu", region="EU", model="OXO Dashed Red", value="ece_22_06"),
        make_claim(source_id="maker-acme-eu", region="EU", model="OXO Dashed Red", value="dot", snippet="b"),
        make_claim(source_id="sharp", region="EU", model="Oxo", value="ece_22_05", snippet="c"),
    ]
    [helmet] = resolve_helmets(claims, overrides)
    assert helmet.model == "Oxo"


def test_regions_stay_separate_rows(tmp_path):
    claims = [make_claim(region="US", value="dot"), make_claim(region="EU")]
    helmets = resolve_helmets(claims, overrides_with(tmp_path))
    assert sorted(helmet.id for helmet in helmets) == ["acme-racer-one-eu", "acme-racer-one-us"]


def test_disagreeing_helmet_types_are_flagged_not_guessed(tmp_path):
    claims = [
        make_claim(field=ClaimField.HELMET_TYPE, value="racing", snippet="a"),
        make_claim(field=ClaimField.HELMET_TYPE, value="off-road", snippet="b"),
    ]
    [helmet] = resolve_helmets(claims, overrides_with(tmp_path))
    assert helmet.helmet_type is None
    assert helmet.conflicts[0].values == ["off-road", "racing"]


def test_off_road_refines_full_face_without_conflict(tmp_path):
    claims = [
        make_claim(field=ClaimField.HELMET_TYPE, value="full-face", snippet="a"),
        make_claim(field=ClaimField.HELMET_TYPE, value="off-road", snippet="b"),
    ]
    [helmet] = resolve_helmets(claims, overrides_with(tmp_path))
    assert helmet.helmet_type.value == "off-road"
    assert helmet.conflicts == []


def test_a_makers_own_pages_outvote_one_miscategorised_page(tmp_path):
    def type_claim(value, page, source_id="maker-acme-us"):
        return make_claim(field=ClaimField.HELMET_TYPE, value=value, source_id=source_id,
                          source_url=f"https://acme.example/{page}", snippet=value)

    mostly_full_face = [type_claim("full-face", "plain"), type_claim("full-face", "charge"), type_claim("off-road", "drax")]
    [helmet] = resolve_helmets(mostly_full_face, overrides_with(tmp_path))
    assert helmet.helmet_type.value == "full-face"
    rating_body_says_full_face = [type_claim("full-face", "sharp", source_id="sharp"), type_claim("off-road", "mx")]
    [helmet] = resolve_helmets(rating_body_says_full_face, overrides_with(tmp_path))
    assert helmet.helmet_type.value == "off-road"


def test_modular_refines_full_face_without_conflict(tmp_path):
    claims = [
        make_claim(field=ClaimField.HELMET_TYPE, value="full-face", snippet="a"),
        make_claim(field=ClaimField.HELMET_TYPE, value="modular", snippet="b"),
    ]
    [helmet] = resolve_helmets(claims, overrides_with(tmp_path))
    assert helmet.helmet_type.value == "modular"
    assert helmet.conflicts == []


def test_modular_and_open_face_still_conflict(tmp_path):
    claims = [
        make_claim(field=ClaimField.HELMET_TYPE, value="open-face", snippet="a"),
        make_claim(field=ClaimField.HELMET_TYPE, value="modular", snippet="b"),
    ]
    [helmet] = resolve_helmets(claims, overrides_with(tmp_path))
    assert helmet.helmet_type is None and helmet.conflicts


def test_ratings_and_specs_are_grouped_with_evidence(tmp_path):
    claims = [
        make_claim(field=ClaimField.RATING, value="sharp:4", snippet="received a 4 Star"),
        make_claim(field=ClaimField.RATING, value="certimoov:3.5", snippet="3.5"),
        make_claim(field=ClaimField.WEIGHT_GRAMS, value="1450", snippet="1.45kg"),
        make_claim(field=ClaimField.WEIGHT_GRAMS, value="1500", snippet="1500 g", source_id="maker"),
        make_claim(field=ClaimField.FEATURE, value="mips", snippet="MIPS"),
    ]
    [helmet] = resolve_helmets(claims, overrides_with(tmp_path))
    assert [(rating.id, rating.score) for rating in helmet.ratings] == [("certimoov", "3.5"), ("sharp", "4")]
    assert [weight.value for weight in helmet.specs.weight_grams] == ["1450", "1500"]
    assert [feature.value for feature in helmet.features] == ["mips"]
    assert helmet.conflicts == []


def test_two_scores_from_same_rating_are_a_conflict(tmp_path):
    claims = [
        make_claim(field=ClaimField.RATING, value="sharp:3", snippet="a"),
        make_claim(field=ClaimField.RATING, value="sharp:4", snippet="b"),
    ]
    [helmet] = resolve_helmets(claims, overrides_with(tmp_path))
    assert helmet.conflicts[0].field == "rating:sharp"


def test_duplicate_evidence_is_collapsed(tmp_path):
    claims = [make_claim(), make_claim()]
    [helmet] = resolve_helmets(claims, overrides_with(tmp_path))
    assert len(helmet.certifications[0].evidence) == 1


def test_similar_models_are_suggested_for_review(tmp_path):
    claims = [make_claim(model="Racer One Carbon"), make_claim(model="Racer One Carbon FIM")]
    overrides = overrides_with(tmp_path)
    [suggestion] = suggest_merges(resolve_helmets(claims, overrides), overrides)
    assert set(suggestion.models) == {"Racer One Carbon", "Racer One Carbon FIM"}


def test_pairs_reviewed_as_distinct_are_not_suggested_again(tmp_path):
    claims = [make_claim(model="RX-7V Racing"), make_claim(model="RX-7X Racing")]
    overrides = overrides_with(
        tmp_path, distinct_models=[{"brand": "ACME", "models": ["RX-7V Racing", "RX-7X Racing"]}]
    )
    assert suggest_merges(resolve_helmets(claims, overrides), overrides) == []
