import json
from dataclasses import dataclass, field
from datetime import date

from helmet_scraper.changes import ChangeSet, compare_helmets, render_changelog_section
from helmet_scraper.certifications import CERTIFICATIONS_BY_ID, CertificationKind
from helmet_scraper.claims import Claim, ClaimField, read_claims
from helmet_scraper.fileio import write_text_atomic
from helmet_scraper.merge_review import PairReview, Verdict, apply_decisions, review_merges
from helmet_scraper.names import NameOverrides
from helmet_scraper.paths import ProjectPaths
from helmet_scraper.resolve import resolve_helmets
from helmet_scraper.sources.fim import FimSource

CHANGELOG_HEADER = "# Data changelog\n"
MAX_REVIEW_PASSES = 5
RACING_LIST_SOURCE = FimSource.source_id


@dataclass
class BuildReport:
    claim_count: int
    helmet_count: int
    change_set: ChangeSet
    is_initial_build: bool
    auto_decisions: list[PairReview]
    needs_human: list[PairReview]
    decisions_applied: bool
    helmets_with_conflicts: int = 0

    @property
    def auto_distinct(self) -> int:
        return sum(1 for review in self.auto_decisions if review.verdict == Verdict.DISTINCT)

    @property
    def auto_merged(self) -> int:
        return sum(1 for review in self.auto_decisions if review.verdict == Verdict.SAFE_MERGE)


def _write_json(path, payload) -> None:
    write_text_atomic(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def _prepend_changelog(paths: ProjectPaths, section: str) -> None:
    existing = paths.changelog.read_text(encoding="utf-8") if paths.changelog.exists() else CHANGELOG_HEADER
    body = existing.removeprefix(CHANGELOG_HEADER).lstrip("\n")
    write_text_atomic(paths.changelog, f"{CHANGELOG_HEADER}\n{section}\n{body}")


def is_unlisted_racing_claim(claim: Claim) -> bool:
    certification = CERTIFICATIONS_BY_ID.get(claim.value) if claim.field == ClaimField.CERTIFICATION else None
    return certification is not None and certification.kind == CertificationKind.RACING and claim.source_id != RACING_LIST_SOURCE


def build(paths: ProjectPaths, run_date: date, apply_review: bool = False) -> BuildReport:
    claims = [
        claim
        for claims_file in sorted(paths.claims.glob("*.jsonl"))
        for claim in read_claims(claims_file)
        if not is_unlisted_racing_claim(claim)
    ]
    overrides = NameOverrides.load(paths.overrides)
    helmets = resolve_helmets(claims, overrides)
    reviews = review_merges(helmets, overrides)

    auto_decisions = [review for review in reviews if review.verdict != Verdict.NEEDS_REVIEW]
    if apply_review:
        applied: list[PairReview] = []
        for _ in range(MAX_REVIEW_PASSES):
            decided = [review for review in reviews if review.verdict != Verdict.NEEDS_REVIEW]
            if not apply_decisions(paths.overrides, decided):
                break
            applied += decided
            overrides = NameOverrides.load(paths.overrides)
            helmets = resolve_helmets(claims, overrides)
            reviews = review_merges(helmets, overrides)
        auto_decisions = applied
    needs_human = [review for review in reviews if review.verdict == Verdict.NEEDS_REVIEW]

    current = [helmet.model_dump(mode="json") for helmet in helmets]
    previous = []
    if paths.helmets_json.exists():
        previous = json.loads(paths.helmets_json.read_text(encoding="utf-8"))["helmets"]
    is_initial_build = not previous
    change_set = compare_helmets(previous, current)

    _write_json(paths.helmets_json, {"generated_on": run_date.isoformat(), "helmet_count": len(current), "helmets": current})
    if is_initial_build:
        _prepend_changelog(paths, f"## {run_date.isoformat()}\n\nInitial build: {len(current)} helmets.\n")
    elif not change_set.is_empty:
        _prepend_changelog(paths, render_changelog_section(change_set, run_date))

    _write_json(paths.review / "merge_candidates.json", [review.model_dump(mode="json") for review in needs_human])
    _write_json(paths.review / "merge_auto.json", [review.model_dump(mode="json") for review in auto_decisions])
    conflicted = [helmet.model_dump(mode="json", include={"id", "conflicts"}) for helmet in helmets if helmet.conflicts]
    _write_json(paths.review / "conflicts.json", conflicted)

    return BuildReport(
        claim_count=len(claims),
        helmet_count=len(current),
        change_set=change_set,
        is_initial_build=is_initial_build,
        auto_decisions=auto_decisions,
        needs_human=needs_human,
        decisions_applied=apply_review,
        helmets_with_conflicts=len(conflicted),
    )
