import re
from dataclasses import dataclass


@dataclass(frozen=True)
class AttributeMatch:
    value: str
    matched_text: str


def _compile(table: dict[str, tuple[str, ...]]) -> list[tuple[str, re.Pattern]]:
    return [(value, re.compile(pattern, re.IGNORECASE)) for value, patterns in table.items() for pattern in patterns]


_HELMET_TYPE_PATTERNS = _compile({
    "modular": (r"\bsystem\b", r"\bmodular\b", r"\bflip[\s-]?(?:up|front)\b", r"\bmodulable\b"),
    "off-road": (r"\boff[\s-]?road\b", r"\bmoto[\s-]?cross\b", r"\bcross\b", r"\bmx\b", r"\benduro\b"),
    "adventure": (r"\badventure\b", r"\bdual[\s-]?sport\b"),
    "open-face": (r"\bopen[\s-]?face\b", r"\bjet\b", r"\b3/4\b", r"\bhalf\b"),
    "full-face": (r"\bfull[\s-]?face\b", r"\bint[eé]gral\b"),
})

_FEATURE_PATTERNS = _compile({
    "mips": (r"\bMIPS\b",),
    "pinlock_ready": (r"\bpinlock\b",),
    "eqrs": (r"\bE\.?Q\.?R\.?S\b", r"\bemergency\s+(?:quick\s+)?release\b"),
})

_SHELL_MATERIAL_PATTERNS = _compile({
    "carbon": (r"\bcarbon\b",),
    "fibreglass": (r"\bfib(?:re|er)[\s-]?glass\b", r"\bglass[\s-]?fib(?:re|er)\b"),
    "composite": (r"\bcomposite\b", r"\bmulti[\s-]?fib(?:re|er)\b", r"\bfib(?:re|er)[\s-]?(?:mix|blend|composite)\b"),
    "aramid": (r"\baramid\b", r"\bkevlar\b"),
    "polycarbonate": (r"\bpoly[\s-]?carbonate\b",),
    "thermoplastic": (r"\bthermo[\s-]?plastic\b", r"\bABS\b", r"\binjection[\s-]?moulded\b"),
})

_RETENTION_PATTERNS = _compile({
    "double-d": (r"\bdouble[\s-]?d\b", r"\bd[\s-]?rings?\b"),
    "micrometric": (r"\bmicro[\s-]?(?:metric|lock|ratchet)\b", r"\bratchet\b"),
    "other": (r"\bquick[\s-]?release\b", r"\bmagnetic\b", r"\bfidlock\b"),
})

_WEIGHT_IN_GRAMS = re.compile(r"(?<![\d.,])(\d[.,]\d{3}|\d{3,4})\s*(?:g|gr|grams?)\b", re.IGNORECASE)
_WEIGHT_IN_KILOGRAMS = re.compile(r"(?<![\d.])(\d(?:[.,]\d{1,3})?)\s*kg\b", re.IGNORECASE)
MIN_PLAUSIBLE_HELMET_GRAMS = 500
MAX_PLAUSIBLE_HELMET_GRAMS = 2500
GRAMS_PER_KILOGRAM = 1000


def _first(patterns: list[tuple[str, re.Pattern]], text: str) -> AttributeMatch | None:
    for value, pattern in patterns:
        match = pattern.search(text)
        if match:
            return AttributeMatch(value, match.group(0))
    return None


def _all(patterns: list[tuple[str, re.Pattern]], text: str) -> list[AttributeMatch]:
    found: dict[str, AttributeMatch] = {}
    for value, pattern in patterns:
        if value not in found and (match := pattern.search(text)):
            found[value] = AttributeMatch(value, match.group(0))
    return list(found.values())


def helmet_type(text: str) -> AttributeMatch | None:
    return _first(_HELMET_TYPE_PATTERNS, text)


def features(text: str) -> list[AttributeMatch]:
    return _all(_FEATURE_PATTERNS, text)


def shell_materials(text: str) -> list[AttributeMatch]:
    return _all(_SHELL_MATERIAL_PATTERNS, text)


def retention(text: str) -> AttributeMatch | None:
    return _first(_RETENTION_PATTERNS, text)


def unambiguous_retention(text: str) -> AttributeMatch | None:
    return _first([(value, pattern) for value, pattern in _RETENTION_PATTERNS if value != "other"], text)


def weight_grams(text: str) -> AttributeMatch | None:
    for match in _WEIGHT_IN_GRAMS.finditer(text):
        grams = int(re.sub(r"[.,]", "", match.group(1)))
        if MIN_PLAUSIBLE_HELMET_GRAMS <= grams <= MAX_PLAUSIBLE_HELMET_GRAMS:
            return AttributeMatch(str(grams), match.group(0))
    for match in _WEIGHT_IN_KILOGRAMS.finditer(text):
        grams = round(float(match.group(1).replace(",", ".")) * GRAMS_PER_KILOGRAM)
        if MIN_PLAUSIBLE_HELMET_GRAMS <= grams <= MAX_PLAUSIBLE_HELMET_GRAMS:
            return AttributeMatch(str(grams), match.group(0))
    return None
