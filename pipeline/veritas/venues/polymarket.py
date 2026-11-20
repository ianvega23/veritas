"""Polymarket clients: Gamma (events, markets) and Data API v2 (trades with wallets).

Public, no key. Every response is snapshotted raw before parsing.
Trade prices are for the traded outcome token; we normalize to the YES price.
The Data API pages by opaque `next_cursor`, takes at most 20 condition IDs per call, and
returns 429 with `Retry-After` when called too fast. Always backfill by condition ID: the
bare feed only covers the current and previous month.
"""

import hashlib
import json
import time
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from veritas.ingest.snapshots import NullSnapshotWriter, SnapshotWriter
from veritas.venues.models import EventRecord, MarketRecord, TradeRecord
from veritas.venues.ratelimit import TokenBucket

VENUE = "polymarket"
GAMMA_URL = "https://gamma-api.polymarket.com"
DATA_URL = "https://data-api.polymarket.com/v2"
MAX_CONDITIONS = 20
MAX_RETRY_AFTER = 60.0


class RateLimited(Exception):
    def __init__(self, retry_after: float) -> None:
        super().__init__(f"rate limited, retry after {retry_after}s")
        self.retry_after = retry_after


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, RateLimited | httpx.TransportError):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500
    return False


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _ts_opt(value: str | None) -> datetime | None:
    return _ts(value) if value else None


def _json_list(value: Any) -> list[Any]:
    """Gamma returns some arrays as JSON-encoded strings."""
    if isinstance(value, str):
        parsed = json.loads(value)
        return parsed if isinstance(parsed, list) else []
    return value or []


def _outcome(m: dict[str, Any]) -> str | None:
    """Resolved binary outcome ('yes'/'no') from final outcome prices; None if unresolved."""
    if not m.get("closed"):
        return None
    try:
        prices = [Decimal(p) for p in _json_list(m.get("outcomePrices"))]
    except ArithmeticError:
        return None
    if len(prices) == 2 and prices[0] == 1 and prices[1] == 0:
        return "yes"
    if len(prices) == 2 and prices[0] == 0 and prices[1] == 1:
        return "no"
    return None


def trade_id(t: dict[str, Any]) -> str:
    """The feed has no trade ID, so derive a stable one from the fill's own fields."""
    raw = "|".join(
        str(t.get(k))
        for k in ("transaction_hash", "token_id", "proxy_wallet", "side", "price", "size")
    )
    return f"{t['transaction_hash']}:{hashlib.sha1(raw.encode()).hexdigest()[:12]}"  # noqa: S324


class _Base:
    def __init__(
        self,
        client: httpx.Client,
        limiter: TokenBucket | None,
        snapshots: SnapshotWriter | None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = client
        self._limiter = limiter or TokenBucket(rate_per_sec=5)
        self._snapshots = snapshots or NullSnapshotWriter()
        self._sleep = sleep

    @retry(
        retry=retry_if_exception(_retryable),
        stop=stop_after_attempt(6),
        wait=wait_exponential(multiplier=1, max=30),
        reraise=True,
    )
    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        self._limiter.acquire()
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        resp = self._http.get(path, params=clean)
        if resp.status_code == 429:
            try:
                wait = float(resp.headers.get("Retry-After", "1"))
            except ValueError:
                wait = 1.0
            wait = min(max(wait, 0.0), MAX_RETRY_AFTER)
            self._sleep(wait)
            raise RateLimited(wait)
        resp.raise_for_status()
        self._snapshots.write(VENUE, path, resp.content)
        return json.loads(resp.content)


class PolymarketGammaClient(_Base):
    def __init__(
        self,
        client: httpx.Client | None = None,
        limiter: TokenBucket | None = None,
        snapshots: SnapshotWriter | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(
            client or httpx.Client(base_url=GAMMA_URL, timeout=30), limiter, snapshots, sleep
        )

    def _pages(
        self, path: str, key: str, params: dict[str, Any], limit: int = 500
    ) -> Iterator[list[Any]]:
        """Keyset pagination: plain offsets stop working a few thousand rows in."""
        cursor: str | None = None
        while True:
            body = self._get(path, {**params, "limit": limit, "after_cursor": cursor})
            items = body.get(key) or []
            if items:
                yield items
            cursor = body.get("next_cursor") or None
            if not cursor:
                return

    def events(self, **params: Any) -> Iterator[EventRecord]:
        for page in self._pages("/events/keyset", "events", params):
            for e in page:
                yield EventRecord(
                    venue_id=VENUE,
                    venue_event_id=str(e["id"]),
                    series_id=e.get("seriesSlug"),
                    title=e.get("title"),
                    category=None,
                )

    def markets(self, **params: Any) -> Iterator[MarketRecord]:
        for page in self._pages("/markets/keyset", "markets", params):
            for m in page:
                if not m.get("conditionId"):
                    continue
                evs = m.get("events") or []
                yield MarketRecord(
                    venue_id=VENUE,
                    venue_market_id=m["conditionId"],
                    event_id=str(evs[0]["id"]) if evs else None,
                    title=m.get("question") or "",
                    rules_text=m.get("description") or None,
                    close_time=_ts_opt(m.get("endDate")),
                    resolved_at=None,  # Gamma has no reliable resolution timestamp
                    outcome=_outcome(m),
                )


class PolymarketDataClient(_Base):
    def __init__(
        self,
        client: httpx.Client | None = None,
        limiter: TokenBucket | None = None,
        snapshots: SnapshotWriter | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(
            client or httpx.Client(base_url=DATA_URL, timeout=30), limiter, snapshots, sleep
        )

    def trades(
        self, condition_ids: Iterable[str] | None = None, limit: int = 1000
    ) -> Iterator[TradeRecord]:
        """Yield trades, newest first. Pass condition IDs for any backfill."""
        ids = list(condition_ids or [])
        if not ids:
            yield from self._trades_for(None, limit)
            return
        for i in range(0, len(ids), MAX_CONDITIONS):
            yield from self._trades_for(",".join(ids[i : i + MAX_CONDITIONS]), limit)

    def _trades_for(self, condition: str | None, limit: int) -> Iterator[TradeRecord]:
        cursor: str | None = None
        while True:
            # Filters must be re-sent unchanged on every page.
            body = self._get("/trades", {"condition": condition, "limit": limit, "cursor": cursor})
            for t in body.get("data") or []:
                yield self._trade(t)
            cursor = (body.get("pagination") or {}).get("next_cursor")
            if not cursor:
                return

    @staticmethod
    def _trade(t: dict[str, Any]) -> TradeRecord:
        price = Decimal(str(t["price"]))
        # Outcome index 0 is YES on binary markets; flip NO-token prices to the YES price.
        if t.get("outcome_index") == 1:
            price = Decimal(1) - price
        return TradeRecord(
            venue_id=VENUE,
            venue_market_id=t["condition_id"],
            venue_trade_id=trade_id(t),
            ts=datetime.fromtimestamp(int(t["timestamp"]), tz=UTC),
            price=price,
            size=Decimal(str(t["size"])),
            side=(t.get("side") or "").lower() or None,
            wallet=t.get("proxy_wallet"),
            tx_hash=t.get("transaction_hash"),
        )
