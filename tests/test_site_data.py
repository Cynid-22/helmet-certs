from helmet_scraper.certifications import CERTIFICATIONS
from helmet_scraper.site_data import build_site_data, official_link


def _evidence(snippet: str) -> dict:
    return {
        "source_id": "maker-example-eu",
        "source_url": "https://example.com/helmets/one",
        "snippet": snippet,
        "detail": None,
        "context": "Example EU website",
        "verified_at": "2026-11-10",
        "label": "manufacturer-claimed",
        "snapshot_sha256": "a" * 64,
    }


def _helmet(helmet_id: str, certificate_snippet: str) -> dict:
    page = _evidence(certificate_snippet)
    return {
        "id": helmet_id,
        "brand": "Example",
        "model": helmet_id,
        "native_names": [],
        "alternate_names": ["Old name"],
        "region": "EU",
        "helmet_type": {"value": "full-face", "evidence": [page]},
        "certifications": [{"id": "ece_22_06", "name": "ECE 22.06", "kind": "regulatory", "evidence": [page]}],
        "ratings": [],
        "specs": {"weight_grams": [{"value": "1400", "evidence": [page]}], "shell_material": [], "retention": [], "sizes": []},
        "features": [],
        "product_urls": ["https://example.com/helmets/one"],
        "equivalents": [],
        "last_verified": "2026-11-10",
    }


def test_site_data_stores_each_quote_once_and_points_to_it():
    document = {"generated_on": "2026-11-28", "helmets": [_helmet("one", "ECE 22.06"), _helmet("two", "ECE 22.06")]}

    site_data = build_site_data(document, {"maker-example-eu": "Example EU website"})

    assert len(site_data["evidence"]) == 1
    first, second = site_data["helmets"]
    assert first["certs"] == [["ece_22_06", [0]]]
    assert second["weight"] == [["1400", [0]]]
    assert first["type"] == ["full-face", [0]]
    assert site_data["evidence"][0][2] == "ECE 22.06"
    assert site_data["evidence"][0][6] == "a" * 12


def test_site_data_lists_every_standard_and_names_sources():
    document = {"generated_on": "2026-11-28", "helmets": [_helmet("one", "ECE 22.06")]}

    site_data = build_site_data(document, {"maker-example-eu": "Example EU website"})

    assert [standard["id"] for standard in site_data["standards"]] == [cert.id for cert in CERTIFICATIONS]
    assert site_data["sources"] == {"maker-example-eu": {"name": "Example EU website", "host": "example.com"}}
    assert site_data["helmets"][0]["names"] == ["Old name"]


def test_official_link_prefers_the_makers_own_product_page():
    helmet = _helmet("one", "ECE 22.06")
    helmet["product_urls"] = ["http://example.com", "https://example.com/helmets/one"]

    assert official_link(helmet) == {"url": "https://example.com/helmets/one", "kind": "product"}


def test_official_link_falls_back_to_the_deepest_listed_site_link():
    helmet = _helmet("one", "ECE 22.06")
    for entry in [*helmet["certifications"], helmet["helmet_type"], *helmet["specs"]["weight_grams"]]:
        for evidence in entry["evidence"]:
            evidence["source_id"] = "sharp"
    helmet["product_urls"] = ["http://example.com", "http://example.com/en/helmets/"]

    assert official_link(helmet) == {"url": "http://example.com/en/helmets/", "kind": "site"}
