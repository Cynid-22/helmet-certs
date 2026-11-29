import json
from datetime import date

from helmet_scraper.build import build
from helmet_scraper.changes import compare_helmets
from helmet_scraper.claims import read_claims, write_claims
from helmet_scraper.fetching import FetchTarget
from helmet_scraper.pipeline import (
    claims_path,
    extract_source,
    load_discovered_targets,
    save_discovered_targets,
)
from helmet_scraper.sources.fim import FIM_LISTS, FimSource

from conftest import FIXED_FETCH_TIME, make_claim, no_network


def discover_fim(project_paths):
    save_discovered_targets(project_paths, "fim", FimSource().discover(no_network))


def save_all_fim_pages(store, html):
    for fim_list in FIM_LISTS:
        store.save(fim_list.url, "fim", html.encode(), "text/html", FIXED_FETCH_TIME)


def test_discovered_targets_round_trip(project_paths):
    targets = [FetchTarget("https://a.test/", "s", source_last_modified=FIXED_FETCH_TIME, min_interval_seconds=10)]
    save_discovered_targets(project_paths, "s", targets)
    assert load_discovered_targets(project_paths, "s") == targets


def test_extract_requires_discovery(snapshot_store, project_paths):
    report = extract_source(FimSource(), snapshot_store, project_paths)
    assert not report.written and report.errors


def test_extract_writes_claims_when_all_pages_parse(snapshot_store, project_paths, fim_listing_html):
    discover_fim(project_paths)
    save_all_fim_pages(snapshot_store, fim_listing_html)
    report = extract_source(FimSource(), snapshot_store, project_paths)
    assert report.written and not report.errors
    assert len(read_claims(claims_path(project_paths, "fim"))) == report.claim_count


def test_extract_carries_forward_claims_of_failed_page_but_refuses_too_many_failures(
    snapshot_store, project_paths, fim_listing_html
):
    previous = [make_claim(source_id="fim", source_url=FIM_LISTS[2].url)]
    write_claims(claims_path(project_paths, "fim"), previous)
    discover_fim(project_paths)
    snapshot_store.save(FIM_LISTS[0].url, "fim", fim_listing_html.encode(), "text/html", FIXED_FETCH_TIME)
    report = extract_source(FimSource(), snapshot_store, project_paths)
    assert report.carried_forward_claims == 1
    assert not report.written
    assert read_claims(claims_path(project_paths, "fim")) == previous


def test_extract_refuses_sharp_drop_in_claims(snapshot_store, project_paths, fim_listing_html):
    many_previous = [make_claim(source_id="fim", model=f"Model {index}") for index in range(100)]
    write_claims(claims_path(project_paths, "fim"), many_previous)
    discover_fim(project_paths)
    save_all_fim_pages(snapshot_store, fim_listing_html)
    report = extract_source(FimSource(), snapshot_store, project_paths)
    assert not report.written
    assert any("dropped" in error for error in report.errors)


def test_build_writes_helmets_and_flags_removals(project_paths):
    write_claims(claims_path(project_paths, "test"), [make_claim(), make_claim(model="Racer Two")])
    first = build(project_paths, date(2026, 11, 1))
    assert first.is_initial_build and first.helmet_count == 2

    write_claims(claims_path(project_paths, "test"), [make_claim()])
    second = build(project_paths, date(2026, 11, 8))
    assert second.change_set.removed == ["acme-racer-two"]
    assert second.change_set.needs_review
    changelog = project_paths.changelog.read_text(encoding="utf-8")
    assert changelog.index("2026-11-08") < changelog.index("2026-11-01")

    helmets = json.loads(project_paths.helmets_json.read_text(encoding="utf-8"))["helmets"]
    assert [helmet["id"] for helmet in helmets] == ["acme-racer-one"]


def test_compare_detects_certification_and_rating_changes():
    before = [{"id": "x", "certifications": [{"id": "ece_22_05"}], "ratings": [{"id": "sharp", "score": "3"}], "helmet_type": None}]
    after = [{"id": "x", "certifications": [{"id": "ece_22_06"}], "ratings": [{"id": "sharp", "score": "4"}], "helmet_type": None}]
    [change] = compare_helmets(before, after).changed
    assert change.added_certifications == ["ece_22_06", "sharp:4"]
    assert change.removed_certifications == ["ece_22_05", "sharp:3"]


def test_same_long_quote_on_many_pages_is_flagged_as_possible_boilerplate():
    from helmet_scraper.pipeline import find_repeated_evidence

    notice = "Helmets sold and shipped in to the U.S. require DOT certification (FMVSS No. 218)."
    claims = [make_claim(model=f"Model {index}", value="dot", snippet=notice) for index in range(6)]
    claims.append(make_claim(model="Other", value="dot", snippet="Meets DOT FMVSS 218 and passes every test we run."))
    [finding] = find_repeated_evidence(claims)
    assert "dot on 6 of 7 pages" in finding


def test_varied_or_short_quotes_are_not_flagged():
    from helmet_scraper.pipeline import find_repeated_evidence

    varied = [make_claim(model=f"M{index}", value="dot", snippet=f"Model {index} meets DOT FMVSS 218 certification today") for index in range(8)]
    logo = [make_claim(model=f"L{index}", value="dot", snippet="Snell DOT Logo") for index in range(8)]
    assert find_repeated_evidence(varied + logo) == []


def test_a_new_model_whose_only_certification_is_site_text_is_dropped(snapshot_store, project_paths):
    from helmet_scraper.claims import ClaimField

    notice = "All our helmets are BIS certified to IS 4151 and DOT certified for your safety."
    urls = [f"https://acme.test/model-{index}" for index in range(6)]

    class RepeatingSource:
        source_id = "research"
        drops_repeated_evidence = True

        def keeps_uncertified_page(self, url):
            return url == urls[0]

        def extract(self, snapshot, html):
            model = snapshot.url.rsplit("/", 1)[1]
            common = dict(source_id="maker-acme", model=model, source_url=snapshot.url, snapshot_sha256=snapshot.sha256)
            return [
                make_claim(**common, value="dot", snippet=notice),
                make_claim(**common, field=ClaimField.WEIGHT_GRAMS, value="1400", snippet="Weight 1400 g"),
            ]

    save_discovered_targets(project_paths, "research", [FetchTarget(url, "research") for url in urls])
    for url in urls:
        snapshot_store.save(url, "research", f"<p>{notice}</p><p>Weight 1400 g</p>".encode(), "text/html", FIXED_FETCH_TIME)
    report = extract_source(RepeatingSource(), snapshot_store, project_paths)
    kept = read_claims(claims_path(project_paths, "research"))
    assert {(claim.model, claim.field) for claim in kept} == {("model-0", ClaimField.WEIGHT_GRAMS)}
    assert any(reason.startswith("new model") for _, reason in report.rejected_claims)
