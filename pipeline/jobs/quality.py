"""Daily data-quality checks. Failures are logged, sent to Sentry if SENTRY_DSN is set, and exit 1.

Checks: no duplicate trades; prices between 0 and 1; no open markets missing rules text;
trade counts for the last 24h within 3x of the prior 7-day daily average.

Usage: python -m jobs.quality
"""

import os
import sys
from dataclasses import dataclass

import psycopg
import sentry_sdk
import structlog

from veritas import db

log = structlog.get_logger()

RATIO = 3.0


@dataclass(frozen=True)
class Check:
    name: str
    sql: str  # returns one row per violation


CHECKS = (
    Check(
        "duplicate_trades",
        "select venue_id, venue_trade_id from trades"
        " group by venue_id, venue_trade_id, ts having count(*) > 1",
    ),
    Check("price_out_of_range", "select id from trades where price < 0 or price > 1"),
    Check(
        "open_markets_missing_rules",
        "select id from markets"
        " where resolved_at is null and (rules_text is null or btrim(rules_text) = '')"
        " and (close_time is null or close_time > now())",
    ),
)

VOLUME_SQL = """
select venue_id,
       count(*) filter (where ts > now() - interval '1 day') as last_day,
       count(*) filter (where ts <= now() - interval '1 day') / 7.0 as daily_avg
from trades
where ts > now() - interval '8 days'
group by venue_id
"""


def volume_anomalies(rows: list[tuple[str, int, float]], ratio: float = RATIO) -> list[str]:
    """Venues whose last-day trade count is more than ratio x above or below the 7-day average.

    Venues with no history (average of 0) are skipped: nothing to compare against yet.
    """
    bad = []
    for venue, last_day, avg in rows:
        avg = float(avg)
        if avg <= 0:
            continue
        if last_day > avg * ratio or last_day < avg / ratio:
            bad.append(venue)
    return sorted(bad)


def failures(conn: psycopg.Connection) -> list[str]:
    out: list[str] = []
    with conn.cursor() as cur:
        for check in CHECKS:
            cur.execute(check.sql)
            n = len(cur.fetchall())
            if n:
                out.append(f"{check.name}: {n} rows")
        cur.execute(VOLUME_SQL)
        out += [f"trade_volume_anomaly: {v}" for v in volume_anomalies(cur.fetchall())]
    return out


def run() -> int:
    if dsn := os.environ.get("SENTRY_DSN"):
        sentry_sdk.init(dsn=dsn)
    with db.connect() as conn:
        bad = failures(conn)
    for msg in bad:
        log.error("quality_check_failed", detail=msg)
        sentry_sdk.capture_message(f"data quality: {msg}", level="error")
    if not bad:
        log.info("quality_ok")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(run())
