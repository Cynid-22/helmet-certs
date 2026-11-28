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


@pytest.mark.parametrize(
    ("text", "grams"),
    [
        ("น้ำหนัก : 1,600 กรัม ± 50", "1600"), ("重量： 1250 ± 50 g", "1250"), ("Peso: 1.400 gramos", "1400"), ("1350克", "1350"),
        ("WEIGHT 1700 (±50 g)", "1700"), ("1533g +/- 50g (Size M)", "1533"),
    ],
)
def test_weight_units_in_other_languages(text, grams):
    assert attributes.weight_grams(text).value == grams


@pytest.mark.parametrize(
    ("text", "material"),
    [
        ("calotta in fibra di carbonio", "carbon"),
        ("Carcasa de fibra de vidrio", "fibreglass"),
        ("Coque résine thermoplastique", "thermoplastic"),
        ("Policarbonato Lexan", "polycarbonate"),
        ("Vỏ mũ làm từ sợi thủy tinh", "fibreglass"),
    ],
)
def test_shell_materials_in_other_languages(text, material):
    assert material in {match.value for match in attributes.shell_materials(text)}


@pytest.mark.parametrize(
    ("text", "retention"),
    [("Cierre doble D", "double-d"), ("chiusura doppia D", "double-d"), ("Boucle micrométrique", "micrometric")],
)
def test_retention_in_other_languages(text, retention):
    assert attributes.retention(text).value == retention


def test_weight_in_pounds_is_converted():
    assert attributes.weight_grams("Weight: 3.64 lbs").value == "1651"
    assert attributes.weight_grams("Load capacity 25 lbs") is None


def test_an_intercom_system_is_not_a_modular_helmet():
    assert attributes.helmet_type("Full-face Helmet with Integrated Communication System").value == "full-face"


def test_an_adventure_helmet_named_mx_is_adventure():
    assert attributes.helmet_type("MX-9 Adventure MIPS").value == "adventure"
