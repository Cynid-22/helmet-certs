import pytest

from helmet_scraper.certifications import find_certifications


def ids(text: str) -> set[str]:
    return {match.certification_id for match in find_certifications(text)}


@pytest.mark.parametrize(
    "text",
    ["ECE 22.06", "ECE 22-06", "ECE R22.06", "ECE R22/06", "ECE2206", "UN ECE R 22.06", "R22-06"],
)
def test_ece_22_06_spellings(text):
    assert ids(text) == {"ece_22_06"}


def test_ece_requires_prefix_to_avoid_matching_bare_numbers():
    assert ids("Size 22.06 cm") == set()
    assert ids("S-GT_22-06") == set()


def test_ece_without_version_is_not_guessed():
    assert ids("Pro Star ECE") == set()


def test_multiple_standards_in_one_text():
    assert ids("Certified DOT FMVSS 218 and ECE 22.05, Snell M2020D") == {
        "dot",
        "ece_22_05",
        "snell_m2020d",
    }


def test_snell_variant_unstated_is_kept_separate():
    assert ids("Snell M2020") == {"snell_m2020"}
    assert ids("Snell M2020R") == {"snell_m2020r"}


def test_fim_racing_standards():
    assert ids("FRHPhe-01") == {"fim_frhphe_01"}
    assert ids("FRHPhe 02") == {"fim_frhphe_02"}


def test_matched_text_is_returned_for_evidence():
    [match] = find_certifications("This helmet meets ECE R22-06 standards")
    assert match.matched_text == "ECE R22-06"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("符合GB811-2022标准", "gb_811"),
        ("Đạt chuẩn QCVN 2:2008/BKHCN", "qcvn_2_2008"),
        ("มอก.369-2557", "tis_369"),
        ("SNI 1811:2007", "sni_1811"),
        ("ISI marked helmet", "is_4151"),
        ("SANS 1397 approved", "sans_1397"),
        ("头盔DOT认证", "dot"),
    ],
)
def test_asian_and_african_standards_next_to_non_latin_text(text, expected):
    assert expected in ids(text)


@pytest.mark.parametrize("text", ["Model ISIS 22", "DOTA edition", "CCCP graphic"])
def test_standard_names_inside_longer_words_do_not_match(text):
    assert ids(text) == set()


@pytest.mark.parametrize("text", ["Sản xuất năm 2020", "ra mắt năm 2025"])
def test_vietnamese_years_are_not_snell(text):
    assert ids(text) == set()


def test_bare_qcvn_is_kept_only_when_no_version_is_stated():
    assert ids("Đạt chuẩn QCVN") == {"qcvn_2"}
    assert ids("Đạt chuẩn QCVN 2:2021/BKHCN, tem QCVN") == {"qcvn_2_2021"}


def test_bare_thai_standard_mark_is_kept_only_without_a_number():
    assert ids("ได้รับ มอก.") == {"tis_mark"}
    assert ids("มอก.369/2557 และ มอก.") == {"tis_369"}


def test_vietnam_cr_mark_is_kept_only_when_no_qcvn_is_stated():
    assert ids("• Tem CR - Chứng nhận hợp chuẩn, hợp quy") == {"vn_cr_mark"}
    assert ids("Tem CR, đạt chuẩn QCVN 2:2021/BKHCN") == {"qcvn_2_2021"}
    assert ids("CR7 edition") == set()
