from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from veritas.ingest.upsert import insert_trades, upsert_events, upsert_markets
from veritas.venues.models import EventRecord, MarketRecord, TradeRecord


class FakeCursor:
    def __init__(self, known: dict[str, int]) -> None:
        self.known = known
        self.executed: list[tuple[str, Any]] = []
        self.many: list[tuple[str, list[Any]]] = []

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def execute(self, sql: str, params: Any = None) -> None:
        self.executed.append((sql, params))

    def fetchall(self) -> list[tuple[str, int]]:
        return list(self.known.items())

    def executemany(self, sql: str, rows: list[Any]) -> None:
        self.many.append((sql, rows))


class FakeConn:
    def __init__(self, known: dict[str, int] | None = None) -> None:
        self.cur = FakeCursor(known or {})
        self.commits = 0

    def cursor(self) -> FakeCursor:
        return self.cur

    def commit(self) -> None:
        self.commits += 1


def trade(market: str, tid: str) -> TradeRecord:
    return TradeRecord(
        venue_id="kalshi",
        venue_market_id=market,
        venue_trade_id=tid,
        ts=datetime(2026, 11, 19, tzinfo=UTC),
        price=Decimal("0.5"),
        size=Decimal("2"),
    )


def test_upsert_events_and_markets_are_idempotent_sql() -> None:
    conn = FakeConn()
    assert upsert_events(conn, [EventRecord(venue_id="kalshi", venue_event_id="E1")]) == 1  # type: ignore[arg-type]
    m = MarketRecord(venue_id="kalshi", venue_market_id="M1", title="t")
    assert upsert_markets(conn, [m, m]) == 2  # type: ignore[arg-type]
    assert all("on conflict" in sql for sql, _ in conn.cur.many)
    assert conn.commits == 2


def test_trades_resolve_market_ids_and_skip_unknown() -> None:
    conn = FakeConn({"M1": 7})
    sent, skipped = insert_trades(conn, [trade("M1", "a"), trade("M2", "b")])  # type: ignore[arg-type]
    assert (sent, skipped) == (1, 1)
    sql, rows = conn.cur.many[0]
    assert "do nothing" in sql
    assert rows[0][1] == 7 and rows[0][2] == "a"
