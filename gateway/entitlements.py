"""MCP entitlements for the gateway: which tenants may use /api/mcp, read from the AI proxy.

The AI proxy owns the switch (a plan's MCP ability plus a per-tenant override). The gateway keeps a snapshot of
it, refreshed in the background, and answers from that snapshot only. ``allowed`` never touches the network, so a
request is never blocked on the proxy.

Fail closed: a slug missing from the snapshot is off; before the first successful load everything is off; and
when refreshes have failed for longer than ``max_stale_seconds`` everything is off again. A failed refresh keeps
the last good snapshot. Nothing in this module logs the token or the URL.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from typing import Any

import httpx2

logger = logging.getLogger("gateway.entitlements")

ENTITLEMENTS_PATH = "/v1/entitlements"
DEFAULT_REFRESH_SECONDS = 60
DEFAULT_MAX_STALE_SECONDS = 86400
DEFAULT_FETCH_TIMEOUT = 5.0
# The largest proxy reply read. A real reply is a few hundred bytes per tenant; this only stops a runaway body.
MAX_REPLY_BYTES = 1024 * 1024


class EntitlementCache:
    """The last good answer from the proxy, plus when it was loaded. ``fetch`` returns {slug: mcp_enabled}."""

    def __init__(
        self,
        fetch: Callable[[], dict[str, bool]],
        refresh_seconds: float = DEFAULT_REFRESH_SECONDS,
        max_stale_seconds: float = DEFAULT_MAX_STALE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._fetch = fetch
        self.refresh_seconds = refresh_seconds
        self.max_stale_seconds = max_stale_seconds
        self._clock = clock
        self._snapshot: dict[str, bool] = {}
        self._loaded_at: float | None = None

    def refresh(self) -> bool:
        """Fetch a new snapshot. True on success. On any failure the old snapshot stays and a warning is logged.

        Only the exception's class name is logged: its text may contain the URL or the token.
        """
        try:
            data = self._fetch()
        except Exception as exc:
            logger.warning("entitlements refresh failed (%s); keeping the last good snapshot", type(exc).__name__)
            return False
        self._snapshot = dict(data)
        self._loaded_at = self._clock()
        return True

    def allowed(self, slug: str) -> bool:
        """True only if the snapshot is loaded, not expired, and says this slug may use MCP. Never does I/O."""
        if self._loaded_at is None:
            return False
        if self._clock() - self._loaded_at > self.max_stale_seconds:
            return False
        return self._snapshot.get(slug, False) is True

    async def run(self) -> None:
        """Refresh every ``refresh_seconds``, forever. The fetch runs in a thread so the event loop is not blocked.

        It sleeps first: the caller refreshes once before serving (the gateway does this in its lifespan).
        Cancelling the task stops it. A failed refresh is logged and the loop goes on.
        """
        while True:
            await asyncio.sleep(self.refresh_seconds)
            await asyncio.to_thread(self.refresh)


def parse_entitlements(body: Any) -> dict[str, bool]:
    """Read {"tenants": {"<slug>": {"mcp": bool}}} and return {slug: bool}.

    Keys other than "tenants" (top level) and "mcp" (per tenant) are ignored, so a future proxy field does not
    break refresh. Anything else raises ValueError. The message never includes the reply's contents.
    """
    if not isinstance(body, dict) or "tenants" not in body:
        raise ValueError("entitlements reply has the wrong shape")
    tenants = body["tenants"]
    if not isinstance(tenants, dict):
        raise ValueError("entitlements reply has the wrong shape")
    result: dict[str, bool] = {}
    for slug, entry in tenants.items():
        if not isinstance(slug, str) or not isinstance(entry, dict) or "mcp" not in entry:
            raise ValueError("entitlements reply has the wrong shape")
        mcp = entry["mcp"]
        if not isinstance(mcp, bool):
            raise ValueError("entitlements reply has the wrong shape")
        result[slug] = mcp
    return result


def http_fetch(
    url: str,
    token: str,
    timeout: float = DEFAULT_FETCH_TIMEOUT,
    transport: httpx2.BaseTransport | None = None,
) -> dict[str, bool]:
    """GET the proxy's entitlements with the bearer token and return {slug: mcp_enabled}.

    Redirects are not followed. Any status other than 200, a reply over MAX_REPLY_BYTES (1 MiB), a non-JSON body or
    a wrong shape raises ValueError. The token and the URL are kept out of every exception message.
    """
    with httpx2.Client(timeout=timeout, follow_redirects=False, transport=transport) as client:
        with client.stream("GET", url, headers={"Authorization": f"Bearer {token}"}) as response:
            if response.status_code != 200:
                raise ValueError(f"entitlements endpoint answered HTTP {response.status_code}")
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > MAX_REPLY_BYTES:
                    raise ValueError("entitlements reply is larger than 1 MiB")
                chunks.append(chunk)
    try:
        body = json.loads(b"".join(chunks))
    except ValueError:
        raise ValueError("entitlements reply is not JSON") from None
    return parse_entitlements(body)
