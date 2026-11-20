"""Freshness monitor (hourly): flag venues whose newest trade or market update is over 1h old.

Dead-man's switch: the Better Stack heartbeat URL is pinged only when everything is fresh, so a
stale venue (or this job failing) makes Better Stack page the phone. Also exits non-zero.

Usage: python -m jobs.freshness
Env: DATABASE_URL, FRESHNESS_HEARTBEAT_URL (optional)
"""

import os
import sys
import urllib.request
from datetime import UTC, datetime, timedelta

import psycopg
import structlog

from veritas import db

log = structlog.get_logger()

MAX_AGE = timedelta(hours=1)
# Venues whose trades we poll. Polymarket US is market-level only, so it has no trade check.
TRADE_VENUES = ("kalshi", "polymarket")
MARKET_VENUES = ("kalshi", "polymarket", "polymarket_us")


def newest(conn: psycopg.Connection) -> dict[tuple[str, str], datetime | None]:
    """Newest timestamp per (venue, 'trades'|'markets')."""
    out: dict[tuple[str, str], datetime | None] = {}
    with conn.cursor() as cur:
        # Only look at recent trades so the query can use the ts partitions.
        cur.execute(
            "select venue_id, max(ts) from trades where ts > now() - interval '2 days'"
            " group by venue_id"
        )
        trades: dict[str, datetime] = dict(cur.fetchall())
        cur.execute("select venue_id, max(updated_at) from markets group by venue_id")
        markets: dict[str, datetime] = dict(cur.fetchall())
    for v in TRADE_VENUES:
        out[(v, "trades")] = trades.get(v)
    for v in MARKET_VENUES:
        out[(v, "markets")] = markets.get(v)
    return out


def stale(
    stats: dict[tuple[str, str], datetime | None], now: datetime, max_age: timedelta = MAX_AGE
) -> list[tuple[str, str]]:
    """Keys whose newest row is older than max_age (or missing entirely)."""
    return sorted(k for k, ts in stats.items() if ts is None or now - ts > max_age)


def run() -> int:
    with db.connect() as conn:
        stats = newest(conn)
    bad = stale(stats, datetime.now(UTC))
    for venue, kind in bad:
        log.error("venue_stale", venue=venue, kind=kind)
    if bad:
        return 1
    url = os.environ.get("FRESHNESS_HEARTBEAT_URL")
    if url:
        urllib.request.urlopen(url, timeout=10)  # noqa: S310
    log.info("all_fresh")
    return 0


if __name__ == "__main__":
    sys.exit(run())
