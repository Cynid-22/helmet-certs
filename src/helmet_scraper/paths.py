from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class ProjectPaths:
    root: Path = REPO_ROOT

    @property
    def snapshots(self) -> Path:
        return self.root / "snapshots"

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def claims(self) -> Path:
        return self.data / "claims"

    @property
    def overrides(self) -> Path:
        return self.data / "overrides"

    @property
    def review(self) -> Path:
        return self.data / "review"

    @property
    def helmets_json(self) -> Path:
        return self.data / "helmets.json"

    @property
    def changelog(self) -> Path:
        return self.data / "changelog.md"

    @property
    def site(self) -> Path:
        return self.root / "docs"

    @property
    def site_data(self) -> Path:
        return self.site / "data" / "helmets.json"

    @property
    def manufacturers_config(self) -> Path:
        return self.root / "config" / "manufacturers.json"
