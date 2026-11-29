import re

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


@pytest.mark.parametrize(
    ("text", "helmet_type"),
    [
        ("Casco Integrale CGM 363", "full-face"),
        ("Casco Abierto SH-212", "open-face"),
        ("Mũ bảo hiểm 1/2 không kính", "open-face"),
        ("หมวกกันน็อคเต็มใบ", "full-face"),
        ("Klapphelm C-131", "modular"),
        ("Demi Jet helmet", "open-face"),
        ("全罩安全帽", "full-face"),
        ("Casco modulare apribile", "modular"),
    ],
)
def test_helmet_types_in_other_languages(text, helmet_type):
    assert attributes.helmet_type(text).value == helmet_type


def test_a_magnetic_strap_keeper_is_not_a_magnetic_buckle():
    assert attributes.retention("Exclusive Magnefusion magnetic strap keeper") is None
    assert attributes.retention("magnetic buckle").value == "other"


def test_a_bare_cns_mark_on_a_taiwanese_page_is_cns_2396():
    from helmet_scraper.certifications import find_certifications

    assert [match.certification_id for match in find_certifications("認證：國家CNS安全認證")] == ["cns_2396"]
    assert find_certifications("CNS 1234 fabric") == []


def test_a_visor_named_cns_is_not_a_certification():
    from helmet_scraper.certifications import find_certifications

    assert find_certifications("GT-Air 3 Visors CNS-1C Clear") == []


@pytest.mark.parametrize(
    ("text", "materials"),
    [
        ("Neu entwickelte Fiberglas-Helmschale", {"fibreglass"}),
        ("Shell type: Lexan", {"polycarbonate"}),
        ("Thermoplastische-Helmschale", {"thermoplastic"}),
        ("Acrylonitrile Butadiene Styrene (ABS.)", {"thermoplastic"}),
    ],
)
def test_shell_materials_in_other_wordings(text, materials):
    assert {match.value for match in attributes.shell_materials(text)} == materials


@pytest.mark.parametrize(
    ("text", "retention"),
    [("Verschluss: Micro-Ratschenverschluss", "micrometric"), ("แบบ DD Ring แน่นหนา", "double-d"),
     ("Retención doble anilla", "double-d"), ("Retención de cierre rápido", "other")],
)
def test_retention_in_other_wordings(text, retention):
    assert attributes.retention(text).value == retention


def test_a_half_helmet_weight_is_plausible():
    assert attributes.weight_grams("重量：380±50克").value == "380"
    assert attributes.weight_grams("Weight 1250 grms").value == "1250"


@pytest.mark.parametrize(
    ("text", "found"),
    [("規格 スネル・JIS", ["jis_t_8133"]), ("規格 JIS", ["jis_t_8133"]), ("JIS規格適合", ["jis_t_8133"]),
     ("JIS T 8147 visor", []), ("JISCO steel", [])],
)
def test_a_bare_jis_mark_on_a_japanese_page(text, found):
    from helmet_scraper.certifications import find_certifications

    assert [match.certification_id for match in find_certifications(text)] == found


def test_a_japanese_d_ring_is_double_d():
    assert attributes.retention("あご紐 Dリング式").value == "double-d"


def test_the_japanese_psc_sg_mark_is_a_certification():
    from helmet_scraper.certifications import find_certifications

    assert [match.certification_id for match in find_certifications("規格 SG規格適合")] == ["jp_psc_sg"]


@pytest.mark.parametrize(
    ("text", "materials"),
    [("帽体 グラスファイバー", {"fibreglass"}), ("帽體 PC材質", {"polycarbonate"})],
)
def test_shell_materials_in_japanese_and_chinese(text, materials):
    assert {match.value for match in attributes.shell_materials(text)} == materials


def test_a_micromatic_buckle_is_micrometric():
    assert attributes.retention("Micromatic chin strap").value == "micrometric"


@pytest.mark.parametrize("text", ["Microlock2 retention", "Micro-Verschluss"])
def test_branded_micro_buckles_are_micrometric(text):
    assert attributes.retention(text).value == "micrometric"


def test_german_composite_wording():
    assert {match.value for match in attributes.shell_materials("Schale aus Verbundwerkstoff")} == {"composite"}


@pytest.mark.parametrize(
    ("text", "retention"),
    [("Fecho com engate Duplo D", "double-d"), ("Double ring closure strap", "double-d"),
     ("Fitted with a DD chinstrap", "double-d"), ("金屬排齒扣具", "micrometric")],
)
def test_more_retention_wordings(text, retention):
    assert attributes.retention(text).value == retention


@pytest.mark.parametrize(
    ("text", "helmet_type"),
    [("Capacete fechado", "full-face"), ("オープンフェイスにもフィードバック", "open-face")],
)
def test_more_helmet_type_wordings(text, helmet_type):
    assert attributes.helmet_type(text).value == helmet_type


@pytest.mark.parametrize(
    ("text", "materials"),
    [("Advanced ThermoPoly Shell", {"thermoplastic"}), ("Advance Thermo Polymer Shell", {"thermoplastic"}), ("combinación de materiales termoplásticos", {"thermoplastic"})],
)
def test_more_shell_wordings(text, materials):
    assert {match.value for match in attributes.shell_materials(text)} == materials


@pytest.mark.parametrize(
    ("text", "grams"),
    [("Gewicht: 1600 Gramm (+/- 50 g)", "1600"), ("Weighs 1600±50 gms", "1600"),
     ("Gewicht / Weight: ca.1.350 g (+/- 50 g)", "1350"), ("重量：XLサイズ 約1745ｇ（±100ｇ）", "1745")],
)
def test_weight_wordings_from_parser_notes(text, grams):
    assert attributes.weight_grams(text).value == grams


@pytest.mark.parametrize(
    ("text", "retention"),
    [("Verschluss: Doppel-D", "double-d"), ("Fechamento: Duplo-D", "double-d"), ("マイクロラチェットバックル", "micrometric")],
)
def test_retention_wordings_from_parser_notes(text, retention):
    assert attributes.retention(text).value == retention


@pytest.mark.parametrize(
    ("text", "helmet_type"),
    [("Cascos Integrales Casco Eurus 4 Duo", "full-face"), ("nel mondo dei caschi modulari", "modular"),
     ("Casque ouvert de trial, pour adulte", "open-face"), ("our brand-new 395 dirt bike helmet", "off-road"),
     ("Dual-purpose model", "adventure")],
)
def test_helmet_type_wordings_from_parser_notes(text, helmet_type):
    assert attributes.helmet_type(text).value == helmet_type


@pytest.mark.parametrize(
    ("text", "materials"),
    [("帽體材質：抗衝擊性ABS。", {"thermoplastic"}), ("カーボン＆コンポジットファイバー", {"carbon", "composite"}),
     ("ABSとポリカーボネートの複合素材", {"thermoplastic", "polycarbonate"}), ("high impact absorption", set()), ("crucial for the abs\norption of energy", set()),
     ("TRICOMPOSITE (Carbon, fiberglass, aramidic)", {"carbon", "fibreglass", "aramid"})],
)
def test_shell_wordings_next_to_cjk_text(text, materials):
    assert {match.value for match in attributes.shell_materials(text)} == materials


def test_keyword_windows_include_the_words_just_before_the_keyword():
    keyword = re.compile("shell", re.IGNORECASE)
    assert attributes.keyword_windows("an injection-molded thermoplastic shell", keyword)[0].startswith("an injection-molded thermoplastic")
    assert "carbon" not in attributes.keyword_windows("Colour: carbon. Shell: ABS", keyword)[0]


@pytest.mark.parametrize(
    ("prose", "field", "value"),
    [
        ("high resistance Fiberglass outer shell", "shell_material", "fibreglass"),
        ("Casco injetado em ABS natural", "shell_material", "thermoplastic"),
        ("Chất liệu vỏ: Carbon", "shell_material", "carbon"),
        ("Made of Durable ABS (Acrylonitrile Butadiene Styrene) Material", "shell_material", "thermoplastic"),
        ("Featuring HJC's lightweight APC (Advanced Polycarbonate Compound) shell", "shell_material", "polycarbonate"),
        ("dilengkapi dengan Quick Release Buckle", "retention", "other"),
        ("Padded quick-release strap system.", "retention", "other"),
    ],
)
def test_research_scan_reads_parser_note_wordings(prose, field, value):
    from helmet_scraper.claims import ClaimField
    from helmet_scraper.sources.research import scanned_values

    assert value in scanned_values(prose, "").get(ClaimField(field), [])


@pytest.mark.parametrize(
    "prose",
    [
        "Chất liệu: ABS nguyên sinh, xốp EPS mật độ dày Kính: Phủ trắng, từ polycarbonate",
        "Casco: resina termoplástica ABS; Spoiler: policarbonato, para integração",
        "規格 材質：ABS 認證：CNS 尺寸：Free Size 半罩式童帽 鏡片採用高強度PC材質，耐用度",
        "dengan visor smoke berbahan polycarbonate dengan antiscratch",
    ],
)
def test_a_visor_or_spoiler_material_is_not_the_shell(prose):
    from helmet_scraper.claims import ClaimField
    from helmet_scraper.sources.research import scanned_values

    assert "polycarbonate" not in scanned_values(prose, "").get(ClaimField.SHELL_MATERIAL, [])


def test_a_shell_named_right_after_a_visor_is_still_read():
    from helmet_scraper.claims import ClaimField
    from helmet_scraper.sources.research import scanned_values

    prose = "Système de double écran fumé intégré Coque résine thermoplastique Écran cranté anti-rayure"
    assert scanned_values(prose, "")[ClaimField.SHELL_MATERIAL] == ["thermoplastic"]
