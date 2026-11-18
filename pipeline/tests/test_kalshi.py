import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from veritas.venues.kalshi import KalshiClient
from veritas.venues.ratelimit import TokenBucket

FIX = Path(__file__).parent / "fixtures" / "kalshi"


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))
    return data


def make_client(handler: Callable[[httpx.Request], httpx.Response]) -> KalshiClient:
    http = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://test")
    return KalshiClient(client=http, limiter=TokenBucket(1000))


def test_markets_parsed() -> None:
    page = load("markets")
    page["cursor"] = ""
    c = make_client(lambda r: httpx.Response(200, json=page))
    ms = list(c.markets())
    assert len(ms) == len(page["markets"])
    m = ms[0]
    assert m.venue_id == "kalshi"
    assert m.venue_market_id == page["markets"][0]["ticker"]
    assert m.rules_text and "resolves" in m.rules_text


def test_trades_parsed_and_have_no_wallet() -> None:
    page = load("trades")
    page["cursor"] = ""
    c = make_client(lambda r: httpx.Response(200, json=page))
    ts = list(c.trades())
    assert len(ts) == len(page["trades"])
    assert ts[0].wallet is None
    assert 0 <= ts[0].price <= 1
    assert ts[0].size > 0


def test_cursor_pagination_follows_to_end() -> None:
    calls: list[str | None] = []

    def handler(req: httpx.Request) -> httpx.Response:
        cur = req.url.params.get("cursor")
        calls.append(cur)
        page = load("trades")
        page["cursor"] = "next" if cur is None else ""
        return httpx.Response(200, json=page)

    c = make_client(handler)
    ts = list(c.trades())
    assert calls == [None, "next"]
    assert len(ts) == 2 * len(load("trades")["trades"])


def test_events_parsed() -> None:
    page = load("events")
    page["cursor"] = ""
    c = make_client(lambda r: httpx.Response(200, json=page))
    e = next(iter(c.events()))
    assert e.venue_event_id and e.category


def test_retries_on_429_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tenacity.nap.time.sleep", lambda s: None)
    n = {"c": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        n["c"] += 1
        if n["c"] < 3:
            return httpx.Response(429)
        page = load("trades")
        page["cursor"] = ""
        return httpx.Response(200, json=page)

    c = make_client(handler)
    assert list(c.trades())
    assert n["c"] == 3


def test_no_retry_on_404() -> None:
    n = {"c": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        n["c"] += 1
        return httpx.Response(404)

    c = make_client(handler)
    with pytest.raises(httpx.HTTPStatusError):
        list(c.trades())
    assert n["c"] == 1
