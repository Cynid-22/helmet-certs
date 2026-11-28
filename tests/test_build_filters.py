from datetime import date

import pytest

from helmet_scraper.build import is_unlisted_racing_claim
from helmet_scraper.claims import Claim, ClaimField, EvidenceLabel


def _claim(source_id: str, field: ClaimField, value: str) -> Claim:
    return Claim(
        source_id=source_id,
        brand="Example",
        model="Racer",
        field=field,
        value=value,
        source_url="https://example.com/racer",
        snapshot_sha256="a" * 64,
        snippet="FRHPhe-02",
        verified_at=date(2026, 11, 28),
        label=EvidenceLabel.MANUFACTURER_CLAIMED,
    )


@pytest.mark.parametrize(
    ("source_id", "field", "value", "dropped"),
    [
        ("maker-example-eu", ClaimField.CERTIFICATION, "fim_frhphe_02", True),
        ("maker-example-eu", ClaimField.CERTIFICATION, "fim_frhphe_01", True),
        ("fim", ClaimField.CERTIFICATION, "fim_frhphe_02_circuit", False),
        ("maker-example-eu", ClaimField.CERTIFICATION, "ece_22_06", False),
        ("maker-example-eu", ClaimField.HELMET_TYPE, "full-face", False),
    ],
)
def test_racing_homologation_only_comes_from_the_fim_lists(source_id, field, value, dropped):
    assert is_unlisted_racing_claim(_claim(source_id, field, value)) is dropped
