import json
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

from helmet_scraper.certifications import CERTIFICATIONS
from helmet_scraper.fileio import write_text_atomic
from helmet_scraper.paths import ProjectPaths
from helmet_scraper.sources.research import load_research_sites

SNAPSHOT_HASH_LENGTH = 12
MAKER_SOURCE_PREFIX = "maker-"
RATING_SOURCE_NAMES = {
    "sharp": "SHARP",
    "snell": "Snell Foundation",
    "fim": "FIM homologation list",
    "certimoov": "Certimoov",
}


class EvidenceTable:
    def __init__(self) -> None:
        self.rows: list[list] = []
        self._index: dict[tuple, int] = {}

    def add(self, evidence: dict) -> int:
        row = (
            evidence["source_id"],
            evidence["source_url"],
            evidence["snippet"],
            evidence.get("detail"),
            evidence["verified_at"],
            evidence["label"],
            (evidence.get("snapshot_sha256") or "")[:SNAPSHOT_HASH_LENGTH],
        )
        if row not in self._index:
            self._index[row] = len(self.rows)
            self.rows.append(list(row))
        return self._index[row]

    def add_all(self, evidence_list: list[dict]) -> list[int]:
        return [self.add(evidence) for evidence in evidence_list]


def _valued(entries: list[dict], table: EvidenceTable) -> list[list]:
    return [[entry["value"], table.add_all(entry["evidence"])] for entry in entries]


def _all_evidence(helmet: dict) -> list[dict]:
    entries = [*helmet["certifications"], *helmet["ratings"], *helmet["features"]]
    entries += [entry for values in helmet["specs"].values() for entry in values]
    if helmet.get("helmet_type"):
        entries.append(helmet["helmet_type"])
    return [evidence for entry in entries for evidence in entry["evidence"]]


def official_link(helmet: dict) -> dict | None:
    maker_pages = Counter(
        evidence["source_url"]
        for evidence in _all_evidence(helmet)
        if evidence["source_id"].startswith(MAKER_SOURCE_PREFIX)
    )
    if maker_pages:
        url = min(maker_pages, key=lambda page: (-maker_pages[page], len(page), page))
        return {"url": url, "kind": "product"}
    if helmet["product_urls"]:
        return {"url": max(helmet["product_urls"], key=lambda page: (len(urlparse(page).path.strip("/")), page)), "kind": "site"}
    return None


def _compact_helmet(helmet: dict, table: EvidenceTable) -> dict:
    helmet_type = helmet.get("helmet_type")
    specs = helmet["specs"]
    return {
        "id": helmet["id"],
        "brand": helmet["brand"],
        "model": helmet["model"],
        "names": helmet["alternate_names"] + helmet["native_names"],
        "region": helmet["region"],
        "type": [helmet_type["value"], table.add_all(helmet_type["evidence"])] if helmet_type else None,
        "certs": [[cert["id"], table.add_all(cert["evidence"])] for cert in helmet["certifications"]],
        "ratings": [[rating["id"], rating["score"], table.add_all(rating["evidence"])] for rating in helmet["ratings"]],
        "weight": _valued(specs["weight_grams"], table),
        "shell": _valued(specs["shell_material"], table),
        "retention": _valued(specs["retention"], table),
        "sizes": _valued(specs["sizes"], table),
        "features": _valued(helmet["features"], table),
        "urls": helmet["product_urls"],
        "official": official_link(helmet),
        "equivalents": [[item["id"], item["model"], item["region"]] for item in helmet["equivalents"]],
        "verified": helmet["last_verified"],
    }


def _source_names(paths: ProjectPaths) -> dict[str, str]:
    names = dict(RATING_SOURCE_NAMES)
    for site in load_research_sites(paths):
        names.setdefault(site.source_id, f"{site.brand} {site.market} website")
    for site in json.loads(paths.manufacturers_config.read_text(encoding="utf-8")):
        names[f"maker-{site['id']}"] = f"{site['brand']} {site['market']} website"
    return names


def build_site_data(helmets_document: dict, source_names: dict[str, str]) -> dict:
    table = EvidenceTable()
    helmets = [_compact_helmet(helmet, table) for helmet in helmets_document["helmets"]]
    hosts: dict[str, str] = {}
    for row in table.rows:
        hosts.setdefault(row[0], urlparse(row[1]).netloc)
    return {
        "generated_on": helmets_document["generated_on"],
        "standards": [
            {"id": cert.id, "name": cert.name, "kind": str(cert.kind), "region": cert.region} for cert in CERTIFICATIONS
        ],
        "sources": {
            source_id: {"name": source_names.get(source_id, source_id), "host": host}
            for source_id, host in sorted(hosts.items())
        },
        "evidence_fields": ["source", "url", "snippet", "detail", "verified_at", "label", "snapshot"],
        "evidence": table.rows,
        "helmets": helmets,
    }


def export_site_data(paths: ProjectPaths) -> Path:
    document = json.loads(paths.helmets_json.read_text(encoding="utf-8"))
    site_data = build_site_data(document, _source_names(paths))
    write_text_atomic(paths.site_data, json.dumps(site_data, ensure_ascii=False, separators=(",", ":")))
    return paths.site_data
