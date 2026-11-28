import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from helmet_scraper.fetching import PolitenessPolicy
from helmet_scraper.snapshots import SnapshotStore

from conftest import FIXED_FETCH_TIME

THREADS = 8
SAVES_PER_THREAD = 25


def test_parallel_saves_keep_index_intact(snapshot_store):
    def save_many(thread_index: int) -> None:
        for page in range(SAVES_PER_THREAD):
            snapshot_store.save(
                f"https://site{thread_index}.test/{page}", f"s{thread_index}", f"body {thread_index} {page}".encode(),
                "text/html", FIXED_FETCH_TIME,
            )

    with ThreadPoolExecutor(max_workers=THREADS) as executor:
        list(executor.map(save_many, range(THREADS)))

    lines = snapshot_store.index_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == THREADS * SAVES_PER_THREAD
    assert all(json.loads(line)["url"] for line in lines)
    assert snapshot_store.latest("https://site3.test/7").source_id == "s3"


def test_latest_sees_entries_saved_after_first_lookup(snapshot_store):
    assert snapshot_store.latest("https://a.test/") is None
    snapshot_store.save("https://a.test/", "s", b"x", "text/html", FIXED_FETCH_TIME)
    assert snapshot_store.latest("https://a.test/") is not None


def test_new_store_reads_existing_index(snapshot_store):
    snapshot_store.save("https://a.test/", "s", b"x", "text/html", FIXED_FETCH_TIME)
    assert SnapshotStore(snapshot_store.directory).latest("https://a.test/").source_id == "s"


def test_same_host_requests_are_spaced_across_threads():
    interval = 0.2
    policy = PolitenessPolicy(min_interval_seconds=interval)
    start_times: list[float] = []
    lock = threading.Lock()

    def request(_):
        policy.wait_turn("https://same.test/page")
        with lock:
            start_times.append(time.monotonic())

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(request, range(4)))

    ordered = sorted(start_times)
    gaps = [later - earlier for earlier, later in zip(ordered, ordered[1:])]
    assert all(gap >= interval * 0.9 for gap in gaps)


def test_different_hosts_do_not_wait_for_each_other():
    policy = PolitenessPolicy(min_interval_seconds=5)
    started = time.monotonic()
    policy.wait_turn("https://one.test/")
    policy.wait_turn("https://two.test/")
    assert time.monotonic() - started < 1


def test_run_fetch_overlaps_sources(monkeypatch, snapshot_store, project_paths):
    from helmet_scraper import cli

    seconds_per_source = 0.5

    class SlowSource:
        def __init__(self, source_id):
            self.source_id = source_id

    def slow_fetch(source, fetcher, paths, progress=None, should_stop=None, is_already_saved=None):
        time.sleep(seconds_per_source)
        return type("Report", (), {"fetched": 1, "discovered": 1, "already_saved": 0, "errors": [], "stopped": False})()

    monkeypatch.setattr(cli, "fetch_source", slow_fetch)
    sources = [SlowSource(f"s{index}") for index in range(4)]

    started = time.monotonic()
    assert cli.run_fetch(sources, snapshot_store, project_paths)
    elapsed = time.monotonic() - started
    assert elapsed < seconds_per_source * 2

    started = time.monotonic()
    assert cli.run_fetch(sources, snapshot_store, project_paths, workers=1)
    assert time.monotonic() - started >= seconds_per_source * len(sources)
