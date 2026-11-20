"""SEC EDGAR "latest filings" Atom feed.

SEC requires a User-Agent with contact details and asks for under 10 requests a second. The
contact comes from SEC_CONTACT_EMAIL so it is never written into code or git history.
"""

import os
import xml.etree.ElementTree as ET
from datetime import datetime

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from veritas.feeds.models import FeedItem

URL = "https://www.sec.gov/cgi-bin/browse-edgar"
ATOM = "{http://www.w3.org/2005/Atom}"


def user_agent() -> str:
    email = os.environ.get("SEC_CONTACT_EMAIL")
    if not email:
        raise RuntimeError("Set SEC_CONTACT_EMAIL (SEC fair-access policy needs a contact)")
    return f"Veritas {email}"


def parse(xml_text: str) -> list[FeedItem]:
    items = []
    for e in ET.fromstring(xml_text).iter(f"{ATOM}entry"):
        id_ = e.findtext(f"{ATOM}id") or ""
        acc = id_.split("accession-number=")[-1]
        updated = e.findtext(f"{ATOM}updated")
        if not acc or not updated:
            continue
        link = e.find(f"{ATOM}link")
        cat = e.find(f"{ATOM}category")
        items.append(
            FeedItem(
                source="edgar",
                source_id=acc,
                published_at=datetime.fromisoformat(updated),
                title=e.findtext(f"{ATOM}title") or "",
                url=link.get("href") if link is not None else None,
                form_type=cat.get("term") if cat is not None else None,
            )
        )
    return items


class EdgarClient:
    def __init__(self, client: httpx.Client | None = None) -> None:
        self.client = client or httpx.Client(timeout=30, headers={"User-Agent": user_agent()})

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10), reraise=True)
    def latest(self, form_type: str = "", count: int = 100) -> list[FeedItem]:
        params: dict[str, str | int] = {
            "action": "getcurrent",
            "type": form_type,
            "count": count,
            "output": "atom",
        }
        r = self.client.get(URL, params=params)
        r.raise_for_status()
        return parse(r.text)
