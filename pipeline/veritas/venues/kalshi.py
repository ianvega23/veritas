"""Kalshi public REST client: events, markets and the trade tape.

Market data needs no API key. Every response is snapshotted raw before parsing.
Prices come back as dollar strings ("0.4400"), sizes as "count_fp" strings.
"""

import json
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from typing import Any

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from veritas.ingest.snapshots import NullSnapshotWriter, SnapshotWriter
from veritas.venues.models import EventRecord, MarketRecord, TradeRecord
from veritas.venues.ratelimit import TokenBucket

VENUE = "kalshi"
BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.TransportError):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code == 429 or exc.response.status_code >= 500
    return False


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _ts_opt(value: str | None) -> datetime | None:
    return _ts(value) if value else None


class KalshiClient:
    def __init__(
        self,
        client: httpx.Client | None = None,
        limiter: TokenBucket | None = None,
        snapshots: SnapshotWriter | None = None,
        base_url: str = BASE_URL,
    ) -> None:
        self._http = client or httpx.Client(base_url=base_url, timeout=30)
        # Conservative: public unauthenticated limits are unpublished, so stay well under.
        self._limiter = limiter or TokenBucket(rate_per_sec=5)
        self._snapshots = snapshots or NullSnapshotWriter()

    @retry(
        retry=retry_if_exception(_retryable),
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=1, max=30),
        reraise=True,
    )
    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._limiter.acquire()
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        resp = self._http.get(path, params=clean)
        resp.raise_for_status()
        self._snapshots.write(VENUE, path, resp.content)
        body: dict[str, Any] = json.loads(resp.content)
        return body

    def _pages(
        self, path: str, key: str, params: dict[str, Any], limit: int = 1000
    ) -> Iterator[list[dict[str, Any]]]:
        cursor: str | None = None
        while True:
            body = self._get(path, {**params, "limit": limit, "cursor": cursor})
            items = body.get(key) or []
            if items:
                yield items
            cursor = body.get("cursor") or None
            if not cursor:
                return

    def events(self, **params: Any) -> Iterator[EventRecord]:
        for page in self._pages("/events", "events", params, limit=200):
            for e in page:
                yield EventRecord(
                    venue_id=VENUE,
                    venue_event_id=e["event_ticker"],
                    series_id=e.get("series_ticker"),
                    title=e.get("title"),
                    category=e.get("category"),
                )

    def markets(self, **params: Any) -> Iterator[MarketRecord]:
        for page in self._pages("/markets", "markets", params):
            for m in page:
                rules = "\n\n".join(
                    r for r in (m.get("rules_primary"), m.get("rules_secondary")) if r
                )
                yield MarketRecord(
                    venue_id=VENUE,
                    venue_market_id=m["ticker"],
                    event_id=m.get("event_ticker"),
                    title=m["title"],
                    rules_text=rules or None,
                    close_time=_ts_opt(m.get("close_time")),
                    resolved_at=_ts_opt(m.get("settlement_ts")),
                    outcome=m.get("result") or None,
                )

    def trades(
        self, ticker: str | None = None, min_ts: int | None = None, max_ts: int | None = None
    ) -> Iterator[TradeRecord]:
        params = {"ticker": ticker, "min_ts": min_ts, "max_ts": max_ts}
        for page in self._pages("/markets/trades", "trades", params):
            for t in page:
                yield TradeRecord(
                    venue_id=VENUE,
                    venue_market_id=t["ticker"],
                    venue_trade_id=t["trade_id"],
                    ts=_ts(t["created_time"]),
                    price=Decimal(t["yes_price_dollars"]),
                    size=Decimal(t["count_fp"]),
                    side=t.get("taker_side"),
                )
