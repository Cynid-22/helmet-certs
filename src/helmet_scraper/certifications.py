import re
from dataclasses import dataclass, field
from enum import StrEnum


class CertificationKind(StrEnum):
    REGULATORY = "regulatory"
    VOLUNTARY = "voluntary"
    INDEPENDENT_RATING = "independent-rating"
    RACING = "racing"


@dataclass(frozen=True)
class Certification:
    id: str
    name: str
    kind: CertificationKind
    region: str
    patterns: tuple[str, ...] = field(default=())
    dropped_when_found: tuple[str, ...] = field(default=())


@dataclass(frozen=True)
class CertificationMatch:
    certification_id: str
    matched_text: str


_SEP = r"[\s./_-]*"
_ECE_PREFIX = rf"\b(?:(?:UN{_SEP})?ECE{_SEP}(?:(?:REG(?:ULATION)?|R){_SEP})?|R{_SEP})"

CERTIFICATIONS: tuple[Certification, ...] = (
    Certification("dot", "DOT (FMVSS 218)", CertificationKind.REGULATORY, "USA",
                  (r"\bDOT\b", rf"\bFMVSS{_SEP}(?:No\.?{_SEP})?218\b")),
    Certification("ece_22_05", "ECE 22.05", CertificationKind.REGULATORY, "Europe and others",
                  (rf"{_ECE_PREFIX}22{_SEP}05\b",)),
    Certification("ece_22_06", "ECE 22.06", CertificationKind.REGULATORY, "Europe and others",
                  (rf"{_ECE_PREFIX}22{_SEP}06\b",)),
    Certification("jis_t_8133", "JIS T 8133", CertificationKind.REGULATORY, "Japan",
                  (rf"\bJIS{_SEP}T{_SEP}8133\b", r"(?<![A-Za-z])JIS(?=\s*(?:規格|マーク|・|、|$))|規格\s*(?:スネル・)?JIS(?![A-Za-z0-9])")),
    Certification("jp_psc_sg", "PSC / SG (Japan)", CertificationKind.REGULATORY, "Japan",
                  (r"SG規格|SGマーク|PSC・SG|SG・PSC|PSCマーク",)),
    Certification("as_nzs_1698", "AS/NZS 1698", CertificationKind.REGULATORY, "Australia / New Zealand",
                  (rf"\bAS{_SEP}/?{_SEP}NZS{_SEP}1698\b",)),
    Certification("is_4151", "IS 4151 (BIS)", CertificationKind.REGULATORY, "India",
                  (rf"\bIS{_SEP}:?{_SEP}4151\b", r"\bISI\b")),
    Certification("gb_811", "GB 811", CertificationKind.REGULATORY, "China",
                  (rf"\bGB{_SEP}811\b",)),
    Certification("ccc", "CCC mark", CertificationKind.REGULATORY, "China",
                  (r"\bCCC\b", r"3C\s*认证")),
    Certification("nbr_7471", "NBR 7471 (INMETRO)", CertificationKind.REGULATORY, "Brazil",
                  (rf"\bNBR{_SEP}7471\b",)),
    Certification("sans_20022", "SANS 20022 / SABS VC 8028", CertificationKind.REGULATORY, "South Africa",
                  (rf"\bSANS{_SEP}20022\b", rf"\bVC{_SEP}8028\b")),
    Certification("sans_1397", "SANS 1397", CertificationKind.REGULATORY, "South Africa",
                  (rf"\bSANS{_SEP}1397\b",)),
    Certification("cns_2396", "CNS 2396", CertificationKind.REGULATORY, "Taiwan",
                  (rf"\bCNS{_SEP}2396\b", r"(?<![A-Za-z])CNS(?![-A-Za-z0-9]|\s*\d)")),
    Certification("ks_g_7001", "KS G 7001", CertificationKind.REGULATORY, "South Korea",
                  (rf"\bKS{_SEP}G{_SEP}7001\b",)),
    Certification("ms_1", "MS 1", CertificationKind.REGULATORY, "Malaysia",
                  (r"\bMS\s*1\s*:\s*\d{4}\b",)),
    Certification("ss_9", "SS 9", CertificationKind.REGULATORY, "Singapore",
                  (r"\bSS\s*9\s*:\s*\d{4}\b",)),
    Certification("tis_369", "TIS 369-2557", CertificationKind.REGULATORY, "Thailand",
                  (rf"\bTIS{_SEP}369\b", r"มอก\.?\s*369")),
    Certification("tis_mark", "TIS mark (standard number unstated)", CertificationKind.REGULATORY, "Thailand",
                  (r"มอก\.(?!\s*369)",), dropped_when_found=("tis_369",)),
    Certification("sni_1811", "SNI 1811", CertificationKind.REGULATORY, "Indonesia",
                  (rf"\bSNI{_SEP}1811\b", r"\bSNI\b")),
    Certification("qcvn_2_2021", "QCVN 2:2021/BKHCN", CertificationKind.REGULATORY, "Vietnam",
                  (r"\bQCVN\s*2\s*:\s*2021\b",)),
    Certification("qcvn_2_2008", "QCVN 2:2008/BKHCN", CertificationKind.REGULATORY, "Vietnam",
                  (r"\bQCVN\s*2\s*:\s*2008\b",)),
    Certification("qcvn_2", "QCVN 2 (version unstated)", CertificationKind.REGULATORY, "Vietnam",
                  (r"\bQCVN\b(?!\s*0?2\s*:\s*20(?:08|21)\b)",), dropped_when_found=("qcvn_2_2008", "qcvn_2_2021")),
    Certification("vn_cr_mark", "Vietnam CR conformity mark (regulation unstated)", CertificationKind.REGULATORY, "Vietnam",
                  (r"\b(?:tem|dấu|nhãn)\s+CR\b",), dropped_when_found=("qcvn_2_2008", "qcvn_2_2021", "qcvn_2")),
    Certification("bs_6658", "BS 6658", CertificationKind.REGULATORY, "UK",
                  (rf"\bBS{_SEP}6658\b",)),
    Certification("snell_m2020", "Snell M2020 (variant unstated)", CertificationKind.VOLUNTARY, "International",
                  (rf"\b(?:Snell{_SEP})?M{_SEP}2020(?!{_SEP}[RD]\b)\b",)),
    Certification("snell_m2020r", "Snell M2020R", CertificationKind.VOLUNTARY, "International",
                  (rf"\b(?:Snell{_SEP})?M{_SEP}2020{_SEP}R\b",)),
    Certification("snell_m2020d", "Snell M2020D", CertificationKind.VOLUNTARY, "International",
                  (rf"\b(?:Snell{_SEP})?M{_SEP}2020{_SEP}D\b",)),
    Certification("snell_m2025", "Snell M2025 (variant unstated)", CertificationKind.VOLUNTARY, "International",
                  (rf"\b(?:Snell{_SEP})?M{_SEP}2025(?!{_SEP}[RD]\b)\b",)),
    Certification("snell_m2025r", "Snell M2025R", CertificationKind.VOLUNTARY, "International",
                  (rf"\b(?:Snell{_SEP})?M{_SEP}2025{_SEP}R\b",)),
    Certification("snell_m2025d", "Snell M2025D", CertificationKind.VOLUNTARY, "International",
                  (rf"\b(?:Snell{_SEP})?M{_SEP}2025{_SEP}D\b",)),
    Certification("snell_cmr_2016", "Snell CMR2016 (youth, restricted visual field)", CertificationKind.VOLUNTARY,
                  "International", (rf"\bCMR{_SEP}2016\b",)),
    Certification("snell_cms_2016", "Snell CMS2016 (youth)", CertificationKind.VOLUNTARY, "International",
                  (rf"\bCMS{_SEP}2016\b",)),
    Certification("acu_gold", "ACU Gold", CertificationKind.VOLUNTARY, "UK",
                  (r"\bACU\s*Gold\b",)),
    Certification("sharp", "SHARP", CertificationKind.INDEPENDENT_RATING, "UK"),
    Certification("crash", "CRASH", CertificationKind.INDEPENDENT_RATING, "Australia / New Zealand"),
    Certification("certimoov", "Certimoov", CertificationKind.INDEPENDENT_RATING, "France"),
    Certification("fim_frhphe_01", "FIM FRHPhe-01", CertificationKind.RACING, "International",
                  (rf"\bFRHPhe{_SEP}01\b",)),
    Certification("fim_frhphe_02", "FIM FRHPhe-02 (discipline unstated)", CertificationKind.RACING,
                  "International", (rf"\bFRHPhe{_SEP}02\b",)),
    Certification("fim_frhphe_02_circuit", "FIM FRHPhe-02 Circuit", CertificationKind.RACING, "International"),
    Certification("fim_frhphe_02_offroad", "FIM FRHPhe-02 Off-Road", CertificationKind.RACING, "International"),
)

CERTIFICATIONS_BY_ID = {certification.id: certification for certification in CERTIFICATIONS}

LATIN_ALPHANUMERIC = r"A-Za-z0-9À-ɏḀ-ỿ"
LATIN_WORD_BOUNDARY = (
    rf"(?:(?<![{LATIN_ALPHANUMERIC}])(?=[{LATIN_ALPHANUMERIC}])|(?<=[{LATIN_ALPHANUMERIC}])(?![{LATIN_ALPHANUMERIC}]))"
)

_COMPILED_PATTERNS = [
    (certification.id, re.compile(pattern.replace(r"\b", LATIN_WORD_BOUNDARY), re.IGNORECASE))
    for certification in CERTIFICATIONS
    for pattern in certification.patterns
]


def find_certifications(text: str) -> list[CertificationMatch]:
    matches: list[CertificationMatch] = []
    seen_ids: set[str] = set()
    for certification_id, pattern in _COMPILED_PATTERNS:
        if certification_id in seen_ids:
            continue
        match = pattern.search(text)
        if match:
            seen_ids.add(certification_id)
            matches.append(CertificationMatch(certification_id, match.group(0).strip()))
    return [
        match
        for match in matches
        if not seen_ids.intersection(CERTIFICATIONS_BY_ID[match.certification_id].dropped_when_found)
    ]
