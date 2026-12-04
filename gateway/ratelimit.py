"""Per-key fixed-window request limiter for the gateway (used for /api/mcp).

Each key gets one window of 60 seconds that starts at its first counted request. Up to ``per_minute`` requests
are allowed in a window; the next one is refused with the seconds left until the window ends. A limit of 0 turns
the limiter off. The limiter keeps only a window start and a count per key. Expired windows are dropped as time
passes. With ``max_keys`` set, the limiter holds at most that many keys: when it is full it drops the expired
ones, and a new key that still does not fit is refused rather than growing the table. It never sees a request
body or a header.

Not thread-safe: ``allow`` has no ``await`` and is called only from the event loop, so it runs to completion.
Call it from one thread only, or add a lock first.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable

WINDOW_SECONDS = 60.0
# Expired windows are swept at most this often, so the table is not scanned on every request.
PRUNE_EVERY_SECONDS = 1.0


class FixedWindowLimiter:
    def __init__(
        self,
        per_minute: int,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = 0,
    ) -> None:
        if per_minute < 0:
            raise ValueError("per_minute must be 0 or more")
        if max_keys < 0:
            raise ValueError("max_keys must be 0 or more (0 = no bound)")
        self._limit = per_minute
        self._clock = clock
        self._max_keys = max_keys
        self._windows: dict[str, tuple[float, int]] = {}
        self._last_prune = float("-inf")

    def allow(self, key: str) -> tuple[bool, int]:
        """Count one request for ``key``. Return (allowed, seconds until the window resets; 0 when allowed)."""
        if self._limit == 0:
            return True, 0
        now = self._clock()
        if key not in self._windows and self._max_keys and len(self._windows) >= self._max_keys:
            self._prune(now, force=True)
            if len(self._windows) >= self._max_keys:
                return False, int(WINDOW_SECONDS)
        self._prune(now)
        start, count = self._windows.get(key, (now, 0))
        if now - start >= WINDOW_SECONDS:
            start, count = now, 0
        if count >= self._limit:
            self._windows[key] = (start, count)
            return False, max(1, math.ceil(start + WINDOW_SECONDS - now))
        self._windows[key] = (start, count + 1)
        return True, 0

    def _prune(self, now: float, force: bool = False) -> None:
        if not force and now - self._last_prune < PRUNE_EVERY_SECONDS:
            return
        self._last_prune = now
        stale = [key for key, (start, _) in self._windows.items() if now - start >= WINDOW_SECONDS]
        for key in stale:
            del self._windows[key]
