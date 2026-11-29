import json
import re
import unicodedata
from collections import Counter, defaultdict
from enum import StrEnum
from itertools import combinations
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel

from helmet_scraper.fileio import write_text_atomic
from helmet_scraper.names import DISTINCT_MODELS_FILENAME, MODEL_ALIASES_FILENAME, NameOverrides, name_key
from helmet_scraper.resolve import LIST_SOURCES, Evidence, Helmet, fuzzy_pairs
MAX_HELMETS_SHARING_URL = 2
MAX_CODE_TOKEN_LENGTH = 2
LABEL_NOISE = re.compile(r"\bfim\s*racing\s*#?\s*\d*\b|\b(?:motorcycle|helmets?)\b", re.IGNORECASE)
TOKEN = re.compile(r"[a-z]+|\d+")


class Verdict(StrEnum):
    DISTINCT = "distinct"
    SAFE_MERGE = "safe-merge"
    NEEDS_REVIEW = "needs-review"


class PairReview(BaseModel):
    brand: str
    models: tuple[str, str]
    helmet_ids: tuple[str, str]
    score: float | None
    verdict: Verdict
    reasons: list[str]


def _evidence_of(helmet: Helmet) -> list[Evidence]:
    groups = [
        *[entry.evidence for entry in helmet.certifications],
        *[entry.evidence for entry in helmet.ratings],
        *[value.evidence for value in helmet.features],
        *[value.evidence for value in helmet.specs.weight_grams],
        *[value.evidence for value in helmet.specs.shell_material],
        *[value.evidence for value in helmet.specs.retention],
        *[value.evidence for value in helmet.specs.sizes],
        helmet.helmet_type.evidence if helmet.helmet_type else [],
    ]
    return [evidence for group in groups for evidence in group]


def helmet_pages(helmet: Helmet) -> dict[str, set[str]]:
    pages: dict[str, set[str]] = defaultdict(set)
    for evidence in _evidence_of(helmet):
        pages[evidence.source_id].add(evidence.source_url)
    return pages


def canonical_url(url: str) -> str | None:
    parts = urlsplit(url.strip().lower())
    path = parts.path.rstrip("/")
    host = parts.netloc.removeprefix("www.")
    return f"{host}{path}" if host and path else None


def _canonical_urls(helmet: Helmet) -> set[str]:
    return {canonical for url in helmet.product_urls if (canonical := canonical_url(url))}


def _same_source_signal(first: Helmet, second: Helmet) -> list[str]:
    first_pages, second_pages = helmet_pages(first), helmet_pages(second)
    reasons = []
    for source in sorted(first_pages.keys() & second_pages.keys()):
        if source in LIST_SOURCES:
            if first_pages[source] & second_pages[source]:
                reasons.append(f"listed as separate entries on the same {source} list page")
        elif not (first_pages[source] & second_pages[source]):
            reasons.append(f"{source} has a separate page for each")
    return reasons


def _tokens(model: str) -> Counter[str]:
    return Counter(TOKEN.findall(LABEL_NOISE.sub(" ", unicodedata.normalize("NFKC", model)).casefold()))


def _is_code_token(token: str) -> bool:
    return any(character.isdigit() for character in token) or len(token) <= MAX_CODE_TOKEN_LENGTH


def _name_signal(first: Helmet, second: Helmet) -> tuple[list[str], list[str]]:
    first_tokens, second_tokens = _tokens(first.model), _tokens(second.model)
    if first_tokens == second_tokens:
        return [], ["names differ only by a label such as FIM Racing #N"]
    differing = (first_tokens - second_tokens) + (second_tokens - first_tokens)
    codes = sorted(token for token in differing if _is_code_token(token))
    if codes:
        return [f"model codes differ ({', '.join(codes)})"], []
    return [], []


def _shared_urls(first: Helmet, second: Helmet, url_counts: Counter[tuple[str, str]]) -> list[str]:
    return sorted(
        url
        for url in _canonical_urls(first) & _canonical_urls(second)
        if url_counts[(first.brand, url)] <= MAX_HELMETS_SHARING_URL
    )


def classify_pair(first: Helmet, second: Helmet, score: float | None, url_counts: Counter[tuple[str, str]]) -> PairReview:
    distinct_reasons = _same_source_signal(first, second)
    name_distinct, name_merge = _name_signal(first, second)
    distinct_reasons += name_distinct
    merge_reasons = list(name_merge)
    if shared := _shared_urls(first, second, url_counts):
        merge_reasons.append(f"same product page ({shared[0]})")

    if distinct_reasons and merge_reasons:
        verdict, reasons = Verdict.NEEDS_REVIEW, ["conflicting signals", *distinct_reasons, *merge_reasons]
    elif distinct_reasons:
        verdict, reasons = Verdict.DISTINCT, distinct_reasons
    elif merge_reasons:
        verdict, reasons = Verdict.SAFE_MERGE, merge_reasons
    else:
        verdict, reasons = Verdict.NEEDS_REVIEW, ["no rule decided this pair"]
    return PairReview(
        brand=first.brand,
        models=(first.model, second.model),
        helmet_ids=(first.id, second.id),
        score=score,
        verdict=verdict,
        reasons=reasons,
    )


def _pair_key(first: Helmet, second: Helmet) -> tuple[str, str]:
    return tuple(sorted((first.id, second.id)))


def review_merges(helmets: list[Helmet], overrides: NameOverrides) -> list[PairReview]:
    pairs: dict[tuple[str, str], tuple[Helmet, Helmet, float | None]] = {}
    for first, second, score in fuzzy_pairs(helmets, overrides):
        pairs[_pair_key(first, second)] = (first, second, score)

    by_label_free_name: dict[tuple[str, str | None, tuple], list[Helmet]] = defaultdict(list)
    for helmet in helmets:
        by_label_free_name[(helmet.brand, helmet.region, tuple(sorted(_tokens(helmet.model).elements())))].append(helmet)
    for group in by_label_free_name.values():
        for first, second in combinations(sorted(group, key=lambda helmet: helmet.id), 2):
            if not overrides.are_known_distinct(first.brand, first.model, second.model):
                pairs.setdefault(_pair_key(first, second), (first, second, None))

    by_brand_url: dict[tuple[str, str], list[Helmet]] = defaultdict(list)
    for helmet in helmets:
        for url in _canonical_urls(helmet):
            by_brand_url[(helmet.brand, url)].append(helmet)
    url_counts = Counter({key: len(group) for key, group in by_brand_url.items()})
    for group in by_brand_url.values():
        if len(group) == MAX_HELMETS_SHARING_URL:
            first, second = sorted(group, key=lambda helmet: helmet.id)
            if first.region == second.region and not overrides.are_known_distinct(first.brand, first.model, second.model):
                pairs.setdefault(_pair_key(first, second), (first, second, None))

    reviews = [classify_pair(first, second, score, url_counts) for first, second, score in pairs.values()]
    return sorted(reviews, key=lambda review: (review.brand, review.models))


def _read_list(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def _write_list(path: Path, entries: list[dict]) -> None:
    write_text_atomic(path, json.dumps(entries, indent=2, ensure_ascii=False) + "\n")


def _add_alias(entries: list[dict], brand: str, first: str, second: str, reason: str) -> bool:
    brand_key = name_key(brand)
    by_canonical = {(name_key(entry["brand"]), name_key(entry["model"])): entry for entry in entries}
    by_alias = {(name_key(entry["brand"]), name_key(alias)): entry for entry in entries for alias in entry["aliases"]}

    def canonical_entry(model: str) -> dict | None:
        return by_canonical.get((brand_key, name_key(model))) or by_alias.get((brand_key, name_key(model)))

    first_entry, second_entry = canonical_entry(first), canonical_entry(second)
    if first_entry is not None and first_entry is second_entry:
        return False
    target = first_entry or second_entry
    if target is None:
        canonical, alias = sorted((first, second), key=lambda model: (len(model), model))
        entries.append({"brand": brand, "model": canonical, "aliases": [alias], "reason": reason, "auto": True})
        return True
    absorbed = second_entry if target is first_entry else first_entry
    names = [first, second]
    if absorbed is not None:
        names += [absorbed["model"], *absorbed["aliases"]]
        entries.remove(absorbed)
    known = {name_key(target["model"]), *(name_key(alias) for alias in target["aliases"])}
    for name in names:
        if name_key(name) not in known:
            known.add(name_key(name))
            target["aliases"].append(name)
    return True


def apply_decisions(overrides_directory: Path, reviews: list[PairReview]) -> int:
    distinct_path = overrides_directory / DISTINCT_MODELS_FILENAME
    alias_path = overrides_directory / MODEL_ALIASES_FILENAME
    distinct_entries, alias_entries = _read_list(distinct_path), _read_list(alias_path)
    known_distinct = {
        (name_key(entry["brand"]), frozenset(name_key(model) for model in entry["models"])) for entry in distinct_entries
    }
    changes = 0
    for review in reviews:
        reason = "; ".join(review.reasons)
        if review.verdict == Verdict.DISTINCT:
            key = (name_key(review.brand), frozenset(name_key(model) for model in review.models))
            if key not in known_distinct:
                known_distinct.add(key)
                distinct_entries.append(
                    {"brand": review.brand, "models": sorted(review.models), "reason": reason, "auto": True}
                )
                changes += 1
        elif review.verdict == Verdict.SAFE_MERGE:
            changes += _add_alias(alias_entries, review.brand, review.models[0], review.models[1], reason)
    if changes:
        _write_list(distinct_path, distinct_entries)
        _write_list(alias_path, alias_entries)
    return changes
