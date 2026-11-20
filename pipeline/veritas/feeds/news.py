"""News via Google News RSS search (free, no key). Items carry the publisher's publish time."""

import xml.etree.ElementTree as ET
from collections.abc import Iterable
from email.utils import parsedate_to_datetime

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from veritas.feeds.models import FeedItem

URL = "https://news.google.com/rss/search"


def query_for(names: Iterable[str]) -> str:
    """One OR-query for several company names."""
    return " OR ".join(f'"{n}"' for n in names)


def parse(xml_text: str) -> list[FeedItem]:
    items = []
    for it in ET.fromstring(xml_text).iter("item"):
        guid = it.findtext("guid") or it.findtext("link")
        pub = it.findtext("pubDate")
        if not guid or not pub:
            continue
        items.append(
            FeedItem(
                source="news",
                source_id=guid,
                published_at=parsedate_to_datetime(pub),
                title=it.findtext("title") or "",
                url=it.findtext("link"),
            )
        )
    return items


class NewsClient:
    def __init__(self, client: httpx.Client | None = None) -> None:
        self.client = client or httpx.Client(timeout=30, headers={"User-Agent": "Veritas"})

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10), reraise=True)
    def search(self, query: str, when: str = "1d") -> list[FeedItem]:
        params = {"q": f"{query} when:{when}", "hl": "en-US", "gl": "US", "ceid": "US:en"}
        r = self.client.get(URL, params=params)
        r.raise_for_status()
        return parse(r.text)
