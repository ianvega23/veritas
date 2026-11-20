"""Seed the watchlist: markets naming a listed company, plus a random baseline.

Streams every open market from each venue, keeps only matches (and a reservoir sample of
baseline markets) so the full universe never has to fit in the database.

Usage: python -m jobs.seed_watchlist [--baseline 500] [--max-per-venue N]
"""

import argparse
import random
from collections.abc import Iterator
from itertools import islice

import structlog

from veritas import db
from veritas.ingest.upsert import add_to_watchlist, upsert_markets
from veritas.matching.companies import CompanyMatcher
from veritas.venues.kalshi import KalshiClient
from veritas.venues.models import MarketRecord
from veritas.venues.polymarket import PolymarketGammaClient

log = structlog.get_logger()


def select_markets(
    markets: Iterator[MarketRecord], matcher: CompanyMatcher, baseline: int, rng: random.Random
) -> tuple[list[tuple[MarketRecord, str]], list[MarketRecord]]:
    """Return ([(market, company)], baseline sample). Matched markets are not baseline."""
    matched: list[tuple[MarketRecord, str]] = []
    sample: list[MarketRecord] = []
    seen = 0
    for m in markets:
        hits = matcher.match(f"{m.title}\n{m.rules_text or ''}")
        if hits:
            matched.append((m, hits[0]))
            continue
        seen += 1
        if len(sample) < baseline:
            sample.append(m)
        else:
            j = rng.randrange(seen)
            if j < baseline:
                sample[j] = m
    return matched, sample


def run(baseline: int = 500, max_per_venue: int | None = None) -> None:
    matcher = CompanyMatcher.load()
    rng = random.Random(20261119)
    sources = {
        "kalshi": KalshiClient().markets(status="open", mve_filter="exclude"),
        "polymarket": PolymarketGammaClient().markets(closed="false"),
    }
    with db.connect() as conn:
        for venue, stream in sources.items():
            if max_per_venue:
                stream = islice(stream, max_per_venue)
            matched, sample = select_markets(stream, matcher, baseline, rng)
            upsert_markets(conn, [m for m, _ in matched] + sample)
            add_to_watchlist(
                conn,
                [(m.venue_id, m.venue_market_id, f"company:{c}") for m, c in matched]
                + [(m.venue_id, m.venue_market_id, "baseline") for m in sample],
            )
            log.info("watchlist_seeded", venue=venue, matched=len(matched), baseline=len(sample))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", type=int, default=500)
    ap.add_argument("--max-per-venue", type=int, default=None)
    a = ap.parse_args()
    run(a.baseline, a.max_per_venue)
