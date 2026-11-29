import json

import pytest

from helmet_scraper.claims import ClaimField
from helmet_scraper.research import add_findings
from helmet_scraper.sources.base import NotAHelmetPage, check_snippets
from helmet_scraper.sources.research import ResearchSource, leads_path, load_leads, research_sites_path

from conftest import save_snapshot

PAGE_URL = "https://www.acmehelmets.example/en/racer-one"
PAGE_HTML = """<html><head><title>Racer One | ACME</title></head><body>
<nav>Also see the Racer Two, ECE 22.05, 990 g</nav>
<h1>ACME Racer One full face helmet</h1>
<main><p>Homologated ECE 22.06 and DOT.</p>
<table><tr><td>Weight</td><td>1.45 kg</td></tr><tr><td>Shell</td><td>Carbon fibre</td></tr></table>
<p>Double D ring strap. Pinlock 70 ready visor.</p></main>
<footer>MIPS is a trademark</footer></body></html>"""


def write_findings(tmp_path, payload) -> object:
    path = tmp_path / "findings.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


@pytest.fixture
def research_project(project_paths):
    project_paths.manufacturers_config.parent.mkdir(parents=True, exist_ok=True)
    project_paths.manufacturers_config.write_text("[]", encoding="utf-8")
    research_sites_path(project_paths).write_text(
        json.dumps([{"id": "acme-eu", "brand": "ACME", "market": "EU", "domains": ["acmehelmets.example"]}]),
        encoding="utf-8",
    )
    return project_paths


def add_lead(project_paths, tmp_path, **lead):
    finding = {"url": PAGE_URL, "brand": "ACME", "model": "Racer One"} | lead
    return add_findings(project_paths, [write_findings(tmp_path, {"leads": [finding]})])


def test_values_found_on_the_page_become_claims(research_project, tmp_path, snapshot_store):
    add_lead(
        research_project, tmp_path,
        certifications=["ece_22_06", "dot"], weight_grams=1450, shell_material="carbon",
        retention="double-d", helmet_type="full-face", features=["pinlock_ready"],
    )
    source = ResearchSource(research_project)
    claims = source.extract(save_snapshot(snapshot_store, PAGE_URL, source.source_id, PAGE_HTML), PAGE_HTML)
    found = {(claim.field, claim.value) for claim in claims}
    assert {
        (ClaimField.CERTIFICATION, "ece_22_06"),
        (ClaimField.CERTIFICATION, "dot"),
        (ClaimField.WEIGHT_GRAMS, "1450"),
        (ClaimField.SHELL_MATERIAL, "carbon"),
        (ClaimField.RETENTION, "double-d"),
        (ClaimField.HELMET_TYPE, "full-face"),
        (ClaimField.FEATURE, "pinlock_ready"),
        (ClaimField.PRODUCT_URL, PAGE_URL),
    } == found
    assert {claim.source_id for claim in claims} == {"maker-acme-eu"}
    assert {claim.region for claim in claims} == {"EU"}
    assert check_snippets(claims, PAGE_HTML).rejected == []
    assert source.unverified == []


def test_values_only_in_navigation_or_footer_are_not_accepted(research_project, tmp_path, snapshot_store):
    add_lead(research_project, tmp_path, certifications=["ece_22_05", "ece_22_06"], weight_grams=990, features=["mips"])
    source = ResearchSource(research_project)
    claims = source.extract(save_snapshot(snapshot_store, PAGE_URL, source.source_id, PAGE_HTML), PAGE_HTML)
    found = {(claim.field, claim.value) for claim in claims}
    assert (ClaimField.CERTIFICATION, "ece_22_06") in found
    assert not found & {(ClaimField.CERTIFICATION, "ece_22_05"), (ClaimField.WEIGHT_GRAMS, "990"), (ClaimField.FEATURE, "mips")}
    assert len(source.unverified) == 3


def test_a_lead_with_only_a_url_is_read_by_the_scraper(research_project, tmp_path, snapshot_store):
    add_lead(research_project, tmp_path)
    source = ResearchSource(research_project)
    claims = source.extract(save_snapshot(snapshot_store, PAGE_URL, source.source_id, PAGE_HTML), PAGE_HTML)
    assert {(claim.field, claim.value) for claim in claims} >= {
        (ClaimField.CERTIFICATION, "ece_22_06"),
        (ClaimField.CERTIFICATION, "dot"),
        (ClaimField.WEIGHT_GRAMS, "1450"),
        (ClaimField.SHELL_MATERIAL, "carbon"),
        (ClaimField.HELMET_TYPE, "full-face"),
    }
    assert check_snippets(claims, PAGE_HTML).rejected == []


def test_a_new_helmet_needs_a_certification_on_its_page(research_project, tmp_path, snapshot_store):
    html = PAGE_HTML.replace("Homologated ECE 22.06 and DOT.", "")
    add_lead(research_project, tmp_path)
    source = ResearchSource(research_project)
    with pytest.raises(NotAHelmetPage):
        source.extract(save_snapshot(snapshot_store, PAGE_URL, source.source_id, html), html)


def test_page_must_name_the_model(research_project, tmp_path, snapshot_store):
    add_lead(research_project, tmp_path, model="Racer Two", certifications=["ece_22_06"])
    source = ResearchSource(research_project)
    with pytest.raises(NotAHelmetPage):
        source.extract(save_snapshot(snapshot_store, PAGE_URL, source.source_id, PAGE_HTML), PAGE_HTML)
    assert "does not name Racer Two" in source.unverified[0]


def test_a_colour_name_only_in_the_browser_title_is_not_a_model(research_project, tmp_path, snapshot_store):
    html = PAGE_HTML.replace("<title>Racer One | ACME</title>", "<title>Racer One Storm Blue | ACME</title>")
    add_lead(research_project, tmp_path, model="Storm Blue", certifications=["ece_22_06"])
    source = ResearchSource(research_project)
    with pytest.raises(NotAHelmetPage):
        source.extract(save_snapshot(snapshot_store, PAGE_URL, source.source_id, html), html)


def test_findings_on_other_hosts_and_racing_marks_are_rejected(research_project, tmp_path):
    report = add_findings(research_project, [write_findings(tmp_path, {"leads": [
        {"url": "https://shop.example/acme-racer-one", "brand": "ACME", "model": "Racer One", "certifications": ["dot"]},
        {"url": PAGE_URL, "brand": "ACME", "model": "Racer One", "certifications": ["fim_frhphe_02", "ece_22_06"],
         "shell_material": "unobtainium"},
    ]})])
    assert report.leads_added == 1
    assert len(report.rejected) == 3
    assert load_leads(research_project)[0].values == {ClaimField.CERTIFICATION: ["ece_22_06"]}


def test_proposed_sites_are_added_only_when_the_domain_names_the_brand(research_project, tmp_path):
    report = add_findings(research_project, [write_findings(tmp_path, {
        "sites": [
            {"brand": "Kestrel", "market": "ID", "domains": ["www.kestrelhelmets.example"]},
            {"brand": "Orbit", "market": "BR", "domains": ["motoshop.example"]},
        ],
        "leads": [{"url": "https://kestrelhelmets.example/k1", "brand": "Kestrel", "model": "K1", "certifications": ["sni_1811"]}],
    })])
    assert report.sites_added == ["Kestrel ID: kestrelhelmets.example"]
    assert report.sites_to_review == ["Orbit BR: motoshop.example"]
    assert [lead.site for lead in load_leads(research_project)] == ["kestrel-id"]
    assert leads_path(research_project).exists()


def test_a_certification_sentence_repeated_across_a_site_is_dropped():
    from datetime import date

    from helmet_scraper.claims import Claim, EvidenceLabel
    from helmet_scraper.pipeline import repeated_certification_snippets

    boilerplate = "Here are some of the key safety standards to consider: DOT (Department of Transportation)"

    def claim(model, snippet):
        return Claim(
            source_id="maker-acme-in", brand="ACME", model=model, field=ClaimField.CERTIFICATION, value="dot",
            source_url=f"https://acme.example/{model}", snapshot_sha256="a" * 64, snippet=snippet,
            verified_at=date(2026, 11, 28), label=EvidenceLabel.MANUFACTURER_CLAIMED,
        )

    claims = [claim(f"M{index}", boilerplate) for index in range(5)] + [claim("Z", "Certificate: ISI and DOT certified")]
    repeated = repeated_certification_snippets(claims)
    assert repeated == {("maker-acme-in", "dot", boilerplate)}


@pytest.mark.parametrize(
    ("model", "heading", "named"),
    [
        ("VFX-WR", "VFX-WR 06", False),
        ("RPHA 1", "RPHA 1N Solid", False),
        ("Stream", "FF808 Stream II", False),
        ("Racer One", "ACME Racer One full face helmet", True),
        ("Fox3", "jpx fox3 motif helm full face", True),
        ("Pista GP RR", "PISTA GPRR Carbon", True),
        ("A368", "A368 素色", True),
        ("Primo Strada 3", "Strada 3 Primo", True),
    ],
)
def test_the_heading_must_name_this_model_and_not_a_later_version(model, heading, named):
    from helmet_scraper.sources.research import names_model

    assert names_model(model, heading) is named


def _stored_helmet(helmet_id, model, region, weight=None, maker=False):
    evidence = [{"source_id": "maker-acme-eu" if maker else "sharp", "source_url": "https://acme.example/x", "snippet": "x",
                 "detail": None, "context": None, "verified_at": "2026-11-28", "label": "manufacturer-claimed",
                 "snapshot_sha256": "a" * 64}]
    return {
        "id": helmet_id, "brand": "ACME", "model": model, "region": region, "native_names": [], "alternate_names": [],
        "helmet_type": None, "ratings": [], "features": [], "product_urls": [], "equivalents": [], "conflicts": [],
        "certifications": [{"id": "ece_22_06", "name": "ECE 22.06", "kind": "regulatory", "evidence": evidence}],
        "specs": {"weight_grams": [{"value": weight, "evidence": evidence}] if weight else [], "shell_material": [],
                  "retention": [], "sizes": []},
        "last_verified": "2026-11-28",
    }


def test_targets_are_matched_by_name_and_report_missing_fields(research_project, tmp_path):
    from helmet_scraper.research import Target, match_targets, write_target_tasks

    research_project.helmets_json.parent.mkdir(parents=True, exist_ok=True)
    research_project.helmets_json.write_text(json.dumps({"helmets": [
        _stored_helmet("acme-racer-one-eu", "Racer One", "EU", weight="1450", maker=True),
        _stored_helmet("acme-racer-one-us", "RACER-ONE", "US"),
        _stored_helmet("acme-tourer-eu", "Tourer", "EU"),
    ]}), encoding="utf-8")
    matched = match_targets(research_project, [Target(brand="ACME", model="Racer One"), Target(brand="ACME", model="Glider")])
    assert [helmet["id"] for helmet in matched[0][1]] == ["acme-racer-one-eu", "acme-racer-one-us"]
    assert matched[1][1] == []

    targets_file = tmp_path / "targets.json"
    targets_file.write_text(json.dumps([{"brand": "ACME", "model": "Racer One"}]), encoding="utf-8")
    written, stats = write_target_tasks(research_project, targets_file, tmp_path / "top", per_task=5)
    rows = json.loads(written[0].read_text(encoding="utf-8"))["targets"][0]["rows_in_database"]
    assert rows[1]["missing"] == ["weight_grams", "shell_material", "retention", "helmet_type", "official_page"]
    assert stats == {"targets": 1, "not_in_database": 0, "rows": 2, "rows_complete": 0}


def test_disputes_in_findings_are_collected(research_project, tmp_path):
    dispute = {"helmet_id": "acme-racer-one-eu", "field": "weight_grams", "database_value": "1950", "page_value": "1450"}
    report = add_findings(research_project, [write_findings(tmp_path, {"leads": [], "disputes": [dispute]})])
    assert report.disputes == [dispute | {"findings_file": "findings.json"}]


def test_helmet_type_can_come_from_the_breadcrumb_trail(research_project, tmp_path, snapshot_store):
    html = PAGE_HTML.replace("<h1>ACME Racer One full face helmet</h1>", '<nav class="breadcrumbs">Helmets / Modular / Racer One</nav><h1>ACME Racer One</h1>')
    add_lead(research_project, tmp_path)
    source = ResearchSource(research_project)
    claims = source.extract(save_snapshot(snapshot_store, PAGE_URL, source.source_id, html), html)
    assert (ClaimField.HELMET_TYPE, "modular") in {(claim.field, claim.value) for claim in claims}
    assert check_snippets(claims, html).rejected == []


def test_a_quote_matches_the_page_even_when_spacing_differs():
    from helmet_scraper.sources.research import find_evidence

    prose = "Specifications WEIGHT 1700 (±50 g) MATERIAL KPA"
    assert find_evidence(ClaimField.WEIGHT_GRAMS, "1700", prose, "", "WEIGHT1700 (±50 g)") == "WEIGHT 1700 (±50 g)"
    assert find_evidence(ClaimField.WEIGHT_GRAMS, "1800", prose, "", "WEIGHT1800 (±50 g)") is None


@pytest.mark.parametrize(
    ("snippet", "detail"),
    [
        ("1533g +/- 50g (Size M)", "size M"),
        ("Size MD - 1230g", "size MD"),
        ("Weight: 1,450 g", "size not stated"),
        ("XS-M 1300 g, L-XXL 1400 g (size S) (size L)", "size not stated"),
    ],
)
def test_a_weight_records_the_size_when_the_page_names_one(snippet, detail):
    from helmet_scraper.sources.research import size_detail

    assert size_detail(snippet) == detail


def test_a_fim_racing_label_on_the_stored_name_does_not_block_the_page(research_project, tmp_path, snapshot_store):
    add_lead(research_project, tmp_path, model="Racer One FIM Racing #2")
    source = ResearchSource(research_project)
    claims = source.extract(save_snapshot(snapshot_store, PAGE_URL, source.source_id, PAGE_HTML), PAGE_HTML)
    assert {claim.model for claim in claims} == {"Racer One FIM Racing #2"}


def test_an_agent_weight_is_found_without_a_weight_label():
    from helmet_scraper.sources.research import find_evidence

    prose = "Pure Racing Helmet AIM+ ca. 1.450g 5 Years Warranty. At just 1350 grams, the X.RALLY leads."
    assert "1.450g" in find_evidence(ClaimField.WEIGHT_GRAMS, "1450", prose, "", None)
    assert "1350 grams" in find_evidence(ClaimField.WEIGHT_GRAMS, "1350", prose, "", None)
    assert find_evidence(ClaimField.WEIGHT_GRAMS, "1500", prose, "", None) is None


def test_the_page_scan_still_needs_a_weight_label():
    from helmet_scraper.sources.research import scanned_values

    assert ClaimField.WEIGHT_GRAMS not in scanned_values("Pure Racing Helmet AIM+ ca. 1.450g 5 Years Warranty", "")


def _write_helmets(project_paths, helmets):
    project_paths.helmets_json.parent.mkdir(parents=True, exist_ok=True)
    project_paths.helmets_json.write_text(json.dumps({"helmets": helmets}), encoding="utf-8")


def test_quote_tasks_list_official_pages_with_unread_fields_and_skip_attempted_rows(research_project, tmp_path):
    from helmet_scraper.research import AttemptLedger, write_tasks

    _write_helmets(research_project, [
        _stored_helmet("acme-racer-one-eu", "Racer One", "EU", weight="1450", maker=True),
        _stored_helmet("acme-tourer-eu", "Tourer", "EU", maker=True),
        _stored_helmet("acme-glider-eu", "Glider", "EU"),
    ])
    ledger = AttemptLedger(tmp_path / "attempted.json", helmets={"acme-tourer-eu"})
    written = write_tasks(research_project, "quotes", tmp_path / "quotes", ledger)
    rows = json.loads(written[0].read_text(encoding="utf-8"))["helmets"]
    assert [row["helmet_id"] for row in rows] == ["acme-racer-one-eu"]
    assert rows[0]["pages"] == ["https://acme.example/x"]
    assert rows[0]["missing"] == ["shell_material", "retention", "helmet_type"]
    assert AttemptLedger.load(tmp_path / "attempted.json").helmets == {"acme-racer-one-eu", "acme-tourer-eu"}
    assert write_tasks(research_project, "quotes", tmp_path / "quotes", ledger) == []


def test_weight_tasks_list_racing_and_snell_helmets_without_a_weight(research_project, tmp_path):
    from helmet_scraper.research import AttemptLedger, write_tasks

    fim = _stored_helmet("acme-gp-1", "GP 1", None)
    fim["certifications"] = [{"id": "fim_frhphe_02", "name": "FIM", "kind": "racing", "evidence": []}]
    weighed = _stored_helmet("acme-gp-2", "GP 2", None, weight="1300")
    weighed["certifications"] = fim["certifications"]
    _write_helmets(research_project, [fim, weighed, _stored_helmet("acme-street-eu", "Street", "EU")])
    written = write_tasks(research_project, "weights", tmp_path / "weights", AttemptLedger(tmp_path / "attempted.json"))
    assert [row["helmet_id"] for row in json.loads(written[0].read_text(encoding="utf-8"))["helmets"]] == ["acme-gp-1"]


def test_catalog_tasks_list_the_models_already_stored_for_each_site(research_project, tmp_path):
    from helmet_scraper.research import AttemptLedger, write_tasks

    _write_helmets(research_project, [
        _stored_helmet("acme-racer-one-eu", "Racer One", "EU"),
        _stored_helmet("acme-gp-1", "GP 1", None),
        _stored_helmet("acme-tourer-us", "Tourer", "US"),
    ])
    ledger = AttemptLedger(tmp_path / "attempted.json")
    written = write_tasks(research_project, "catalog", tmp_path / "catalog", ledger)
    site = json.loads(written[0].read_text(encoding="utf-8"))["sites"][0]
    assert site["site_id"] == "acme-eu"
    assert site["models_in_database"] == ["GP 1", "Racer One"]
    assert ledger.sites == {"acme-eu"}


def test_discover_tasks_name_the_brands_already_covered(research_project, tmp_path):
    from helmet_scraper.research import AttemptLedger, write_tasks

    _write_helmets(research_project, [
        _stored_helmet("acme-racer-one-eu", "Racer One", "EU"),
        {**_stored_helmet("orbit-o1-eu", "O1", "EU"), "brand": "Orbit"},
    ])
    groups = tmp_path / "groups.json"
    groups.write_text(json.dumps([{"id": "tr", "region": "Turkey", "markets": "TR"}]), encoding="utf-8")
    ledger = AttemptLedger(tmp_path / "attempted.json")
    first = write_tasks(research_project, "discover", tmp_path / "discover", ledger, groups_file=groups)
    second = write_tasks(research_project, "discover", tmp_path / "discover", ledger, groups_file=groups)
    task = json.loads(first[0].read_text(encoding="utf-8"))
    assert task["groups"][0]["id"] == "tr"
    assert task["brands_with_official_site"] == ["ACME"]
    assert task["brands_in_database_without_official_site"] == ["Orbit"]
    assert [path.name for path in [*first, *second]] == ["discover-001.json", "discover-002.json"]
    assert not ledger.path.exists()


def _pdf_with_lines(lines: list[str]) -> bytes:
    text = "BT /F1 12 Tf 72 720 Td 14 TL " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text.encode("latin-1")),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    body = b"%PDF-1.4\n"
    offsets = []
    for number, content in enumerate(objects, start=1):
        offsets.append(len(body))
        body += b"%d 0 obj\n%s\nendobj\n" % (number, content)
    xref = len(body)
    body += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    body += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return body + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)


def test_a_pdf_spec_sheet_on_the_brand_site_is_read_like_a_page(research_project, tmp_path, snapshot_store):
    from datetime import datetime, timezone

    pdf_url = "https://www.acmehelmets.example/docs/racer-one.pdf"
    body = _pdf_with_lines(["ACME Racer One", "Technical data sheet", "Full face helmet", "Homologation: ECE 22.06", "Weight: 1450 g"])
    snapshot = snapshot_store.save(
        url=pdf_url, source_id="research", body=body, content_type="application/pdf", fetched_at=datetime.now(timezone.utc)
    )
    add_lead(research_project, tmp_path, url=pdf_url)
    html = snapshot_store.read_text(snapshot)
    claims = ResearchSource(research_project).extract(snapshot, html)
    found = {(claim.field, claim.value) for claim in claims}
    assert {(ClaimField.CERTIFICATION, "ece_22_06"), (ClaimField.WEIGHT_GRAMS, "1450"), (ClaimField.HELMET_TYPE, "full-face")} <= found
    assert check_snippets(claims, html).rejected == []
    assert {claim.snapshot_sha256 for claim in claims} == {snapshot.sha256}


def test_an_unreadable_pdf_gives_an_empty_page():
    from helmet_scraper.pdf_text import pdf_as_html

    assert pdf_as_html(b"%PDF-1.4 truncated") == "<html><body></body></html>"


@pytest.mark.parametrize(
    ("model", "heading", "named"),
    [
        ("GT-AIR 3", "Shoei GT-Air3 III (3) Solid Black Gloss Helmet", True),
        ("J-CRUISE II", "Shoei J-Cruise II (2) Open Face Helmet Black Gloss", True),
        ("NEOTEC I", "Shoei Neotec I (1) Motorcycle Sport Touring Helmet", True),
        ("Formula 1 Classic", "Capacete Fórmula 1 Classic Preto Fosco", True),
        ("GT-AIR", "Shoei GT-Air 3 Helmet", False),
        ("GT-AIR 2", "Shoei GT-Air 2 III Helmet", False),
    ],
)
def test_a_heading_that_repeats_the_version_or_adds_accents_still_names_the_model(model, heading, named):
    from helmet_scraper.sources.research import names_model

    assert names_model(model, heading) is named


def test_a_hyphenated_pin_lock_is_pinlock_ready():
    from helmet_scraper import attributes

    assert [match.value for match in attributes.features("Pin-lock: Max Vision system.")] == ["pinlock_ready"]
