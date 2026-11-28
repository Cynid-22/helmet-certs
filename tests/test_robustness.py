import os
import re

import pytest

from helmet_scraper import cli
from helmet_scraper.fetching import FetchTarget
from helmet_scraper.fileio import write_text_atomic
from helmet_scraper.pipeline import fetch_source
from helmet_scraper.snapshots import SnapshotStore
from helmet_scraper.sources.manufacturer import ManufacturerSite, ManufacturerSource, limit_urls_per_group

from conftest import FIXED_FETCH_TIME

TIMESTAMP_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} ")


def test_every_log_line_starts_with_date_and_time(capsys):
    cli._log("first line\nsecond line")
    cli._print_limited("ERROR", ["one", "two"])
    cli._print_progress("sharp", 10, 591)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 5
    assert all(TIMESTAMP_PREFIX.match(line) for line in lines)
    assert lines[0].endswith("first line")


class FakeSource:
    source_id = "fake"

    def discover(self, fetch_text):
        return [FetchTarget(f"https://fake.test/{index}", "fake") for index in range(5)]


class FakeFetcher:
    def __init__(self):
        self.fetched = []

    def fetch_text(self, target):
        raise AssertionError("not used")

    def fetch(self, target):
        self.fetched.append(target.url)


def test_fetch_source_stops_between_pages_when_asked(project_paths):
    fetcher = FakeFetcher()
    report = fetch_source(FakeSource(), fetcher, project_paths, should_stop=lambda: len(fetcher.fetched) >= 2)
    assert report.stopped and report.fetched == 2 and len(fetcher.fetched) == 2


def test_fetch_source_runs_to_the_end_without_a_stop_request(project_paths):
    report = fetch_source(FakeSource(), FakeFetcher(), project_paths)
    assert not report.stopped and report.fetched == 5


def test_fetch_source_skips_already_saved_pages_when_asked(project_paths):
    fetcher = FakeFetcher()
    saved_urls = {"https://fake.test/0", "https://fake.test/3"}
    report = fetch_source(FakeSource(), fetcher, project_paths, is_already_saved=saved_urls.__contains__)
    assert report.already_saved == 2 and report.fetched == 3
    assert fetcher.fetched == ["https://fake.test/1", "https://fake.test/2", "https://fake.test/4"]


def test_missing_only_flag_reaches_fetch_source(monkeypatch, snapshot_store, project_paths):
    snapshot_store.save("https://fake.test/0", "fake", b"saved", "text/html", FIXED_FETCH_TIME)
    received = {}

    def recording_fetch(source, fetcher, paths, progress=None, should_stop=None, is_already_saved=None):
        received["checker"] = is_already_saved
        return type("Report", (), {"fetched": 0, "discovered": 0, "already_saved": 0, "errors": [], "stopped": False})()

    monkeypatch.setattr(cli, "fetch_source", recording_fetch)
    assert cli.run_fetch([FakeSource()], snapshot_store, project_paths)
    assert received["checker"] is None
    assert cli.run_fetch([FakeSource()], snapshot_store, project_paths, missing_only=True)
    assert received["checker"]("https://fake.test/0") and not received["checker"]("https://fake.test/1")


def test_atomic_write_replaces_content_and_leaves_no_temporary_files(tmp_path):
    target = tmp_path / "data" / "file.json"
    write_text_atomic(target, "old")
    write_text_atomic(target, "new\r\ncontent")
    assert target.read_bytes() == b"new\ncontent"
    assert [path.name for path in target.parent.iterdir()] == ["file.json"]


def test_atomic_write_keeps_old_file_if_the_swap_fails(tmp_path, monkeypatch):
    target = tmp_path / "file.json"
    write_text_atomic(target, "old")

    def fail(*_):
        raise OSError("disk went away")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        write_text_atomic(target, "new")
    assert target.read_text() == "old"
    assert [path.name for path in tmp_path.iterdir()] == ["file.json"]


def test_snapshot_index_survives_a_half_written_last_line(snapshot_store):
    snapshot_store.save("https://a.test/1", "s", b"one", "text/html", FIXED_FETCH_TIME)
    with snapshot_store.index_path.open("ab") as index_file:
        index_file.write(b'{"url": "https://a.test/2", "source_id": "s", "sha')

    reopened = SnapshotStore(snapshot_store.directory)
    assert reopened.latest("https://a.test/1") is not None
    assert reopened.latest("https://a.test/2") is None

    reopened.save("https://a.test/3", "s", b"three", "text/html", FIXED_FETCH_TIME)
    again = SnapshotStore(snapshot_store.directory)
    assert again.latest("https://a.test/3") is not None
    assert again.latest("https://a.test/1") is not None


def test_limit_urls_per_group_keeps_first_urls_and_unmatched_ones():
    urls = [
        "https://a.test/products/n100-6-red",
        "https://a.test/products/n100-6-blue",
        "https://a.test/products/n100-6-green",
        "https://a.test/products/n40-5-red",
        "https://a.test/about",
    ]
    kept = limit_urls_per_group(urls, re.compile(r"/products/([a-z]\d+-\d+)"), 2)
    assert kept == [
        "https://a.test/about",
        "https://a.test/products/n100-6-blue",
        "https://a.test/products/n100-6-green",
        "https://a.test/products/n40-5-red",
    ]


def test_discovery_applies_the_group_limit():
    sitemap = """<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://acme.example/products/n100-6-red</loc></url>
      <url><loc>https://acme.example/products/n100-6-blue</loc></url>
      <url><loc>https://acme.example/products/n40-5-red</loc></url>
    </urlset>"""
    site = ManufacturerSite(
        id="acme", brand="ACME", market="EU", sitemaps=["https://acme.example/sitemap.xml"],
        product_url_include=r"^https://acme\.example/products/.+$",
        url_group_pattern=r"/products/([a-z]\d+-\d+)", url_group_limit=1,
    )
    urls = [target.url for target in ManufacturerSource(site).discover(lambda target: sitemap)]
    assert urls == ["https://acme.example/products/n100-6-blue", "https://acme.example/products/n40-5-red"]


def test_ctrl_c_stops_all_sources_promptly(monkeypatch, snapshot_store, project_paths):
    import _thread
    import threading
    import time

    pages_done = []

    def endless_fetch(source, fetcher, paths, progress=None, should_stop=None, is_already_saved=None):
        for _ in range(400):
            if should_stop is not None and should_stop():
                return type("Report", (), {"fetched": len(pages_done), "discovered": 400, "errors": [], "stopped": True})()
            pages_done.append(source.source_id)
            time.sleep(0.05)
        return type("Report", (), {"fetched": 400, "discovered": 400, "errors": [], "stopped": False})()

    class Source:
        def __init__(self, source_id):
            self.source_id = source_id

    monkeypatch.setattr(cli, "fetch_source", endless_fetch)
    threading.Timer(0.3, _thread.interrupt_main).start()

    started = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        cli.run_fetch([Source("a"), Source("b"), Source("c")], snapshot_store, project_paths)
    assert time.monotonic() - started < 3
    assert len(pages_done) < 200


def test_sitemap_dates_without_timezone_are_treated_as_utc_and_comparable():
    from datetime import timezone

    from helmet_scraper.sources.base import parse_sitemap

    sitemap = """<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://a.test/1</loc><lastmod>2026-05-01</lastmod></url>
      <url><loc>https://a.test/2</loc><lastmod>2026-05-01T10:00:00</lastmod></url>
      <url><loc>https://a.test/3</loc><lastmod>2026-05-01T10:00:00Z</lastmod></url>
    </urlset>"""
    pages, _ = parse_sitemap(sitemap)
    assert all(page.last_modified.tzinfo is not None for page in pages)
    assert pages[0].last_modified.tzinfo == timezone.utc
    assert pages[0].last_modified < FIXED_FETCH_TIME


def test_fetch_skips_unchanged_page_when_sitemap_date_has_no_timezone(snapshot_store):
    from datetime import datetime

    from helmet_scraper.fetching import Fetcher

    snapshot_store.save("https://a.test/1", "s", b"body", "text/html", FIXED_FETCH_TIME)
    target = FetchTarget("https://a.test/1", "s", source_last_modified=datetime(2026, 5, 1).replace(tzinfo=FIXED_FETCH_TIME.tzinfo))
    with Fetcher(snapshot_store) as fetcher:
        refreshed = fetcher.fetch(target)
    assert refreshed.sha256 == snapshot_store.latest("https://a.test/1").sha256


def test_dropped_connection_is_retried_then_succeeds(snapshot_store, monkeypatch):
    import requests

    from helmet_scraper import fetching

    class Stub:
        def ensure_allowed(self, url):
            pass

        def wait_turn(self, url, interval=None):
            pass

    class Response:
        status_code = 200
        ok = True
        content = b"page"
        headers = {"Content-Type": "text/html"}

    calls = []

    def flaky_get(url, **kwargs):
        calls.append(url)
        if len(calls) < 3:
            raise requests.ConnectionError("Remote end closed connection")
        return Response()

    monkeypatch.setattr(fetching.time, "sleep", lambda seconds: None)
    with fetching.Fetcher(snapshot_store, Stub()) as fetcher:
        monkeypatch.setattr(fetcher.session, "get", flaky_get)
        snapshot = fetcher.fetch(FetchTarget("https://a.test/1", "s"))
    assert len(calls) == 3 and snapshot_store.read_body(snapshot) == b"page"


def test_connection_that_keeps_dropping_becomes_a_fetch_failure(snapshot_store, monkeypatch):
    import requests

    from helmet_scraper import fetching

    class Stub:
        def ensure_allowed(self, url):
            pass

        def wait_turn(self, url, interval=None):
            pass

    monkeypatch.setattr(fetching.time, "sleep", lambda seconds: None)
    with fetching.Fetcher(snapshot_store, Stub()) as fetcher:
        monkeypatch.setattr(fetcher.session, "get", lambda url, **kwargs: (_ for _ in ()).throw(requests.ConnectionError("x")))
        with pytest.raises(fetching.FetchFailed):
            fetcher.fetch(FetchTarget("https://a.test/1", "s"))
