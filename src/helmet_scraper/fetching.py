import os
import threading
import time
import urllib.robotparser
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

import requests

from helmet_scraper.snapshots import Snapshot, SnapshotStore

BASE_USER_AGENT = "helmet-certs-scraper/0.1"
CONTACT_ENV_VAR = "HELMET_SCRAPER_CONTACT"
MIN_SECONDS_BETWEEN_REQUESTS_PER_HOST = 3.0
REQUEST_TIMEOUT_SECONDS = 30
RENDER_TIMEOUT_MILLISECONDS = 45_000
MAX_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = 5.0
RATE_LIMITED_BACKOFF_SECONDS = 30.0
MAX_RETRY_AFTER_SECONDS = 120.0
HTTP_TOO_MANY_REQUESTS = 429
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
HTTP_NOT_MODIFIED = 304
ROBOTS_ACCESS_DENIED_STATUS_CODES = {401, 403}


def user_agent() -> str:
    contact = os.environ.get(CONTACT_ENV_VAR)
    return f"{BASE_USER_AGENT} (+{contact})" if contact else BASE_USER_AGENT


@dataclass(frozen=True)
class FetchTarget:
    url: str
    source_id: str
    render: bool = False
    wait_for_selector: str | None = None
    source_last_modified: datetime | None = None
    min_interval_seconds: float | None = None


class FetchBlockedByRobots(Exception):
    pass


class FetchFailed(Exception):
    pass


class PolitenessPolicy:
    def __init__(self, min_interval_seconds: float = MIN_SECONDS_BETWEEN_REQUESTS_PER_HOST):
        self.min_interval_seconds = min_interval_seconds
        self._robots_by_origin: dict[str, urllib.robotparser.RobotFileParser] = {}
        self._last_request_by_host: dict[str, float] = {}
        self._lock = threading.Lock()

    def ensure_allowed(self, url: str) -> None:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        with self._lock:
            robots = self._robots_by_origin.get(origin)
            if robots is None:
                robots = self._load_robots(origin)
                self._robots_by_origin[origin] = robots
        if not robots.can_fetch(BASE_USER_AGENT, url):
            raise FetchBlockedByRobots(url)

    def wait_turn(self, url: str, min_interval_seconds: float | None = None) -> None:
        host = urlsplit(url).netloc
        interval = max(self.min_interval_seconds, min_interval_seconds or 0)
        with self._lock:
            now = time.monotonic()
            last_request = self._last_request_by_host.get(host)
            start = now if last_request is None else max(now, last_request + interval)
            self._last_request_by_host[host] = start
        if start > now:
            time.sleep(start - now)

    def _load_robots(self, origin: str) -> urllib.robotparser.RobotFileParser:
        robots = urllib.robotparser.RobotFileParser()
        robots_url = f"{origin}/robots.txt"
        try:
            response = requests.get(robots_url, headers={"User-Agent": user_agent()}, timeout=REQUEST_TIMEOUT_SECONDS)
        except requests.RequestException as error:
            raise FetchFailed(f"{robots_url} unreachable: {type(error).__name__}") from error
        if response.status_code in ROBOTS_ACCESS_DENIED_STATUS_CODES:
            robots.disallow_all = True
        elif response.status_code >= 400:
            robots.parse([])
        else:
            robots.parse(response.text.splitlines())
        return robots


class Fetcher:
    def __init__(self, store: SnapshotStore, politeness: PolitenessPolicy | None = None):
        self.store = store
        self.politeness = politeness or PolitenessPolicy()
        self.session = requests.Session()
        self.session.headers["User-Agent"] = user_agent()
        self._playwright = None
        self._browser = None

    def fetch(self, target: FetchTarget) -> Snapshot:
        previous = self.store.latest(target.url)
        if (
            previous is not None
            and target.source_last_modified is not None
            and previous.fetched_at >= target.source_last_modified
        ):
            return self.store.record_unchanged(previous, datetime.now(timezone.utc))
        self.politeness.ensure_allowed(target.url)
        if target.render:
            return self._fetch_rendered(target)
        return self._fetch_plain(target)

    def fetch_text(self, target: FetchTarget) -> str:
        return self.store.read_text(self.fetch(target))

    def close(self) -> None:
        if self._browser is not None:
            self._browser.close()
        if self._playwright is not None:
            self._playwright.stop()
        self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    def _fetch_plain(self, target: FetchTarget) -> Snapshot:
        previous = self.store.latest(target.url)
        headers = {}
        if previous is not None and previous.etag:
            headers["If-None-Match"] = previous.etag
        if previous is not None and previous.last_modified:
            headers["If-Modified-Since"] = previous.last_modified

        for attempt in range(1, MAX_ATTEMPTS + 1):
            self.politeness.wait_turn(target.url, target.min_interval_seconds)
            try:
                response = self.session.get(target.url, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS)
            except requests.RequestException as error:
                if attempt == MAX_ATTEMPTS:
                    raise FetchFailed(f"{target.url} failed after {MAX_ATTEMPTS} attempts: {type(error).__name__}") from error
                time.sleep(RETRY_BACKOFF_SECONDS * attempt)
                continue
            if response.status_code not in RETRYABLE_STATUS_CODES:
                break
            if attempt < MAX_ATTEMPTS:
                time.sleep(self._retry_delay_seconds(response, attempt))

        fetched_at = datetime.now(timezone.utc)
        if response.status_code == HTTP_NOT_MODIFIED and previous is not None:
            return self.store.record_unchanged(previous, fetched_at)
        if not response.ok:
            raise FetchFailed(f"{target.url} returned HTTP {response.status_code}")
        return self.store.save(
            url=target.url,
            source_id=target.source_id,
            body=response.content,
            content_type=response.headers.get("Content-Type", "application/octet-stream"),
            fetched_at=fetched_at,
            etag=response.headers.get("ETag"),
            last_modified=response.headers.get("Last-Modified"),
        )

    @staticmethod
    def _retry_delay_seconds(response: requests.Response, attempt: int) -> float:
        retry_after = response.headers.get("Retry-After", "")
        if retry_after.isdigit():
            return min(float(retry_after), MAX_RETRY_AFTER_SECONDS)
        if response.status_code == HTTP_TOO_MANY_REQUESTS:
            return RATE_LIMITED_BACKOFF_SECONDS * attempt
        return RETRY_BACKOFF_SECONDS * attempt

    def _fetch_rendered(self, target: FetchTarget) -> Snapshot:
        browser = self._ensure_browser()
        self.politeness.wait_turn(target.url, target.min_interval_seconds)
        page = browser.new_page(user_agent=user_agent())
        try:
            page.goto(target.url, wait_until="networkidle", timeout=RENDER_TIMEOUT_MILLISECONDS)
            if target.wait_for_selector:
                page.wait_for_selector(target.wait_for_selector, timeout=RENDER_TIMEOUT_MILLISECONDS)
            html = page.content()
        except Exception as error:
            raise FetchFailed(f"{target.url} failed to render: {error}") from error
        finally:
            page.close()
        return self.store.save(
            url=target.url,
            source_id=target.source_id,
            body=html.encode("utf-8"),
            content_type="text/html; charset=utf-8; rendered",
            fetched_at=datetime.now(timezone.utc),
        )

    def _ensure_browser(self):
        if self._browser is None:
            from playwright.sync_api import sync_playwright

            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch()
        return self._browser
