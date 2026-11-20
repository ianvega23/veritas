"""Normalized filing / news record."""

from datetime import datetime

from pydantic import BaseModel


class FeedItem(BaseModel):
    source: str  # 'edgar' | 'news'
    source_id: str
    published_at: datetime
    title: str
    url: str | None = None
    form_type: str | None = None
