"""Write normalized venue records into Postgres. Idempotent: re-running never duplicates."""

from collections import defaultdict
from collections.abc import Iterable
from itertools import islice

import psycopg

from veritas.feeds.models import FeedItem
from veritas.venues.models import EventRecord, MarketRecord, TradeRecord

BATCH = 100


def _chunks[T](items: Iterable[T], size: int = BATCH) -> Iterable[list[T]]:
    it = iter(items)
    while chunk := list(islice(it, size)):
        yield chunk


def upsert_events(conn: psycopg.Connection, records: Iterable[EventRecord]) -> int:
    n = 0
    with conn.cursor() as cur:
        for chunk in _chunks(records):
            cur.executemany(
                """
                insert into events (venue_id, venue_event_id, series_id, title, category)
                values (%s, %s, %s, %s, %s)
                on conflict (venue_id, venue_event_id) do update set
                  series_id = excluded.series_id,
                  title = excluded.title,
                  category = coalesce(excluded.category, events.category),
                  updated_at = now()
                """,
                [(r.venue_id, r.venue_event_id, r.series_id, r.title, r.category) for r in chunk],
            )
            n += len(chunk)
    conn.commit()
    return n


def upsert_markets(conn: psycopg.Connection, records: Iterable[MarketRecord]) -> int:
    n = 0
    with conn.cursor() as cur:
        for chunk in _chunks(records):
            cur.executemany(
                """
                insert into markets (venue_id, venue_market_id, event_id, title, rules_text,
                                     close_time, resolved_at, outcome)
                values (%s, %s, %s, %s, %s, %s, %s, %s)
                on conflict (venue_id, venue_market_id) do update set
                  event_id = excluded.event_id,
                  title = excluded.title,
                  rules_text = coalesce(excluded.rules_text, markets.rules_text),
                  close_time = excluded.close_time,
                  resolved_at = coalesce(excluded.resolved_at, markets.resolved_at),
                  outcome = coalesce(excluded.outcome, markets.outcome),
                  updated_at = now()
                """,
                [
                    (
                        r.venue_id,
                        r.venue_market_id,
                        r.event_id,
                        r.title,
                        r.rules_text,
                        r.close_time,
                        r.resolved_at,
                        r.outcome,
                    )
                    for r in chunk
                ],
            )
            n += len(chunk)
    conn.commit()
    return n


def insert_trades(conn: psycopg.Connection, records: Iterable[TradeRecord]) -> tuple[int, int]:
    """Insert trades, ignoring duplicates. Returns (rows sent, skipped for unknown market)."""
    sent = skipped = 0
    with conn.cursor() as cur:
        for chunk in _chunks(records):
            by_venue: dict[str, set[str]] = defaultdict(set)
            for r in chunk:
                by_venue[r.venue_id].add(r.venue_market_id)
            ids: dict[tuple[str, str], int] = {}
            for venue, mids in by_venue.items():
                cur.execute(
                    "select venue_market_id, id from markets"
                    " where venue_id = %s and venue_market_id = any(%s)",
                    (venue, sorted(mids)),
                )
                for mid, pk in cur.fetchall():
                    ids[(venue, mid)] = pk
            rows = []
            for r in chunk:
                pk = ids.get((r.venue_id, r.venue_market_id))
                if pk is None:
                    skipped += 1
                    continue
                rows.append(
                    (
                        r.venue_id,
                        pk,
                        r.venue_trade_id,
                        r.ts,
                        r.price,
                        r.size,
                        r.side,
                        r.wallet,
                        r.tx_hash,
                    )
                )
            cur.executemany(
                """
                insert into trades (venue_id, market_id, venue_trade_id, ts, price, size,
                                    side, wallet, tx_hash)
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                on conflict (venue_id, venue_trade_id, ts) do nothing
                """,
                rows,
            )
            sent += len(rows)
    conn.commit()
    return sent, skipped


def add_to_watchlist(conn: psycopg.Connection, items: Iterable[tuple[str, str, str]]) -> int:
    """items = (venue_id, venue_market_id, reason). Existing watchlist rows are left alone."""
    n = 0
    with conn.cursor() as cur:
        for chunk in _chunks(items):
            cur.executemany(
                """
                insert into watchlist (market_id, reason)
                select id, %s from markets where venue_id = %s and venue_market_id = %s
                on conflict (market_id) do nothing
                """,
                [(reason, venue, mid) for venue, mid, reason in chunk],
            )
            n += len(chunk)
    conn.commit()
    return n


def upsert_feed_items(conn: psycopg.Connection, items: Iterable[FeedItem]) -> int:
    """Insert filings/news, ignoring ones already stored (published_at never changes)."""
    n = 0
    with conn.cursor() as cur:
        for chunk in _chunks(items):
            cur.executemany(
                """
                insert into feed_items (source, source_id, published_at, title, url, form_type)
                values (%s, %s, %s, %s, %s, %s)
                on conflict (source, source_id) do nothing
                """,
                [
                    (i.source, i.source_id, i.published_at, i.title, i.url, i.form_type)
                    for i in chunk
                ],
            )
            n += len(chunk)
    conn.commit()
    return n
