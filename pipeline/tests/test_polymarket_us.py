import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx

from veritas.venues.polymarket_us import PolymarketUSClient, yes_price
from veritas.venues.ratelimit import TokenBucket

FIX = Path(__file__).parent / "fixtures" / "polymarket_us"


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))
    return data


def client(body: dict[str, Any]) -> PolymarketUSClient:
    http = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)),
        base_url="https://test",
    )
    return PolymarketUSClient(client=http, limiter=TokenBucket(1000), sleep=lambda s: None)


def test_markets_parsed() -> None:
    raw = load("markets")
    ms = list(client(raw).markets())
    assert len(ms) == len(raw["markets"])
    assert ms[0].venue_id == "polymarket_us"
    assert ms[0].venue_market_id == raw["markets"][0]["slug"]
    assert ms[0].rules_text and ms[0].close_time


def test_yes_price_found_by_label_not_position() -> None:
    # Fixture lists outcomes as ["No","Yes"]; position 0 is NOT yes.
    m = load("markets")["markets"][0]
    assert json.loads(m["outcomes"])[0] == "No"
    assert yes_price(m) == Decimal(json.loads(m["outcomePrices"])[1])


def test_prices_include_book() -> None:
    p = next(iter(client(load("markets")).prices()))
    assert p.best_bid is not None and p.best_ask is not None
    assert p.best_bid <= p.best_ask
    assert p.yes_price is not None


def test_events_parsed() -> None:
    e = next(iter(client(load("events")).events()))
    assert e.venue_id == "polymarket_us" and e.title
