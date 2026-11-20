import json
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest

from veritas.venues.polymarket import (
    PolymarketDataClient,
    PolymarketGammaClient,
    trade_id,
)
from veritas.venues.ratelimit import TokenBucket

FIX = Path(__file__).parent / "fixtures" / "polymarket"


def load(name: str) -> Any:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def gamma(handler: Callable[[httpx.Request], httpx.Response]) -> PolymarketGammaClient:
    http = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://test")
    return PolymarketGammaClient(client=http, limiter=TokenBucket(1000), sleep=lambda s: None)


def data(
    handler: Callable[[httpx.Request], httpx.Response], sleeps: list[float] | None = None
) -> PolymarketDataClient:
    http = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://test")
    log = sleeps if sleeps is not None else []
    return PolymarketDataClient(client=http, limiter=TokenBucket(1000), sleep=log.append)


def test_markets_parsed() -> None:
    raw = load("markets")
    c = gamma(lambda r: httpx.Response(200, json={"markets": raw, "next_cursor": None}))
    ms = list(c.markets())
    assert len(ms) == len(raw)
    assert ms[0].venue_id == "polymarket"
    assert ms[0].venue_market_id == raw[0]["conditionId"]
    assert ms[0].event_id == raw[0]["events"][0]["id"]
    assert ms[0].rules_text
    assert ms[0].close_time is not None
    assert ms[0].outcome is None  # still open


def test_resolved_outcome() -> None:
    raw = load("markets")
    raw[0]["closed"] = True
    raw[0]["outcomePrices"] = '["1", "0"]'
    raw[1]["closed"] = True
    raw[1]["outcomePrices"] = ["0", "1"]
    ms = list(gamma(lambda r: httpx.Response(200, json={"markets": raw})).markets())
    assert [m.outcome for m in ms] == ["yes", "no"]


def test_events_parsed() -> None:
    raw = load("events")
    e = next(iter(gamma(lambda r: httpx.Response(200, json={"events": raw})).events()))
    assert e.venue_event_id == str(raw[0]["id"])
    assert e.title


def test_gamma_keyset_pagination_follows_cursor() -> None:
    cursors: list[str | None] = []

    def handler(req: httpx.Request) -> httpx.Response:
        cur = req.url.params.get("after_cursor")
        cursors.append(cur)
        assert req.url.path == "/markets/keyset"
        nxt = {None: "c2", "c2": "c3", "c3": None}[cur]
        return httpx.Response(200, json={"markets": load("markets"), "next_cursor": nxt})

    ms = list(gamma(handler).markets())
    assert cursors == [None, "c2", "c3"]
    assert len(ms) == 3 * len(load("markets"))


def test_trades_parsed_with_wallet_and_yes_price() -> None:
    raw = load("trades")
    page = {**raw, "pagination": {**raw["pagination"], "next_cursor": None}}
    ts = list(data(lambda r: httpx.Response(200, json=page)).trades(["0xabc"]))
    assert len(ts) == len(raw["data"])
    first, src = ts[0], raw["data"][0]
    assert first.wallet == src["proxy_wallet"]
    assert first.tx_hash == src["transaction_hash"]
    assert first.side in ("buy", "sell")
    assert src["outcome_index"] == 1
    assert first.price == Decimal(1) - Decimal(str(src["price"]))
    assert first.ts.tzinfo is not None


def test_trade_ids_unique_and_stable() -> None:
    rows = load("trades")["data"]
    ids = [trade_id(r) for r in rows]
    assert len(set(ids)) == len(ids)
    assert ids == [trade_id(r) for r in rows]


def test_cursor_followed_and_filters_resent() -> None:
    seen: list[tuple[str | None, str | None]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        cur = req.url.params.get("cursor")
        seen.append((cur, req.url.params.get("condition")))
        raw = load("trades")
        raw["pagination"]["next_cursor"] = "c2" if cur is None else None
        return httpx.Response(200, json=raw)

    ts = list(data(handler).trades(["0xabc"]))
    assert seen == [(None, "0xabc"), ("c2", "0xabc")]
    assert len(ts) == 2 * len(load("trades")["data"])


def test_condition_ids_batched_by_20() -> None:
    conds: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        conds.append(req.url.params["condition"])
        return httpx.Response(200, json={"data": [], "pagination": {"next_cursor": None}})

    list(data(handler).trades([f"0x{i}" for i in range(45)]))
    assert [len(c.split(",")) for c in conds] == [20, 20, 5]


def test_honors_retry_after_on_429() -> None:
    n = {"c": 0}
    sleeps: list[float] = []

    def handler(req: httpx.Request) -> httpx.Response:
        n["c"] += 1
        if n["c"] < 3:
            return httpx.Response(429, headers={"Retry-After": "7"})
        return httpx.Response(200, json={"data": [], "pagination": {"next_cursor": None}})

    list(data(handler, sleeps).trades(["0xabc"]))
    assert n["c"] == 3
    assert sleeps == [7.0, 7.0]


def test_gives_up_after_repeated_429(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tenacity.nap.time.sleep", lambda s: None)
    c = data(lambda r: httpx.Response(429, headers={"Retry-After": "1"}))
    with pytest.raises(Exception, match="rate limited"):
        list(c.trades(["0xabc"]))
