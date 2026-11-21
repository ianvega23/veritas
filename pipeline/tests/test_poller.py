from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from veritas.ingest import poller
from veritas.venues.models import TradeRecord

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def tr(mid: str, tid: str, ts: datetime) -> TradeRecord:
    return TradeRecord(
        venue_id="x",
        venue_market_id=mid,
        venue_trade_id=tid,
        ts=ts,
        price=Decimal("0.5"),
        size=Decimal(1),
    )


class FakePoly:
    def __init__(self, trades: list[TradeRecord]) -> None:
        self.data = trades
        self.asked: list[list[str]] = []

    def trades(self, condition_ids: Any = None, limit: int = 1000) -> Any:
        self.asked.append(list(condition_ids))
        yield from self.data


class FakeKalshi:
    def __init__(self, data: list[TradeRecord] | None = None) -> None:
        self.data = data or []
        self.calls: list[tuple[str | None, int | None]] = []

    def trades(self, ticker: str | None = None, min_ts: int | None = None, **_: Any) -> Any:
        self.calls.append((ticker, min_ts))
        return iter(self.data)


def patch(monkeypatch: Any, wl: list[tuple[str, datetime | None]]) -> list[Any]:
    marks: list[Any] = []
    monkeypatch.setattr(poller, "watchlist", lambda c, v: wl)
    monkeypatch.setattr(poller, "insert_trades", lambda c, t: (len(list(t)), 0))
    monkeypatch.setattr(poller, "_advance", lambda c, v, m: marks.append(m))
    return marks


def test_polymarket_stops_at_watermark_and_advances(monkeypatch: Any) -> None:
    last = NOW - timedelta(minutes=10)
    marks = patch(monkeypatch, [("a", last), ("b", None)])
    # floor = min(last, NOW-1h) = NOW-1h; the 2h-old trades are cut, the rest kept
    data = [
        tr("a", "1", NOW),
        tr("b", "2", NOW - timedelta(minutes=30)),
        tr("a", "3", NOW - timedelta(hours=2)),
        tr("a", "4", NOW - timedelta(hours=3)),
    ]
    n = poller.poll_polymarket(None, FakePoly(data), lambda: NOW)  # type: ignore[arg-type]
    assert n == 2
    assert marks == [{"a": NOW, "b": NOW - timedelta(minutes=30)}]


def test_polymarket_batches_of_twenty(monkeypatch: Any) -> None:
    patch(monkeypatch, [(f"m{i}", NOW) for i in range(45)])
    client = FakePoly([])
    poller.poll_polymarket(None, client, lambda: NOW)  # type: ignore[arg-type]
    assert [len(b) for b in client.asked] == [20, 20, 5]


def test_kalshi_single_windowed_query_filtered_to_watchlist(monkeypatch: Any) -> None:
    marks = patch(monkeypatch, [("T1", None), ("T2", None)])
    ran = NOW - timedelta(minutes=5)
    monkeypatch.setattr(poller, "last_success", lambda c, v: ran)
    client = FakeKalshi([tr("T1", "1", NOW), tr("OTHER", "2", NOW), tr("T2", "3", NOW)])
    n = poller.poll_kalshi(None, client, lambda: NOW)  # type: ignore[arg-type]
    # exactly one unfiltered request, starting at last run minus the overlap
    assert client.calls == [(None, int((ran - poller.OVERLAP).timestamp()))]
    assert n == 2  # trade in an unwatched market is dropped
    assert marks == [{"T1": NOW, "T2": NOW}]


def test_kalshi_first_run_and_long_outage_windows(monkeypatch: Any) -> None:
    patch(monkeypatch, [("T1", None)])
    monkeypatch.setattr(poller, "last_success", lambda c, v: None)
    first = FakeKalshi()
    poller.poll_kalshi(None, first, lambda: NOW)  # type: ignore[arg-type]
    assert first.calls[0][1] == int((NOW - poller.INITIAL_WINDOW - poller.OVERLAP).timestamp())
    monkeypatch.setattr(poller, "last_success", lambda c, v: NOW - timedelta(days=5))
    stale = FakeKalshi()
    poller.poll_kalshi(None, stale, lambda: NOW)  # type: ignore[arg-type]
    assert stale.calls[0][1] == int((NOW - poller.MAX_LOOKBACK).timestamp())
