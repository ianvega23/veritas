from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from veritas.feeds import edgar, news

FIX = Path(__file__).parent / "fixtures"


def test_edgar_parse() -> None:
    items = edgar.parse((FIX / "edgar_latest.xml").read_text())
    assert [i.source_id for i in items] == ["0000111111-26-000001", "0000222222-26-000002"]
    first = items[0]
    assert first.form_type == "8-K"
    assert first.published_at == datetime(2026, 12, 2, 21, 5, 11, tzinfo=UTC)
    assert first.published_at.utcoffset() == timedelta(hours=-5)
    assert first.url and first.url.endswith("-index.htm")


def test_edgar_requires_contact(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SEC_CONTACT_EMAIL", raising=False)
    with pytest.raises(RuntimeError):
        edgar.user_agent()
    monkeypatch.setenv("SEC_CONTACT_EMAIL", "ops@example.com")
    assert edgar.user_agent() == "Veritas ops@example.com"


def test_news_parse() -> None:
    items = news.parse((FIX / "news_search.xml").read_text())
    assert len(items) == 1
    assert items[0].source == "news"
    assert items[0].source_id == "CBMiabc123"
    assert items[0].published_at == datetime(2026, 12, 2, 15, 30, tzinfo=UTC)


def test_news_query() -> None:
    assert news.query_for(["Tesla", "Nvidia"]) == '"Tesla" OR "Nvidia"'
