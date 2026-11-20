from datetime import UTC, datetime, timedelta

from jobs.freshness import stale
from jobs.quality import volume_anomalies

NOW = datetime(2026, 12, 2, 12, tzinfo=UTC)


def test_stale_flags_old_and_missing() -> None:
    stats = {
        ("kalshi", "trades"): NOW - timedelta(minutes=5),
        ("polymarket", "trades"): NOW - timedelta(hours=2),
        ("kalshi", "markets"): None,
    }
    assert stale(stats, NOW) == [("kalshi", "markets"), ("polymarket", "trades")]


def test_stale_empty_when_all_fresh() -> None:
    assert stale({("kalshi", "trades"): NOW - timedelta(minutes=59)}, NOW) == []


def test_volume_anomalies_within_3x() -> None:
    rows = [("kalshi", 100, 50.0), ("polymarket", 10, 50.0), ("new", 5, 0.0), ("ok", 140, 50.0)]
    # kalshi 2x ok; polymarket 5x below; new has no history; ok under 3x
    assert volume_anomalies(rows) == ["polymarket"]
    assert volume_anomalies([("v", 200, 50.0)]) == ["v"]
