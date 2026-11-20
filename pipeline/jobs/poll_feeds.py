"""Filings and news poller: EDGAR latest filings plus news for the curated company list.

Usage: python -m jobs.poll_feeds edgar|news
Env: DATABASE_URL, SEC_CONTACT_EMAIL (edgar only)

Company names are never logged (repo rule), only counts.
"""

import sys
import time
from itertools import batched

import structlog

from veritas import db
from veritas.feeds import news
from veritas.feeds.edgar import EdgarClient
from veritas.feeds.models import FeedItem
from veritas.feeds.news import NewsClient
from veritas.ingest.upsert import upsert_feed_items
from veritas.matching.companies import CompanyMatcher

log = structlog.get_logger()

NAMES_PER_QUERY = 10
PAUSE_SECONDS = 1.0  # be polite between news requests


def fetch(source: str) -> list[FeedItem]:
    if source == "edgar":
        return EdgarClient().latest()
    items: list[FeedItem] = []
    client = NewsClient()
    for group in batched(CompanyMatcher.load().names, NAMES_PER_QUERY):
        items += client.search(news.query_for(group))
        time.sleep(PAUSE_SECONDS)
    return items


def run(source: str) -> int:
    items = fetch(source)
    with db.connect() as conn:
        n = upsert_feed_items(conn, items)
    log.info("feed_polled", source=source, items=n)
    return n


if __name__ == "__main__":
    run(sys.argv[1])
