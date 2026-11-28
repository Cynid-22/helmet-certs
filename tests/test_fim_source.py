import pytest

from helmet_scraper.claims import ClaimField
from helmet_scraper.sources.base import check_snippets
from helmet_scraper.sources.fim import FIM_LISTS, EmptyFimListing, FimSource

from conftest import FIXED_FETCH_TIME, no_network

FRHPHE_01 = FIM_LISTS[0]


@pytest.fixture
def fim_snapshot(snapshot_store, fim_listing_html):
    return snapshot_store.save(
        url=FRHPHE_01.url,
        source_id="fim",
        body=fim_listing_html.encode(),
        content_type="text/html",
        fetched_at=FIXED_FETCH_TIME,
    )


def test_targets_cover_all_three_lists():
    targets = FimSource().discover(no_network)
    assert [target.url for target in targets] == [fim_list.url for fim_list in FIM_LISTS]
    assert all(target.render and target.wait_for_selector for target in targets)


def test_extracts_every_listed_helmet(fim_snapshot, fim_listing_html):
    claims = FimSource().extract(fim_snapshot, fim_listing_html)
    fim_certified = {
        (claim.brand, claim.model)
        for claim in claims
        if claim.field == ClaimField.CERTIFICATION and claim.value == "fim_frhphe_01"
    }
    assert fim_certified == {
        ("ACME HELMETS", "RACER ONE"),
        ("ACME HELMETS", "RACER TWO (Version ECE 22-06)"),
        ("ZETA", "Z-1 FIM RACING #1"),
    }


def test_ece_version_in_model_name_is_only_a_version_label(fim_snapshot, fim_listing_html):
    claims = FimSource().extract(fim_snapshot, fim_listing_html)
    certifications = {claim.value for claim in claims if claim.field == ClaimField.CERTIFICATION}
    assert certifications == {"fim_frhphe_01"}


def test_pipe_separated_names_become_alternate_names(fim_snapshot, fim_listing_html):
    claims = FimSource().extract(fim_snapshot, fim_listing_html)
    alternate_names = {claim.value for claim in claims if claim.field == ClaimField.ALTERNATE_NAME}
    assert alternate_names == {"Z-1 EVO", "Z-1 LITE"}


def test_claims_carry_evidence_from_snapshot(fim_snapshot, fim_listing_html):
    claims = FimSource().extract(fim_snapshot, fim_listing_html)
    assert all(claim.snapshot_sha256 == fim_snapshot.sha256 for claim in claims)
    assert all(claim.verified_at == FIXED_FETCH_TIME.date() for claim in claims)
    helmet_type_claim = next(claim for claim in claims if claim.field == ClaimField.HELMET_TYPE)
    assert helmet_type_claim.value == "full-face"
    assert helmet_type_claim.snippet == "Homologated Helmets FRHPhe-01 - 2018 - Circuit Racing"


def test_all_snippets_are_found_in_page(fim_snapshot, fim_listing_html):
    claims = FimSource().extract(fim_snapshot, fim_listing_html)
    assert check_snippets(claims, fim_listing_html).rejected == []


def test_snippet_check_ignores_script_text(fim_snapshot, fim_listing_html):
    [claim] = FimSource().extract(fim_snapshot, fim_listing_html)[:1]
    fake = claim.model_copy(update={"snippet": "ACME Phantom Model"})
    assert check_snippets([fake], fim_listing_html).rejected == [fake]


def test_empty_listing_raises_instead_of_returning_nothing(fim_snapshot):
    with pytest.raises(EmptyFimListing):
        FimSource().extract(fim_snapshot, "<html><body><h1>Homologated Helmets</h1></body></html>")
