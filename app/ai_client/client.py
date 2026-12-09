"""The client for the central AI proxy (POST {url}/v1/complete).

Plain Python on purpose: no Django import, so the HR app and autoservice share this module. One attempt per call, no
retry. The key is never put into an exception message, and failures are raised outside any except block with
`from None`, so no traceback chains the key (the same rule as app/assistant/providers.py).
"""

from __future__ import annotations

import http.client
import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

USER_AGENT = "MACSHumanCapital-ai-client/1"
PostFn = Callable[[str, bytes, dict[str, str], int], tuple[int, bytes]]
GetFn = Callable[[str, dict[str, str], int], tuple[int, bytes]]
# ValueError covers what http.client raises for a bad header (for example a CR or LF in the key) and the UnicodeError
# of a header that cannot be encoded. Those messages can hold the header value, so only the class name is kept.
TRANSPORT_ERRORS = (OSError, http.client.HTTPException, ValueError)
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_NOT_JSON = object()


class ProxyError(Exception):
    """The proxy answered with an error, or its reply was not usable. `code` is the proxy's code, or bad_reply."""

    def __init__(self, code: str, status: int, message: str = "") -> None:
        text = f"{code} (status {status})"
        super().__init__(f"{text}: {message}" if message else text)
        self.code = code
        self.status = status


class LimitReached(ProxyError):
    """The tenant's usage limit is reached (HTTP 429). Do not retry before reset_at."""

    def __init__(self, *, scope: str, measure: str, window: str, reset_at: datetime, message: str = "") -> None:
        super().__init__("limit_reached", 429, message)
        self.scope = scope
        self.measure = measure
        self.window = window
        self.reset_at = reset_at


class ProxyUnavailable(ProxyError):
    """The proxy could not be reached, or did not answer in time (network failure or timeout)."""

    def __init__(self) -> None:
        super().__init__("unavailable", 0, "the AI proxy could not be reached")


@dataclass(frozen=True)
class ProxyReply:
    data: Any
    model: str
    tokens_in: int
    tokens_out: int


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follows a redirect, so the Authorization header cannot reach another host; the 3xx becomes an error."""

    def redirect_request(
        self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> None:
        return None


def _http_post(url: str, body: bytes, headers: dict[str, str], timeout: int) -> tuple[int, bytes]:
    """One HTTPS POST. Returns (status, body) for any HTTP status; transport errors propagate to complete()."""
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")  # noqa: S310 fixed https URL
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=timeout) as resp:
            return int(resp.status), bytes(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, bytes(exc.read())


def _http_get(url: str, headers: dict[str, str], timeout: int) -> tuple[int, bytes]:
    """One HTTPS GET, with the same no-redirect opener as the POST. Any HTTP status comes back as (status, body)."""
    req = urllib.request.Request(url, headers=headers, method="GET")  # noqa: S310 fixed https URL
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=timeout) as resp:
            return int(resp.status), bytes(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, bytes(exc.read())


def _load(raw: bytes) -> Any:
    try:
        return json.loads(raw)
    except (ValueError, RecursionError):
        return _NOT_JSON


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _scrub(text: str, key: str) -> str:
    """The key is removed from any text the proxy sent back, in case a reply echoes it."""
    return text.replace(key, "[redacted]") if key else text


def _reply_from(raw: bytes) -> ProxyReply | None:
    data = _load(raw)
    if not isinstance(data, dict) or "json" not in data:
        return None
    model = data.get("model")
    usage = data.get("usage")
    if not isinstance(model, str) or not isinstance(usage, dict):
        return None
    if not (_is_int(usage.get("in")) and _is_int(usage.get("out"))):
        return None
    return ProxyReply(data=data["json"], model=model, tokens_in=usage["in"], tokens_out=usage["out"])


def _limit_from(data: dict[str, Any], message: str) -> LimitReached | None:
    scope = data.get("scope")
    measure = data.get("measure")
    window = data.get("window")
    reset_text = data.get("reset_at")
    if not (isinstance(scope, str) and isinstance(measure, str) and isinstance(window, str)):
        return None
    if not isinstance(reset_text, str):
        return None
    try:
        reset_at = datetime.fromisoformat(reset_text)
    except ValueError:
        return None
    if reset_at.tzinfo is None:
        return None
    return LimitReached(scope=scope, measure=measure, window=window, reset_at=reset_at, message=message)


def _failure(status: int, raw: bytes, key: str) -> ProxyError:
    """The error for a non-200 answer: the proxy's code and message when the body carries them."""
    data = _load(raw)
    if not isinstance(data, dict) or not isinstance(data.get("code"), str):
        return ProxyError("bad_reply", status)
    code = _scrub(data["code"], key)
    raw_message = data.get("message")
    message = _scrub(raw_message, key) if isinstance(raw_message, str) else ""
    if status == 429 and code == "limit_reached":
        limit = _limit_from(data, message)
        return limit if limit is not None else ProxyError("bad_reply", status)
    return ProxyError(code, status, message)


class ProxyClient:
    """Calls the central AI proxy with one tenant key. One attempt per call; see the module docstring."""

    def __init__(
        self,
        url: str,
        key: str,
        timeout: int,
        post: PostFn | None = None,
        get: GetFn | None = None,
    ) -> None:
        # The messages below never repeat the URL or the key. A control character (CR, LF) in the key would make
        # http.client refuse the header and echo it in its own message, so it is refused here instead.
        key = key.strip()
        url = url.strip().rstrip("/")
        if not url:
            raise ValueError("the AI proxy URL is not set")
        if not key or _CONTROL_CHARS.search(key):
            raise ValueError("the AI proxy key is not valid")
        self._url = url
        self._key = key
        self._timeout = timeout
        self._post: PostFn = post if post is not None else _http_post
        self._get: GetFn = get if get is not None else _http_get

    def complete(
        self,
        alias: str,
        system: str,
        user: str,
        schema: dict[str, Any] | None = None,
        max_tokens: int = 2000,
        product: str = "hr",
    ) -> ProxyReply:
        body = json.dumps(
            {
                "alias": alias,
                "product": product,
                "system": system,
                "user": user,
                "schema": schema,
                "max_tokens": max_tokens,
            },
            ensure_ascii=False,
        ).encode("utf-8")
        headers = {
            "Authorization": "Bearer " + self._key,
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }
        outcome = self._send(body, headers)
        if outcome is None:
            raise ProxyUnavailable() from None
        status, raw = outcome
        if status == 200:
            reply = _reply_from(raw)
            if reply is None:
                raise ProxyError("bad_reply", status) from None
            return reply
        raise _failure(status, raw, self._key) from None

    def entitlements(self) -> bool:
        """Whether the tenant's plan includes the MCP connection: one GET to {url}/v1/me with the tenant's key.
        Any other answer, a bad reply or a transport failure raises (ProxyError or ProxyUnavailable); the message never
        holds the key or the URL."""
        headers = {"Authorization": "Bearer " + self._key, "User-Agent": USER_AGENT}
        outcome: tuple[int, bytes] | None
        try:
            outcome = self._get(f"{self._url}/v1/me", headers, self._timeout)
        except TRANSPORT_ERRORS:
            outcome = None
        if outcome is None:
            raise ProxyUnavailable() from None
        status, raw = outcome
        if status != 200:
            raise _failure(status, raw, self._key) from None
        data = _load(raw)
        if not isinstance(data, dict) or not isinstance(data.get("mcp"), bool):
            raise ProxyError("bad_reply", status) from None
        return bool(data["mcp"])

    def _send(self, body: bytes, headers: dict[str, str]) -> tuple[int, bytes] | None:
        """One attempt. None on a transport failure; the caller raises after this returns."""
        try:
            return self._post(f"{self._url}/v1/complete", body, headers, self._timeout)
        except TRANSPORT_ERRORS:
            return None
