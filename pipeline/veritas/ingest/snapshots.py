"""Raw API snapshots: every response is saved before parsing so alerts can be replayed.

Path layout: raw/<venue>/<endpoint>/<date>/<time>.json.gz
"""

import gzip
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol


class SnapshotWriter(Protocol):
    def write(self, venue: str, endpoint: str, body: bytes) -> str: ...


def snapshot_key(venue: str, endpoint: str, now: datetime) -> str:
    endpoint = endpoint.strip("/").replace("/", "_") or "root"
    return f"raw/{venue}/{endpoint}/{now:%Y-%m-%d}/{now:%H%M%S%f}.json.gz"


class NullSnapshotWriter:
    """Used in tests and dry runs."""

    def write(self, venue: str, endpoint: str, body: bytes) -> str:
        return ""


class FileSnapshotWriter:
    """Local-disk writer. A Supabase Storage writer replaces this in cloud runs."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def write(self, venue: str, endpoint: str, body: bytes) -> str:
        key = snapshot_key(venue, endpoint, datetime.now(UTC))
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(body))
        return key
