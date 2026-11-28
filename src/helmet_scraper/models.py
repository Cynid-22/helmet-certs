import json
from collections import Counter, defaultdict

from helmet_scraper.paths import ProjectPaths
from helmet_scraper.pipeline import load_discovered_targets
from helmet_scraper.snapshots import SnapshotStore
from helmet_scraper.sources.base import NotAHelmetPage

MIN_PAGES_FOR_A_LINE = 2
MAX_EXAMPLES = 3
MAX_UNMATCHED_SHOWN = 25


def collect_model_names(source, store: SnapshotStore, paths: ProjectPaths) -> Counter[str]:
    models: Counter[str] = Counter()
    for target in load_discovered_targets(paths, source.source_id) or []:
        snapshot = store.latest(target.url)
        if snapshot is None:
            continue
        try:
            claims = source.extract(snapshot, store.read_text(snapshot))
        except NotAHelmetPage:
            continue
        models[claims[0].model] += 1
    return models


def suggest_lines(names: Counter[str]) -> list[tuple[str, int, list[str], list[tuple[str, int]]]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for name in names:
        groups[name.split()[0]].append(name)
    suggestions = []
    for first_word, members in sorted(groups.items()):
        pages = sum(names[name] for name in members)
        second_level: Counter[str] = Counter()
        for name in members:
            words = name.split()
            if len(words) > 1:
                second_level[" ".join(words[:2])] += names[name]
        splits = [(prefix, count) for prefix, count in second_level.most_common() if count >= MIN_PAGES_FOR_A_LINE]
        suggestions.append((first_word, pages, sorted(members)[:MAX_EXAMPLES], splits if len(splits) > 1 else []))
    return suggestions


def describe_models(source, store: SnapshotStore, paths: ProjectPaths) -> list[str]:
    names = collect_model_names(source, store, paths)
    lines = [f"=== {source.source_id}: {sum(names.values())} pages, {len(names)} distinct model names"]
    unmatched = source.unmatched_models(set(names))
    if getattr(source.site, "model_lines", None):
        lines.append(f"model_lines: {len(source.site.model_lines)} configured, {len(unmatched)} names not covered")
        for name in unmatched[:MAX_UNMATCHED_SHOWN]:
            lines.append(f"  not covered: {name} ({names[name]} pages)")
        return lines
    lines.append("no model_lines configured. Draft by first word (edit, then paste into the site entry):")
    draft: list[str] = []
    for first_word, pages, examples, splits in suggest_lines(names):
        if splits:
            shown = ", ".join(f"{prefix} ({count})" for prefix, count in splits)
            lines.append(f"  {first_word} ({pages} pages) REVIEW, may be several models or colour names: {shown}")
            draft.extend(prefix for prefix, _ in splits)
        else:
            lines.append(f"  {first_word} ({pages} pages): {', '.join(examples)}")
            draft.append(first_word)
    lines.append("draft model_lines: " + json.dumps(draft, ensure_ascii=False))
    return lines
