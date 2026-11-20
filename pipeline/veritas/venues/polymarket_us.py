"""Polymarket US public gateway: events, markets and top-of-book prices. Market-level only.

No API key is needed (the authenticated api.polymarket.us is for trading, which we never do).
`outcomes` and `outcomePrices` are JSON-encoded strings, and the outcome order varies per
market, so the YES price is looked up by label, never by position.
"""

import json
import time
from collections.abc import Callable, Iterator
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from pydantic import BaseModel
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from veritas.ingest.snapshots import NullSnapshotWriter, SnapshotWriter
from veritas.venues.models import EventRecord, MarketRecord
from veritas.venues.polymarket import RateLimited, _retryable, _ts_opt
from veritas.venues.ratelimit import TokenBucket

VENUE = "polymarket_us"
BASE_URL = "https://gateway.polymarket.us/v1"


class PriceSnapshot(BaseModel):
    venue_market_id: str
    yes_price: Decimal | None
    best_bid: Decimal | None
    best_ask: Decimal | None


def _dec(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _list(value: Any) -> list[Any]:
    if isinstance(value, str):
        parsed = json.loads(value)
        return parsed if isinstance(parsed, list) else []
    return value or []


def yes_price(m: dict[str, Any]) -> Decimal | None:
    labels = [str(x).lower() for x in _list(m.get("outcomes"))]
    prices = _list(m.get("outcomePrices"))
    if "yes" in labels and len(prices) == len(labels):
        return _dec(prices[labels.index("yes")])
    return None


def _quote(m: dict[str, Any], key: str) -> Decimal | None:
    q = m.get(key)
    return _dec(q.get("value")) if isinstance(q, dict) else None


class PolymarketUSClient:
    def __init__(
        self,
        client: httpx.Client | None = None,
        limiter: TokenBucket | None = None,
        snapshots: SnapshotWriter | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = client or httpx.Client(base_url=BASE_URL, timeout=30)
        self._limiter = limiter or TokenBucket(rate_per_sec=2)
        self._snapshots = snapshots or NullSnapshotWriter()
        self._sleep = sleep

    @retry(
        retry=retry_if_exception(_retryable),
        stop=stop_after_attempt(6),
        wait=wait_exponential(multiplier=1, max=30),
        reraise=True,
    )
    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        self._limiter.acquire()
        resp = self._http.get(path, params={k: v for k, v in params.items() if v is not None})
        if resp.status_code == 429:
            try:
                wait = min(float(resp.headers.get("Retry-After", "1")), 60.0)
            except ValueError:
                wait = 1.0
            self._sleep(wait)
            raise RateLimited(wait)
        resp.raise_for_status()
        self._snapshots.write(VENUE, path, resp.content)
        body: dict[str, Any] = json.loads(resp.content)
        return body

    def _pages(self, path: str, key: str, params: dict[str, Any]) -> Iterator[list[Any]]:
        limit, offset = 100, 0
        while True:
            body = self._get(path, {**params, "limit": limit, "offset": offset})
            items = body.get(key) or []
            if not items:
                return
            yield items
            if len(items) < limit:
                return
            offset += limit

    def events(self, **params: Any) -> Iterator[EventRecord]:
        for page in self._pages("/events", "events", params):
            for e in page:
                yield EventRecord(
                    venue_id=VENUE,
                    venue_event_id=str(e["id"]),
                    series_id=e.get("seriesSlug"),
                    title=e.get("title"),
                    category=e.get("category"),
                )

    def markets(self, **params: Any) -> Iterator[MarketRecord]:
        for page in self._pages("/markets", "markets", params):
            for m in page:
                yield MarketRecord(
                    venue_id=VENUE,
                    venue_market_id=m["slug"],
                    title=m.get("question") or m.get("title") or "",
                    rules_text=m.get("description") or None,
                    close_time=_ts_opt(m.get("endDate")),
                )

    def prices(self, **params: Any) -> Iterator[PriceSnapshot]:
        for page in self._pages("/markets", "markets", params):
            for m in page:
                yield PriceSnapshot(
                    venue_market_id=m["slug"],
                    yes_price=yes_price(m),
                    best_bid=_quote(m, "bestBidQuote"),
                    best_ask=_quote(m, "bestAskQuote"),
                )
