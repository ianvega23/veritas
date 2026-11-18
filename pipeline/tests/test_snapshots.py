import gzip
from datetime import UTC, datetime
from pathlib import Path

from veritas.ingest.snapshots import FileSnapshotWriter, snapshot_key


def test_key_layout() -> None:
    k = snapshot_key("kalshi", "/markets/trades", datetime(2026, 12, 2, 9, 30, 5, tzinfo=UTC))
    assert k.startswith("raw/kalshi/markets_trades/2026-12-02/")
    assert k.endswith(".json.gz")


def test_file_writer_roundtrip(tmp_path: Path) -> None:
    key = FileSnapshotWriter(tmp_path).write("kalshi", "/markets", b'{"a": 1}')
    assert gzip.decompress((tmp_path / key).read_bytes()) == b'{"a": 1}'
