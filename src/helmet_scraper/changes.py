from dataclasses import dataclass, field
from datetime import date


@dataclass
class HelmetChange:
    helmet_id: str
    added_certifications: list[str] = field(default_factory=list)
    removed_certifications: list[str] = field(default_factory=list)
    previous_type: str | None = None
    new_type: str | None = None


@dataclass
class ChangeSet:
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changed: list[HelmetChange] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not (self.added or self.removed or self.changed)

    @property
    def needs_review(self) -> bool:
        return bool(self.removed) or any(change.removed_certifications for change in self.changed)


def _certification_ids(helmet: dict) -> set[str]:
    certifications = {certification["id"] for certification in helmet["certifications"]}
    ratings = {f"{rating['id']}:{rating['score']}" for rating in helmet.get("ratings", [])}
    return certifications | ratings


def _helmet_type(helmet: dict) -> str | None:
    return helmet["helmet_type"]["value"] if helmet.get("helmet_type") else None


def compare_helmets(previous: list[dict], current: list[dict]) -> ChangeSet:
    previous_by_id = {helmet["id"]: helmet for helmet in previous}
    current_by_id = {helmet["id"]: helmet for helmet in current}
    change_set = ChangeSet(
        added=sorted(current_by_id.keys() - previous_by_id.keys()),
        removed=sorted(previous_by_id.keys() - current_by_id.keys()),
    )
    for helmet_id in sorted(previous_by_id.keys() & current_by_id.keys()):
        before, after = previous_by_id[helmet_id], current_by_id[helmet_id]
        change = HelmetChange(
            helmet_id=helmet_id,
            added_certifications=sorted(_certification_ids(after) - _certification_ids(before)),
            removed_certifications=sorted(_certification_ids(before) - _certification_ids(after)),
        )
        if _helmet_type(before) != _helmet_type(after):
            change.previous_type, change.new_type = _helmet_type(before), _helmet_type(after)
        if change.added_certifications or change.removed_certifications or change.new_type != change.previous_type:
            change_set.changed.append(change)
    return change_set


def render_changelog_section(change_set: ChangeSet, run_date: date) -> str:
    lines = [f"## {run_date.isoformat()}", ""]
    if change_set.needs_review:
        lines += ["**Needs review:** removals below.", ""]
    if change_set.added:
        lines += ["### Added", *[f"- {helmet_id}" for helmet_id in change_set.added], ""]
    if change_set.removed:
        lines += ["### Removed", *[f"- {helmet_id}" for helmet_id in change_set.removed], ""]
    if change_set.changed:
        lines.append("### Changed")
        for change in change_set.changed:
            details = []
            if change.added_certifications:
                details.append("+" + ", +".join(change.added_certifications))
            if change.removed_certifications:
                details.append("-" + ", -".join(change.removed_certifications))
            if change.new_type != change.previous_type:
                details.append(f"type {change.previous_type} -> {change.new_type}")
            lines.append(f"- {change.helmet_id}: {'; '.join(details)}")
        lines.append("")
    return "\n".join(lines)
