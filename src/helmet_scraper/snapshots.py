import gzip
import hashlib
import json
import os
import threading
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

from helmet_scraper.fileio import write_bytes_atomic
from helmet_scraper.pdf_text import is_pdf, pdf_as_html

INDEX_FILENAME = "index.jsonl"


class Snapshot(BaseModel):
    url: str
    source_id: str
    sha256: str
    fetched_at: datetime
    content_type: str
    etag: str | None = None
    last_modified: str | None = None


class SnapshotStore:
    def __init__(self, directory: Path):
        self.directory = directory
        self.objects_directory = directory / "objects"
        self.index_path = directory / INDEX_FILENAME
        self._lock = threading.RLock()
        self._latest_cache: dict[str, Snapshot] | None = None

    def save(
        self,
        url: str,
        source_id: str,
        body: bytes,
        content_type: str,
        fetched_at: datetime,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> Snapshot:
        sha256 = hashlib.sha256(body).hexdigest()
        object_path = self._object_path(sha256)
        if not object_path.exists():
            write_bytes_atomic(object_path, gzip.compress(body))
        snapshot = Snapshot(
            url=url,
            source_id=source_id,
            sha256=sha256,
            fetched_at=fetched_at,
            content_type=content_type,
            etag=etag,
            last_modified=last_modified,
        )
        self._append_to_index(snapshot)
        return snapshot

    def record_unchanged(self, previous: Snapshot, fetched_at: datetime) -> Snapshot:
        snapshot = previous.model_copy(update={"fetched_at": fetched_at})
        self._append_to_index(snapshot)
        return snapshot

    def read_body(self, snapshot: Snapshot) -> bytes:
        return gzip.decompress(self._object_path(snapshot.sha256).read_bytes())

    def read_text(self, snapshot: Snapshot) -> str:
        body = self.read_body(snapshot)
        if is_pdf(body, snapshot.content_type):
            return pdf_as_html(body)
        try:
            return body.decode("utf-8")
        except UnicodeDecodeError:
            return body.decode("cp1252", errors="replace")

    def latest(self, url: str) -> Snapshot | None:
        with self._lock:
            return self._latest_by_url().get(url)

    def _latest_by_url(self) -> dict[str, Snapshot]:
        if self._latest_cache is None:
            cache: dict[str, Snapshot] = {}
            for snapshot in self._iter_index():
                self._remember(cache, snapshot)
            self._latest_cache = cache
        return self._latest_cache

    @staticmethod
    def _remember(cache: dict[str, Snapshot], snapshot: Snapshot) -> None:
        current = cache.get(snapshot.url)
        if current is None or snapshot.fetched_at >= current.fetched_at:
            cache[snapshot.url] = snapshot

    def _object_path(self, sha256: str) -> Path:
        return self.objects_directory / sha256[:2] / f"{sha256[2:]}.gz"

    def _append_to_index(self, snapshot: Snapshot) -> None:
        with self._lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            known = self._latest_by_url()
            with self.index_path.open("ab") as index_file:
                if index_file.tell() > 0 and not self._index_ends_with_newline():
                    index_file.write(b"\n")
                index_file.write((snapshot.model_dump_json() + "\n").encode("utf-8"))
            self._remember(known, snapshot)

    def _index_ends_with_newline(self) -> bool:
        with self.index_path.open("rb") as index_file:
            index_file.seek(-1, os.SEEK_END)
            return index_file.read(1) == b"\n"

    def _iter_index(self):
        if not self.index_path.exists():
            return
        with self.index_path.open(encoding="utf-8", errors="replace") as index_file:
            for line in index_file:
                if not line.strip():
                    continue
                try:
                    yield Snapshot.model_validate(json.loads(line))
                except (json.JSONDecodeError, ValidationError):
                    continue
