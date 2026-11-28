from datetime import timedelta

from conftest import FIXED_FETCH_TIME


def test_identical_bodies_share_one_object(snapshot_store):
    first = snapshot_store.save("https://a.test/", "s", b"same", "text/html", FIXED_FETCH_TIME)
    second = snapshot_store.save(
        "https://a.test/", "s", b"same", "text/html", FIXED_FETCH_TIME + timedelta(days=7)
    )
    assert first.sha256 == second.sha256
    assert len(list(snapshot_store.objects_directory.rglob("*.gz"))) == 1


def test_latest_returns_most_recent_fetch(snapshot_store):
    snapshot_store.save("https://a.test/", "s", b"old", "text/html", FIXED_FETCH_TIME)
    snapshot_store.save("https://a.test/", "s", b"new", "text/html", FIXED_FETCH_TIME + timedelta(days=1))
    latest = snapshot_store.latest("https://a.test/")
    assert snapshot_store.read_body(latest) == b"new"


def test_record_unchanged_refreshes_date_without_new_object(snapshot_store):
    original = snapshot_store.save("https://a.test/", "s", b"body", "text/html", FIXED_FETCH_TIME)
    later = FIXED_FETCH_TIME + timedelta(days=7)
    refreshed = snapshot_store.record_unchanged(original, later)
    assert refreshed.sha256 == original.sha256
    assert snapshot_store.latest("https://a.test/").fetched_at == later


def test_latest_is_none_for_unknown_url(snapshot_store):
    assert snapshot_store.latest("https://never.test/") is None
