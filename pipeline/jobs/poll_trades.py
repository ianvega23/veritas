"""Trade poller job.

Usage: python -m jobs.poll_trades kalshi|polymarket
"""

import sys
from datetime import UTC, datetime

import structlog

from veritas import db
from veritas.ingest.poller import poll_kalshi, poll_polymarket
from veritas.venues.kalshi import KalshiClient
from veritas.venues.polymarket import PolymarketDataClient

log = structlog.get_logger()


def _poll(conn, venue: str) -> int:  # type: ignore[no-untyped-def]
    if venue == "kalshi":
        return poll_kalshi(conn, KalshiClient())
    return poll_polymarket(conn, PolymarketDataClient())


def run(venue: str) -> int:
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "insert into ingest_runs (job, venue_id) values ('poll_trades', %s) returning id",
                (venue,),
            )
            row = cur.fetchone()
            assert row is not None
            run_id = row[0]
        conn.commit()
        rows, err = 0, None
        try:
            rows = _poll(conn, venue)
        except Exception as e:  # recorded, then re-raised so the workflow fails visibly
            conn.rollback()
            err = type(e).__name__
            raise
        finally:
            with conn.cursor() as cur:
                cur.execute(
                    "update ingest_runs set finished_at = %s, rows = %s, errors = %s,"
                    " error_text = %s where id = %s",
                    (datetime.now(UTC), rows, 1 if err else 0, err, run_id),
                )
            conn.commit()
    log.info("trades_polled", venue=venue, rows=rows)
    return rows


if __name__ == "__main__":
    run(sys.argv[1])
