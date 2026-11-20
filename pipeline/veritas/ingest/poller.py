"""Trade pollers: pull new trades for watchlist markets and advance a per-market watermark.

Restart-safe: the watermark only moves after trades are inserted, and inserts ignore duplicates,
so a crash mid-run re-fetches a little but never loses or duplicates anything.
"""

from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Protocol

import psycopg

from veritas.ingest.upsert import insert_trades
from veritas.venues.models import TradeRecord

INITIAL_WINDOW = timedelta(hours=1)  # how far back to look for a market never polled before
BATCH = 20  # Polymarket data API: max condition IDs per call


class KalshiTrades(Protocol):
    def trades(
        self, ticker: str | None = None, min_ts: int | None = None, max_ts: int | None = None
    ) -> Iterator[TradeRecord]: ...


class PolymarketTrades(Protocol):
    def trades(
        self, condition_ids: Iterable[str] | None = None, limit: int = 1000
    ) -> Iterator[TradeRecord]: ...


def watchlist(conn: psycopg.Connection, venue: str) -> list[tuple[str, datetime | None]]:
    with conn.cursor() as cur:
        cur.execute(
            "select m.venue_market_id, w.last_trade_ts from watchlist w"
            " join markets m on m.id = w.market_id where m.venue_id = %s order by m.id",
            (venue,),
        )
        return [(r[0], r[1]) for r in cur.fetchall()]


def _advance(conn: psycopg.Connection, venue: str, marks: dict[str, datetime]) -> None:
    if not marks:
        return
    with conn.cursor() as cur:
        cur.executemany(
            "update watchlist w set last_trade_ts = greatest(coalesce(w.last_trade_ts, %s), %s)"
            " from markets m where m.id = w.market_id and m.venue_id = %s"
            " and m.venue_market_id = %s",
            [(ts, ts, venue, mid) for mid, ts in marks.items()],
        )
    conn.commit()


def _record(conn: psycopg.Connection, venue: str, trades: list[TradeRecord]) -> int:
    sent, _ = insert_trades(conn, trades)
    marks: dict[str, datetime] = {}
    for t in trades:
        if t.venue_market_id not in marks or t.ts > marks[t.venue_market_id]:
            marks[t.venue_market_id] = t.ts
    _advance(conn, venue, marks)
    return sent


def poll_kalshi(
    conn: psycopg.Connection,
    client: KalshiTrades,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    total = 0
    for ticker, last in watchlist(conn, "kalshi"):
        since = last or now() - INITIAL_WINDOW
        trades = list(client.trades(ticker=ticker, min_ts=int(since.timestamp())))
        total += _record(conn, "kalshi", trades)
    return total


def poll_polymarket(
    conn: psycopg.Connection,
    client: PolymarketTrades,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    rows = watchlist(conn, "polymarket")
    total = 0
    for i in range(0, len(rows), BATCH):
        batch = rows[i : i + BATCH]
        # Feed is newest first, so stop at the oldest watermark in the batch.
        floor = min(last or now() - INITIAL_WINDOW for _, last in batch)
        trades: list[TradeRecord] = []
        for t in client.trades([mid for mid, _ in batch]):
            if t.ts < floor:
                break
            trades.append(t)
        total += _record(conn, "polymarket", trades)
    return total
