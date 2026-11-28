import pytest

from helmet_scraper import attributes
from helmet_scraper.names import NameOverrides, brand_base_key


@pytest.mark.parametrize(
    ("text", "grams"),
    [("1.7kg", "1700"), ("weighs 1,450 g", "1450"), ("1450g", "1450"), ("1.450 g", "1450"), ("RF-1500 helmet", None)],
)
def test_weight_parsing(text, grams):
    match = attributes.weight_grams(text)
    assert (match.value if match else None) == grams


def test_implausible_weights_are_ignored():
    assert attributes.weight_grams("Box of 100 g stickers") is None


@pytest.mark.parametrize(
    ("text", "helmet_type"),
    [
        ("System (Modular/Flip-up)", "modular"),
        ("Full face", "full-face"),
        ("Intégral", "full-face"),
        ("Modulable", "modular"),
        ("Cross", "off-road"),
        ("Open Face", "open-face"),
        ("Jet", "open-face"),
    ],
)
def test_helmet_type_vocabulary(text, helmet_type):
    assert attributes.helmet_type(text).value == helmet_type


def test_quick_release_visor_is_not_mistaken_for_retention():
    assert attributes.unambiguous_retention("Quick release visor mechanism") is None
    assert attributes.unambiguous_retention("Micro Ratchet System").value == "micrometric"


def test_brand_company_suffixes_are_ignored():
    assert brand_base_key("Arai Helmet, Ltd.") == brand_base_key("ARAI") == "ARAI"
    assert brand_base_key("6D HELMETS") == "6D"


def test_brand_display_uses_alias_after_suffix_removal(tmp_path):
    (tmp_path / "brand_aliases.json").write_text('{"Arai": []}')
    overrides = NameOverrides.load(tmp_path)
    assert overrides.brand_display("Arai Helmet, Ltd.") == "Arai"
