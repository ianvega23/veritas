"""Venue-neutral records that every venue client normalizes into."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class EventRecord(BaseModel):
    venue_id: str
    venue_event_id: str
    series_id: str | None = None
    title: str | None = None
    category: str | None = None


class MarketRecord(BaseModel):
    venue_id: str
    venue_market_id: str
    event_id: str | None = None
    title: str
    rules_text: str | None = None
    close_time: datetime | None = None
    resolved_at: datetime | None = None
    outcome: str | None = None


class TradeRecord(BaseModel):
    venue_id: str
    venue_market_id: str
    venue_trade_id: str
    ts: datetime
    price: Decimal  # YES price, 0 to 1
    size: Decimal
    side: str | None = None
    wallet: str | None = None  # None on Kalshi: no trader identities
    tx_hash: str | None = None
