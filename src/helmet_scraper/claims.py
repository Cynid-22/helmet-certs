import json
from datetime import date
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel

from helmet_scraper.fileio import write_text_atomic

RATING_SEPARATOR = ":"


class ClaimField(StrEnum):
    CERTIFICATION = "certification"
    RATING = "rating"
    HELMET_TYPE = "helmet_type"
    ALTERNATE_NAME = "alternate_name"
    WEIGHT_GRAMS = "weight_grams"
    SHELL_MATERIAL = "shell_material"
    RETENTION = "retention"
    SIZES = "sizes"
    FEATURE = "feature"
    PRODUCT_URL = "product_url"


class EvidenceLabel(StrEnum):
    OFFICIAL_LISTING = "official-listing"
    MANUFACTURER_CLAIMED = "manufacturer-claimed"
    INDEPENDENT_RATING = "independent-rating"


class Claim(BaseModel):
    source_id: str
    brand: str
    model: str
    model_native: str | None = None
    region: str | None = None
    field: ClaimField
    value: str
    detail: str | None = None
    source_url: str
    snapshot_sha256: str
    snippet: str
    context: str | None = None
    verified_at: date
    label: EvidenceLabel


def rating_value(rating_id: str, score: str) -> str:
    return f"{rating_id}{RATING_SEPARATOR}{score}"


def split_rating_value(value: str) -> tuple[str, str]:
    rating_id, score = value.split(RATING_SEPARATOR, 1)
    return rating_id, score


def write_claims(path: Path, claims: list[Claim]) -> None:
    ordered = sorted(
        claims, key=lambda claim: (claim.brand, claim.model, claim.field, claim.value, claim.source_url)
    )
    write_text_atomic(path, "".join(claim.model_dump_json() + "\n" for claim in ordered))


def read_claims(path: Path) -> list[Claim]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as claims_file:
        return [Claim.model_validate(json.loads(line)) for line in claims_file if line.strip()]
