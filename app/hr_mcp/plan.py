"""Whether the tenant's AI plan includes the MCP connection (the proxy's answer to GET /v1/me, see ai_client).

This is a display gate only: the admin page shows "not in your plan" and the MCP token issue is refused with it. The
public gateway is the real lock.

The answer is kept in this process for 300 seconds. When a refresh fails, the last known answer is kept (at any age),
and a failing proxy is asked again at most every 30 seconds. If there has never been an answer, the answer is False.
A change of the assistant's URL or key drops the old answer, because it belongs to another tenant. Callers share one
lock, so a refresh runs once even when several requests ask at the same moment."""

from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import dataclass

from ai_client.client import ProxyClient, ProxyError
from assistant import config as assistant_config
from assistant.providers import proxy_url_of

ANSWER_SECONDS = 300.0
RETRY_SECONDS = 30.0


@dataclass
class _State:
    source: str = ""  # a digest of the URL and key the answer belongs to; the key itself is not kept
    answer: bool | None = None  # None = never answered
    fresh_until: float = 0.0  # the answer is used without asking the proxy until this time
    retry_at: float = 0.0  # after a failed refresh, the proxy is not asked again before this time


_state = _State()
_lock = threading.Lock()


def _fetch_entitlements(url: str, key: str, timeout: int) -> bool:
    return ProxyClient(url, key, timeout).entitlements()


def _digest(url: str, key: str) -> str:
    return hashlib.sha256(f"{url}\n{key}".encode()).hexdigest()


def reset_cache() -> None:
    """Forget the answer and the retry time (for tests)."""
    global _state
    with _lock:
        _state = _State()


def ai_connection_in_plan(now: float | None = None) -> bool:
    """True when the tenant's plan includes the MCP connection. `now` is a monotonic clock reading in seconds (tests
    pass it; the default is time.monotonic())."""
    cfg = assistant_config.current()
    url = proxy_url_of(cfg).rstrip("/")
    key = cfg.api_key.strip()
    if not url or not key:
        return False
    at = time.monotonic() if now is None else now
    source = _digest(url, key)
    with _lock:
        if _state.source != source:
            _state.source = source
            _state.answer = None
            _state.fresh_until = 0.0
            _state.retry_at = 0.0
        if _state.answer is not None and at < _state.fresh_until:
            return _state.answer
        if at < _state.retry_at:
            return bool(_state.answer)
        try:
            answer = _fetch_entitlements(url, key, cfg.timeout)
        except (ProxyError, ValueError):
            # A failed refresh keeps the last known answer; the message is not kept (it could name the key or URL).
            _state.retry_at = at + RETRY_SECONDS
            return bool(_state.answer)
        _state.answer = answer
        _state.fresh_until = at + ANSWER_SECONDS
        return answer
