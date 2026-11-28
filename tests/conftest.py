from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from helmet_scraper.claims import Claim, ClaimField, EvidenceLabel
from helmet_scraper.paths import ProjectPaths
from helmet_scraper.snapshots import SnapshotStore

FIXTURES = Path(__file__).parent / "fixtures"
FIXED_FETCH_TIME = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def project_paths(tmp_path) -> ProjectPaths:
    return ProjectPaths(root=tmp_path)


@pytest.fixture
def snapshot_store(project_paths) -> SnapshotStore:
    return SnapshotStore(project_paths.snapshots)


@pytest.fixture
def fim_listing_html() -> str:
    return read_fixture("fim_listing_synthetic.html")


def read_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def save_snapshot(store: SnapshotStore, url: str, source_id: str, html: str):
    return store.save(url, source_id, html.encode("utf-8"), "text/html", FIXED_FETCH_TIME)


def no_network(target):
    raise AssertionError(f"Unexpected fetch of {target.url}")


def make_claim(**overrides) -> Claim:
    defaults = dict(
        source_id="test",
        brand="ACME",
        model="Racer One",
        field=ClaimField.CERTIFICATION,
        value="ece_22_06",
        source_url="https://example.test/page",
        snapshot_sha256="0" * 64,
        snippet="Racer One",
        verified_at=date(2026, 11, 1),
        label=EvidenceLabel.OFFICIAL_LISTING,
    )
    return Claim(**(defaults | overrides))
