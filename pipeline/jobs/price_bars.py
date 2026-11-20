"""Roll trades into 1-minute and 1-hour price bars. Detection reads bars, not raw trades.

Recomputes every bucket in the lookback window from trades, so late-arriving trades are folded in
and re-running is idempotent. The window starts on an hour boundary so no bucket is partial.

Usage: python -m jobs.price_bars [--lookback-hours 2]
"""

import argparse
from datetime import UTC, datetime, timedelta

import psycopg
import structlog

from veritas import db

log = structlog.get_logger()

BARS_SQL = """
insert into price_bars (market_id, bucket_start, granularity, open, high, low, close, volume)
select market_id,
       date_trunc(%(unit)s, ts),
       %(gran)s,
       (array_agg(price order by ts, id))[1],
       max(price),
       min(price),
       (array_agg(price order by ts desc, id desc))[1],
       sum(size)
from trades
where ts >= %(start)s and ts < %(end)s
group by market_id, date_trunc(%(unit)s, ts)
on conflict (market_id, granularity, bucket_start) do update set
  open = excluded.open, high = excluded.high, low = excluded.low,
  close = excluded.close, volume = excluded.volume
"""

GRANULARITIES = (("minute", "1m"), ("hour", "1h"))


def window(now: datetime, lookback_hours: int) -> tuple[datetime, datetime]:
    """Start (hour-aligned, lookback hours back) and end (the next hour boundary)."""
    hour = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    return hour - timedelta(hours=lookback_hours), hour + timedelta(hours=1)


def build_bars(conn: psycopg.Connection, start: datetime, end: datetime) -> int:
    total = 0
    with conn.cursor() as cur:
        for unit, gran in GRANULARITIES:
            cur.execute(BARS_SQL, {"unit": unit, "gran": gran, "start": start, "end": end})
            total += cur.rowcount
    conn.commit()
    return total


def run(lookback_hours: int = 2) -> int:
    start, end = window(datetime.now(UTC), lookback_hours)
    with db.connect() as conn:
        rows = build_bars(conn, start, end)
    log.info("price_bars_built", rows=rows)
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--lookback-hours", type=int, default=2)
    run(ap.parse_args().lookback_hours)
