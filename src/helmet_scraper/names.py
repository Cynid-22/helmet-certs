import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

BRAND_ALIASES_FILENAME = "brand_aliases.json"
MODEL_ALIASES_FILENAME = "model_aliases.json"
DISTINCT_MODELS_FILENAME = "distinct_models.json"
EQUIVALENT_MODELS_FILENAME = "equivalent_models.json"

_NON_ALPHANUMERIC = re.compile(r"[^0-9A-Z]+")
_ROMAN_NUMERAL_WORD = re.compile(r"(?<![0-9A-Z])(IV|III|LLL|II)(?![0-9A-Z])")
_ROMAN_NUMERAL_VALUES = {"II": "2", "III": "3", "LLL": "3", "IV": "4"}
_COMPANY_WORDS = re.compile(
    r"\b(?:helmets?|ltd|limited|inc|co|corp|corporation|company|gmbh|llc|s\.?p\.?a|s\.?r\.?l|s\.?a)\b\.?",
    re.IGNORECASE,
)


def name_key(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    numbered = _ROMAN_NUMERAL_WORD.sub(lambda match: _ROMAN_NUMERAL_VALUES[match.group(1)], ascii_name.upper())
    return _NON_ALPHANUMERIC.sub("", numbered)


def strip_company_words(name: str) -> str:
    return collapse_whitespace(_COMPANY_WORDS.sub(" ", name)).strip(" ,.-")


def brand_base_key(name: str) -> str:
    return name_key(strip_company_words(name)) or name_key(name)


def slug(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


def collapse_whitespace(text: str) -> str:
    return " ".join(text.split())


@dataclass
class NameOverrides:
    brand_display_by_key: dict[str, str] = field(default_factory=dict)
    model_key_by_alias_key: dict[tuple[str, str], str] = field(default_factory=dict)
    model_name_by_key: dict[tuple[str, str], str] = field(default_factory=dict)
    distinct_model_pairs: set[tuple[str, frozenset[str]]] = field(default_factory=set)
    equivalent_groups: list[tuple[str, frozenset[str], str | None]] = field(default_factory=list)

    @classmethod
    def load(cls, overrides_directory: Path) -> "NameOverrides":
        overrides = cls()
        brand_path = overrides_directory / BRAND_ALIASES_FILENAME
        if brand_path.exists():
            for display_name, aliases in json.loads(brand_path.read_text(encoding="utf-8")).items():
                for alias in [display_name, *aliases]:
                    overrides.brand_display_by_key[name_key(alias)] = display_name
                    overrides.brand_display_by_key.setdefault(brand_base_key(alias), display_name)
        model_path = overrides_directory / MODEL_ALIASES_FILENAME
        if model_path.exists():
            for entry in json.loads(model_path.read_text(encoding="utf-8")):
                brand_key = overrides.brand_key(entry["brand"])
                canonical_key = name_key(entry["model"])
                overrides.model_name_by_key[(brand_key, canonical_key)] = entry["model"]
                for alias in entry["aliases"]:
                    overrides.model_key_by_alias_key[(brand_key, name_key(alias))] = canonical_key
        distinct_path = overrides_directory / DISTINCT_MODELS_FILENAME
        if distinct_path.exists():
            for entry in json.loads(distinct_path.read_text(encoding="utf-8")):
                overrides.distinct_model_pairs.add(
                    (overrides.brand_key(entry["brand"]), frozenset(name_key(model) for model in entry["models"]))
                )
        equivalent_path = overrides_directory / EQUIVALENT_MODELS_FILENAME
        if equivalent_path.exists():
            for entry in json.loads(equivalent_path.read_text(encoding="utf-8")):
                overrides.equivalent_groups.append(
                    (
                        overrides.brand_key(entry["brand"]),
                        frozenset(overrides.model_key(entry["brand"], model) for model in entry["models"]),
                        entry.get("note"),
                    )
                )
        return overrides

    def are_known_distinct(self, raw_brand: str, first_model: str, second_model: str) -> bool:
        pair = frozenset({name_key(first_model), name_key(second_model)})
        return (self.brand_key(raw_brand), pair) in self.distinct_model_pairs

    def brand_display(self, raw_brand: str) -> str:
        for key in (name_key(raw_brand), brand_base_key(raw_brand)):
            if key in self.brand_display_by_key:
                return self.brand_display_by_key[key]
        return collapse_whitespace(raw_brand)

    def brand_key(self, raw_brand: str) -> str:
        return brand_base_key(self.brand_display(raw_brand))

    def canonical_model_name(self, raw_brand: str, raw_model: str) -> str | None:
        brand_key = self.brand_key(raw_brand)
        canonical_key = self.model_key_by_alias_key.get((brand_key, name_key(raw_model)))
        return self.model_name_by_key.get((brand_key, canonical_key)) if canonical_key else None

    def model_key(self, raw_brand: str, raw_model: str) -> str:
        brand_key = self.brand_key(raw_brand)
        model_key = name_key(raw_model)
        return self.model_key_by_alias_key.get((brand_key, model_key), model_key)
