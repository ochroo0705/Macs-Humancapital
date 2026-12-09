from __future__ import annotations

import pytest

from gateway.ratelimit import FixedWindowLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_allows_up_to_the_limit_then_refuses() -> None:
    limiter = FixedWindowLimiter(3, clock=FakeClock())

    results = [limiter.allow("acme") for _ in range(4)]

    assert [allowed for allowed, _ in results] == [True, True, True, False]
    assert results[0][1] == 0
    refused_retry = results[3][1]
    assert isinstance(refused_retry, int)
    assert 1 <= refused_retry <= 60


def test_retry_after_counts_down_to_the_window_end() -> None:
    clock = FakeClock()
    limiter = FixedWindowLimiter(1, clock=clock)
    limiter.allow("acme")
    clock.now += 45

    allowed, retry = limiter.allow("acme")

    assert allowed is False
    assert retry == 15


def test_window_resets_after_a_minute() -> None:
    clock = FakeClock()
    limiter = FixedWindowLimiter(2, clock=clock)
    assert limiter.allow("acme")[0] is True
    assert limiter.allow("acme")[0] is True
    assert limiter.allow("acme")[0] is False

    clock.now += 60

    assert limiter.allow("acme") == (True, 0)
    assert limiter.allow("acme") == (True, 0)
    assert limiter.allow("acme")[0] is False


def test_keys_are_independent() -> None:
    limiter = FixedWindowLimiter(1, clock=FakeClock())

    assert limiter.allow("acme") == (True, 0)
    assert limiter.allow("acme")[0] is False
    assert limiter.allow("beta") == (True, 0)


def test_zero_means_off() -> None:
    limiter = FixedWindowLimiter(0, clock=FakeClock())

    assert all(limiter.allow("acme") == (True, 0) for _ in range(1000))


def test_negative_limit_is_refused() -> None:
    with pytest.raises(ValueError):
        FixedWindowLimiter(-1, clock=FakeClock())


def test_stale_windows_are_pruned() -> None:
    clock = FakeClock()
    limiter = FixedWindowLimiter(5, clock=clock)
    limiter.allow("acme")
    limiter.allow("beta")
    clock.now += 61

    limiter.allow("gamma")

    assert set(limiter._windows) == {"gamma"}


def test_bounded_table_refuses_a_new_key_when_full() -> None:
    clock = FakeClock()
    limiter = FixedWindowLimiter(5, clock=clock, max_keys=2)
    assert limiter.allow("a") == (True, 0)
    assert limiter.allow("b") == (True, 0)

    assert limiter.allow("c") == (False, 60)
    assert set(limiter._windows) == {"a", "b"}
    # A key that is already held is still counted, so the table never grows past the bound.
    assert limiter.allow("a") == (True, 0)


def test_full_table_drops_expired_windows_before_refusing() -> None:
    clock = FakeClock()
    limiter = FixedWindowLimiter(5, clock=clock, max_keys=2)
    limiter.allow("a")
    limiter.allow("b")
    clock.now += 61

    assert limiter.allow("c") == (True, 0)
    assert set(limiter._windows) == {"c"}


def test_zero_bound_means_no_bound() -> None:
    limiter = FixedWindowLimiter(5, clock=FakeClock(), max_keys=0)

    assert all(limiter.allow(f"k{i}")[0] for i in range(100))
    assert len(limiter._windows) == 100


def test_negative_bound_is_refused() -> None:
    with pytest.raises(ValueError):
        FixedWindowLimiter(5, clock=FakeClock(), max_keys=-1)
