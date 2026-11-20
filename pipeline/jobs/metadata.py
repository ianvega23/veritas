"""Metadata job: pull events and markets (with full rules text) from each venue into Postgres.

Usage: python -m jobs.metadata [--limit N]   (limit = max markets per venue, for dry runs)
"""

import argparse
from collections.abc import Iterator
from itertools import islice

import structlog

from veritas import db
from veritas.ingest.upsert import upsert_events, upsert_markets
from veritas.venues.kalshi import KalshiClient
from veritas.venues.polymarket import PolymarketGammaClient

log = structlog.get_logger()


def _cap[T](items: Iterator[T], limit: int | None) -> Iterator[T]:
    return islice(items, limit) if limit else items


def run(limit: int | None = None) -> dict[str, int]:
    counts: dict[str, int] = {}
    kalshi = KalshiClient()
    gamma = PolymarketGammaClient()
    with db.connect() as conn:
        for name, events, markets in (
            (
                "kalshi",
                kalshi.events(status="open"),
                kalshi.markets(status="open", mve_filter="exclude"),
            ),
            (
                "polymarket",
                gamma.events(closed="false"),
                gamma.markets(closed="false"),
            ),
        ):
            e = upsert_events(conn, _cap(events, limit))
            m = upsert_markets(conn, _cap(markets, limit))
            counts[name] = m
            log.info("metadata_synced", venue=name, events=e, markets=m)
    return counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    run(ap.parse_args().limit)
