from datetime import UTC, datetime
from typing import Any

from jobs import price_bars


class Cur:
    rowcount = 3

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __enter__(self) -> "Cur":
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def execute(self, sql: str, params: dict[str, Any]) -> None:
        self.calls.append(params)


class Conn:
    def __init__(self) -> None:
        self.cur = Cur()
        self.commits = 0

    def cursor(self) -> Cur:
        return self.cur

    def commit(self) -> None:
        self.commits += 1


def test_window_is_hour_aligned() -> None:
    now = datetime(2026, 12, 2, 12, 34, 56, tzinfo=UTC)
    start, end = price_bars.window(now, 2)
    assert start == datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
    assert end == datetime(2026, 12, 2, 13, 0, tzinfo=UTC)


def test_builds_both_granularities_and_commits() -> None:
    conn = Conn()
    start = datetime(2026, 12, 2, 10, tzinfo=UTC)
    end = datetime(2026, 12, 2, 13, tzinfo=UTC)
    rows = price_bars.build_bars(conn, start, end)  # type: ignore[arg-type]
    assert rows == 6
    assert [c["gran"] for c in conn.cur.calls] == ["1m", "1h"]
    assert conn.commits == 1


def test_sql_is_idempotent_upsert() -> None:
    assert "on conflict (market_id, granularity, bucket_start) do update" in price_bars.BARS_SQL
