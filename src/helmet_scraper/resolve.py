from collections import Counter, defaultdict
from datetime import date
from itertools import combinations

from pydantic import BaseModel
from rapidfuzz import fuzz

from helmet_scraper.certifications import CERTIFICATIONS_BY_ID
from helmet_scraper.claims import Claim, ClaimField, EvidenceLabel, split_rating_value
from helmet_scraper.names import NameOverrides, name_key, slug

LIST_SOURCES = frozenset({"fim", "snell"})

MERGE_SUGGESTION_MIN_SCORE = 85
HELMET_TYPE_PARENT = {"off-road": "full-face", "adventure": "full-face", "modular": "full-face"}


class Evidence(BaseModel):
    source_id: str
    source_url: str
    snippet: str
    detail: str | None
    context: str | None
    verified_at: date
    label: EvidenceLabel
    snapshot_sha256: str


class CertificationEntry(BaseModel):
    id: str
    name: str
    kind: str
    evidence: list[Evidence]


class RatingEntry(BaseModel):
    id: str
    name: str
    score: str
    evidence: list[Evidence]


class TypedValue(BaseModel):
    value: str
    evidence: list[Evidence]


class Specs(BaseModel):
    weight_grams: list[TypedValue]
    shell_material: list[TypedValue]
    retention: list[TypedValue]
    sizes: list[TypedValue]


class Conflict(BaseModel):
    field: str
    values: list[str]


class Equivalent(BaseModel):
    id: str
    model: str
    region: str | None
    note: str


class Helmet(BaseModel):
    id: str
    brand: str
    model: str
    native_names: list[str] = []
    region: str | None
    alternate_names: list[str]
    helmet_type: TypedValue | None
    certifications: list[CertificationEntry]
    ratings: list[RatingEntry]
    specs: Specs
    features: list[TypedValue]
    product_urls: list[str]
    equivalents: list[Equivalent] = []
    conflicts: list[Conflict]
    last_verified: date


class MergeSuggestion(BaseModel):
    brand: str
    models: tuple[str, str]
    score: float


HelmetKey = tuple[str, str, str]


def _evidence(claim: Claim) -> Evidence:
    return Evidence(
        source_id=claim.source_id,
        source_url=claim.source_url,
        snippet=claim.snippet,
        detail=claim.detail,
        context=claim.context,
        verified_at=claim.verified_at,
        label=claim.label,
        snapshot_sha256=claim.snapshot_sha256,
    )


def _unique_evidence(claims: list[Claim]) -> list[Evidence]:
    unique: dict[tuple[str, str, str | None], Evidence] = {}
    for claim in sorted(claims, key=lambda claim: claim.verified_at, reverse=True):
        unique.setdefault((claim.source_url, claim.snippet, claim.detail), _evidence(claim))
    return sorted(unique.values(), key=lambda evidence: (evidence.source_id, evidence.source_url, evidence.detail or ""))


def _most_common(values: list[str]) -> str:
    counts = Counter(values)
    return min(counts, key=lambda value: (-counts[value], value))


def _values_with_evidence(claims: list[Claim]) -> list[TypedValue]:
    claims_by_value: dict[str, list[Claim]] = defaultdict(list)
    for claim in claims:
        claims_by_value[claim.value].append(claim)
    return [TypedValue(value=value, evidence=_unique_evidence(grouped)) for value, grouped in sorted(claims_by_value.items())]


def _outvoted_by_parent_on_own_pages(claims: list[Claim], value: str) -> bool:
    parent = HELMET_TYPE_PARENT.get(value)
    if parent is None:
        return False
    pages_by_source: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for claim in claims:
        pages_by_source[claim.source_id][claim.value].add(claim.source_url)
    return any(
        len(pages[parent]) > len(pages[value]) for pages in pages_by_source.values() if pages[value]
    )


def _resolve_helmet_type(claims: list[Claim], conflicts: list[Conflict]) -> TypedValue | None:
    values = {claim.value for claim in claims}
    if not values:
        return None
    most_specific = [value for value in values if value not in HELMET_TYPE_PARENT.values()] or list(values)
    if len(most_specific) == 1 and all(
        value == most_specific[0] or HELMET_TYPE_PARENT.get(most_specific[0]) == value for value in values
    ):
        chosen = most_specific[0]
        if _outvoted_by_parent_on_own_pages(claims, chosen):
            chosen = HELMET_TYPE_PARENT[chosen]
        return TypedValue(value=chosen, evidence=_unique_evidence([claim for claim in claims if claim.value == chosen]))
    conflicts.append(Conflict(field=ClaimField.HELMET_TYPE, values=sorted(values)))
    return None


def group_claims(claims: list[Claim], overrides: NameOverrides) -> dict[HelmetKey, list[Claim]]:
    groups: dict[HelmetKey, list[Claim]] = defaultdict(list)
    global_claims: dict[tuple[str, str], list[Claim]] = defaultdict(list)
    for claim in claims:
        name = (overrides.brand_key(claim.brand), overrides.model_key(claim.brand, claim.model))
        if claim.region:
            groups[(*name, claim.region)].append(claim)
        else:
            global_claims[name].append(claim)

    regions_by_name: dict[tuple[str, str], list[str]] = defaultdict(list)
    for brand_key, model_key, region in list(groups):
        regions_by_name[(brand_key, model_key)].append(region)
    for name, unscoped in global_claims.items():
        for region in regions_by_name.get(name, [""]):
            groups[(*name, region)].extend(unscoped)
    return groups


def _display_model(claims: list[Claim], overrides: NameOverrides, brand: str) -> str:
    model = _most_common([claim.model for claim in claims])
    canonical = overrides.canonical_model_name(brand, model)
    if canonical and (named_as_canonical := [claim.model for claim in claims if claim.region and name_key(claim.model) == name_key(canonical)]):
        model = _most_common(named_as_canonical)
    named_only_by_lists = all(
        claim.source_id in LIST_SOURCES for claim in claims if name_key(claim.model) == name_key(model)
    )
    if named_only_by_lists:
        return overrides.canonical_model_name(brand, model) or model
    return model


def _build_helmet(claims: list[Claim], overrides: NameOverrides, region: str | None) -> Helmet:
    brand = overrides.brand_display(_most_common([claim.brand for claim in claims]))
    model = _display_model(claims, overrides, brand)
    claims_by_field: dict[ClaimField, list[Claim]] = defaultdict(list)
    for claim in claims:
        claims_by_field[claim.field].append(claim)

    conflicts: list[Conflict] = []
    helmet_type = _resolve_helmet_type(claims_by_field[ClaimField.HELMET_TYPE], conflicts)

    certification_claims: dict[str, list[Claim]] = defaultdict(list)
    for claim in claims_by_field[ClaimField.CERTIFICATION]:
        certification_claims[claim.value].append(claim)
    certifications = [
        CertificationEntry(
            id=certification_id,
            name=CERTIFICATIONS_BY_ID[certification_id].name,
            kind=CERTIFICATIONS_BY_ID[certification_id].kind,
            evidence=_unique_evidence(grouped),
        )
        for certification_id, grouped in sorted(certification_claims.items())
    ]

    rating_claims: dict[tuple[str, str], list[Claim]] = defaultdict(list)
    for claim in claims_by_field[ClaimField.RATING]:
        rating_claims[split_rating_value(claim.value)].append(claim)
    ratings = [
        RatingEntry(id=rating_id, name=CERTIFICATIONS_BY_ID[rating_id].name, score=score, evidence=_unique_evidence(grouped))
        for (rating_id, score), grouped in sorted(rating_claims.items())
    ]
    scores_by_rating: dict[str, set[str]] = defaultdict(set)
    for rating in ratings:
        scores_by_rating[rating.id].add(rating.score)
    conflicts.extend(
        Conflict(field=f"rating:{rating_id}", values=sorted(scores))
        for rating_id, scores in sorted(scores_by_rating.items())
        if len(scores) > 1
    )

    alternate_names = sorted({claim.value for claim in claims_by_field[ClaimField.ALTERNATE_NAME]} - {model})
    helmet_id = slug(f"{brand} {model}" + (f" {region}" if region else ""))
    return Helmet(
        id=helmet_id,
        brand=brand,
        model=model,
        native_names=sorted({claim.model_native for claim in claims if claim.model_native}),
        region=region,
        alternate_names=alternate_names,
        helmet_type=helmet_type,
        certifications=certifications,
        ratings=ratings,
        specs=Specs(
            weight_grams=_values_with_evidence(claims_by_field[ClaimField.WEIGHT_GRAMS]),
            shell_material=_values_with_evidence(claims_by_field[ClaimField.SHELL_MATERIAL]),
            retention=_values_with_evidence(claims_by_field[ClaimField.RETENTION]),
            sizes=_values_with_evidence(claims_by_field[ClaimField.SIZES]),
        ),
        features=_values_with_evidence(claims_by_field[ClaimField.FEATURE]),
        product_urls=sorted({claim.value for claim in claims_by_field[ClaimField.PRODUCT_URL]}),
        conflicts=conflicts,
        last_verified=max(claim.verified_at for claim in claims),
    )


SAME_NAME_NOTE = "Same model name sold in another market"


def _link_equivalents(built: list[tuple[HelmetKey, Helmet]], overrides: NameOverrides) -> None:
    links: dict[str, dict[str, Equivalent]] = defaultdict(dict)

    def link(members: list[Helmet], note: str) -> None:
        for helmet in members:
            for other in members:
                if other is not helmet:
                    links[helmet.id][other.id] = Equivalent(id=other.id, model=other.model, region=other.region, note=note)

    by_name: dict[tuple[str, str], list[Helmet]] = defaultdict(list)
    for (brand_key, model_key, _), helmet in built:
        by_name[(brand_key, model_key)].append(helmet)
    for members in by_name.values():
        link(members, SAME_NAME_NOTE)
    for brand_key, model_keys, note in overrides.equivalent_groups:
        members = [helmet for (key_brand, key_model, _), helmet in built if key_brand == brand_key and key_model in model_keys]
        link(members, note or "Sold under another name in another market")
    for _, helmet in built:
        helmet.equivalents = sorted(links[helmet.id].values(), key=lambda equivalent: equivalent.id)


def resolve_helmets(claims: list[Claim], overrides: NameOverrides) -> list[Helmet]:
    built = [
        (key, _build_helmet(grouped, overrides, key[2] or None))
        for key, grouped in group_claims(claims, overrides).items()
    ]
    seen_ids: Counter[str] = Counter()
    for _, helmet in sorted(built, key=lambda item: (item[1].id, item[1].model)):
        seen_ids[helmet.id] += 1
        if seen_ids[helmet.id] > 1:
            helmet.id = f"{helmet.id}-{seen_ids[helmet.id]}"
    _link_equivalents(built, overrides)
    return sorted((helmet for _, helmet in built), key=lambda helmet: helmet.id)


def fuzzy_pairs(helmets: list[Helmet], overrides: NameOverrides) -> list[tuple[Helmet, Helmet, float]]:
    helmets_by_brand: dict[str, list[Helmet]] = defaultdict(list)
    for helmet in helmets:
        helmets_by_brand[helmet.brand].append(helmet)
    pairs = []
    for brand, brand_helmets in sorted(helmets_by_brand.items()):
        for first, second in combinations(sorted(brand_helmets, key=lambda helmet: helmet.model), 2):
            if first.region != second.region or overrides.are_known_distinct(brand, first.model, second.model):
                continue
            score = fuzz.token_sort_ratio(first.model, second.model)
            if score >= MERGE_SUGGESTION_MIN_SCORE:
                pairs.append((first, second, round(score, 1)))
    return pairs


def suggest_merges(helmets: list[Helmet], overrides: NameOverrides) -> list[MergeSuggestion]:
    return [
        MergeSuggestion(brand=first.brand, models=(first.model, second.model), score=score)
        for first, second, score in fuzzy_pairs(helmets, overrides)
    ]
