import re
from dataclasses import dataclass


@dataclass(frozen=True)
class AttributeMatch:
    value: str
    matched_text: str


def _compile(table: dict[str, tuple[str, ...]]) -> list[tuple[str, re.Pattern]]:
    return [(value, re.compile(pattern, re.IGNORECASE)) for value, patterns in table.items() for pattern in patterns]


_HELMET_TYPE_PATTERNS = _compile({
    "modular": (
        r"(?<!communication )(?<!intercom )\bsystem\b", r"\bmodulare?\b", r"\bflip[\s-]?(?:up|front|back)\b", r"\bmodulable\b",
        r"\bapribile\b", r"\babatible\b", r"\bescamote[aá]vel\b", r"\bklapphelm\b", r"\bsystemhelm\b", r"\blật\s+(?:cằm|hàm)\b",
        r"ยกคาง", r"เปิดคาง", r"可掀", r"システム",
    ),
    "adventure": (r"\badventure\b", r"\bdual[\s-]?sport\b"),
    "off-road": (
        r"\boff[\s-]?road\b", r"\bmoto[\s-]?cross\b", r"\bcross\b", r"\bmx\b", r"\benduro\b", r"\bcrosshelm\b", r"\bendurohelm\b",
        r"\bcào\s+cào\b", r"วิบาก", r"越野", r"オフロード",
    ),
    "open-face": (
        r"\bopen[\s-]?face\b", r"\bjet\b", r"\bdemi[\s-]?jet\b", r"\bjethelm\b", r"\b3/4\b", r"\b1/2\b", r"\bhalf\b", r"\babierto\b",
        r"\baberto\b", r"\baperto\b", r"\bnửa\s+đầu\b", r"เปิดหน้า", r"ครึ่งใบ", r"半罩", r"3/4罩", r"開放式|开放式", r"ジェット",
        r"ハーフ", r"オープンフェイス",
    ),
    "full-face": (
        r"\bfull[\s-]?face\b", r"\bint[eé]grale?\b", r"\bintegralhelm\b", r"\bintegraal\b", r"เต็มใบ", r"全罩", r"フルフェイス",
        r"\bcapacete(?:\s+de\s+moto)?\s+fechado\b",
    ),
})

_FEATURE_PATTERNS = _compile({
    "mips": (r"\bMIPS\b",),
    "pinlock_ready": (r"\bpinlock\b",),
    "eqrs": (r"\bE\.?Q\.?R\.?S\b", r"\bemergency\s+(?:quick\s+)?release\b"),
})

_SHELL_MATERIAL_PATTERNS = _compile({
    "carbon": (r"\bcarbon(?:e|o|io)?\b", r"\bkohlefaser\b", r"\bsợi\s+carbon\b", r"碳纤维|碳纖維"),
    "fibreglass": (
        r"\bfib(?:re|er)[\s-]?glass?\b", r"\bglass[\s-]?fib(?:re|er)\b", r"\bfibra\s+de\s+vidrio\b", r"\bfibra\s+di\s+vetro\b",
        r"\bfibre\s+de\s+verre\b", r"\bglasfaser\b", r"\bsợi\s+thủy\s+tinh\b", r"\bfibra\s+de\s+vidro\b", r"玻璃纤维|玻璃纖維|グラスファイバー|ガラス繊維",
    ),
    "composite": (
        r"\bcomposite\b", r"\bmulti[\s-]?fib(?:re|er)\b", r"\bfib(?:re|er)[\s-]?(?:mix|blend|composite)\b",
        r"\bcompuesto\b", r"\bcomposito\b", r"\bcompósito\b", r"\bfaserverbund\b", r"\bmulti[\s-]?ply\s+matrix\b",
        r"\bfib(?:re|er)\s+laminate\b", r"\bHPFC\b", r"\bverbundwerkstoff\w*", r"コンポジット",
    ),
    "aramid": (r"\baramid[ea]?\b", r"\bkevlar\b"),
    "polycarbonate": (r"\bpoly[\s-]?carbonate?\b", r"\bpolicarbonato\b", r"\bpolikarbonat\b", r"\blexan\b", r"PC材質|PC材质"),
    "thermoplastic": (
        r"\bthermo[\s-]?plastic\b", r"\bthermo[\s-]?poly\b", r"\bABS\b", r"\binjection[\s-]?moulded\b", r"\btermopl[aá]stic[oa]s?\b",
        r"\bthermoplastique\b", r"\bthermoplast\b", r"\bthermoplastisch\w*", r"\btecnopolimero\b",
        r"\bacrylonitrile[\s-]+butadiene[\s-]+styrene\b", r"\bKPA\b", r"\bHPTT\b",
    ),
})

_RETENTION_PATTERNS = _compile({
    "double-d": (
        r"\bdouble[\s-]?d\b", r"\bd[\s-]?rings?\b", r"\bdoble\s+d\b", r"\bdoppia\s+d\b", r"\bdoppio\s+anello\b",
        r"\bdd[\s-]?(?:rings?|chin[\s-]?straps?|straps?)\b", r"\bdouble[\s-]ring\b", r"\bduplo\s+d\b", r"\bdoble\s+anilla\b",
        r"雙D|双D|Dリング",
    ),
    "micrometric": (
        r"\bmicro[\s-]?(?:metric|lock\d?|ratchet)\b", r"\bmicro[\s-]?verschluss\b",r"\bratchet\b", r"\bmicrom[ée]tric[oa]?\b", r"\bmicrométrique\b",
        r"\bmikrometer\w*\b", r"\bratschen", r"\bmicromatic\b", r"排齒|排齿",
    ),
    "other": (r"\bquick[\s-]?release\b", r"\bcierre\s+r[aá]pido\b",r"\bmagnetic\b(?!\s+(?:strap\s+)?keeper)", r"\bfidlock\b"),
})

_WEIGHT_IN_GRAMS = re.compile(r"(?<![\d.,])(\d[.,]\d{3}|\d{3,4})\s*(?:\(?\s*(?:±|\+/-|\+-|[+-])\s*\d{1,3}\s*)?(?:(?:g|gr|grs|grms|grams?|gramos|grammi)\b|กรัม|公克|克)", re.IGNORECASE)
_WEIGHT_IN_KILOGRAMS = re.compile(r"(?<![\d.])(\d(?:[.,]\d{1,3})?)\s*kg\b", re.IGNORECASE)
_WEIGHT_IN_POUNDS = re.compile(r"(?<![\d.])(\d(?:\.\d{1,2})?)\s*(?:lbs?|pounds?)\b", re.IGNORECASE)
GRAMS_PER_POUND = 453.592
MIN_PLAUSIBLE_HELMET_GRAMS = 300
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
    for match in _WEIGHT_IN_POUNDS.finditer(text):
        grams = round(float(match.group(1)) * GRAMS_PER_POUND)
        if MIN_PLAUSIBLE_HELMET_GRAMS <= grams <= MAX_PLAUSIBLE_HELMET_GRAMS:
            return AttributeMatch(str(grams), match.group(0))
    return None
