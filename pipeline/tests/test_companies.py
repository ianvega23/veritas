import random
from collections.abc import Iterator

from jobs.seed_watchlist import select_markets
from veritas.matching.companies import CompanyMatcher
from veritas.venues.models import MarketRecord


def matcher() -> CompanyMatcher:
    return CompanyMatcher(
        [
            {"name": "Apple", "aliases": ["iPhone"], "exact": True},
            {"name": "Nvidia", "aliases": ["NVDA"]},
        ]
    )


def test_exact_names_are_case_sensitive() -> None:
    m = matcher()
    assert m.match("Will Apple launch a folding phone?") == ["Apple"]
    assert m.match("Will the apple harvest fail?") == []
    assert m.match("Will iPhone 18 launch?") == ["Apple"]


def test_word_boundaries_and_case_insensitive() -> None:
    m = matcher()
    assert m.match("nvidia closes above $200") == ["Nvidia"]
    assert m.match("NVDAX token") == []


def mk(i: int, title: str) -> MarketRecord:
    return MarketRecord(venue_id="kalshi", venue_market_id=f"M{i}", title=title)


def test_select_markets_keeps_matches_and_samples_baseline() -> None:
    def stream() -> Iterator[MarketRecord]:
        yield mk(0, "Will Nvidia hit $300?")
        for i in range(1, 51):
            yield mk(i, f"Weather event {i}")

    matched, sample = select_markets(stream(), matcher(), 10, random.Random(1))
    assert [c for _, c in matched] == ["Nvidia"]
    assert len(sample) == 10
    assert all("Nvidia" not in m.title for m in sample)
