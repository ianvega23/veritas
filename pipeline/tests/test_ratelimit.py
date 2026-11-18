from veritas.venues.ratelimit import TokenBucket


def test_bucket_waits_when_empty() -> None:
    now = [0.0]
    slept: list[float] = []

    def sleep(s: float) -> None:
        slept.append(s)
        now[0] += s

    b = TokenBucket(rate_per_sec=2, capacity=2, clock=lambda: now[0], sleep=sleep)
    b.acquire()
    b.acquire()
    assert slept == []
    b.acquire()  # empty: must wait 0.5s for one token at 2/sec
    assert slept == [0.5]
