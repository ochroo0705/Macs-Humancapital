"""frps registry plugin: decides Login, NewProxy and Ping against the tenant registry.

frps calls ``POST /frp-handler?version=0.0.1&op=<Op>`` on this app (loopback only, see gateway/__main__.py
``GATEWAY_MODE=plugin``) with JSON ``{"version", "op", "content"}``. The answer is HTTP 200 and either
``{"reject": false, "unchange": true}`` or ``{"reject": true, "reject_reason": "<fixed text>"}``.

Why Ping is checked: frps has no "kick client" call, but a refused heartbeat closes the control connection.
A tenant disabled in the registry therefore loses its live tunnel at its next heartbeat, and a re-login is
refused at Login. The real frps v0.72.0 Ping content carries ``user.metas.token``, so Ping is checked like Login.

Rules (every op needs the slug and token of the same tenant; a token only verifies for its own slug):

- Login: ``content.user`` (slug) and ``content.metas.token`` must verify (active tenant).
- NewProxy: ``content.user.user`` and ``content.user.metas.token`` must verify; ``content.subdomain`` and
  ``content.proxy_name`` must equal ``<slug>`` and ``<slug>.<slug>`` (as real frps sends them),
  ``content.proxy_type`` must be ``"http"``, and ``custom_domains`` and ``locations`` must be empty or absent.
- Ping: ``content.user.user`` and ``content.user.metas.token`` must verify. A Ping without the token is refused.

The body must carry an ``op`` equal to the query ``op``. Anything else (unknown op, parse error, missing field,
body over 16 KiB, an unexpected exception) is rejected with a fixed reason. No reply or log line holds a token,
and request bodies are never logged.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from gateway.registry import SLUG_PATTERN, Registry

logger = logging.getLogger("gateway.frp")

PLUGIN_PATH = "/frp-handler"
MAX_BODY_BYTES = 16 * 1024
REASON_REFUSED = "Connection refused by the registry."
REASON_MALFORMED = "Malformed plugin request."
ACCEPT: dict[str, Any] = {"reject": False, "unchange": True}


def _slug(value: object) -> str | None:
    if isinstance(value, str) and SLUG_PATTERN.fullmatch(value):
        return value
    return None


def _token(metas: object) -> str | None:
    if isinstance(metas, dict):
        token = metas.get("token")
        if isinstance(token, str) and token:
            return token
    return None


def _check_login(registry: Registry, content: dict[str, Any]) -> str | None:
    """The validated slug when the Login is accepted, else None."""
    slug = _slug(content.get("user"))
    token = _token(content.get("metas"))
    if slug is None or token is None or not registry.verify_token(slug, token):
        return None
    return slug


def _check_newproxy(registry: Registry, content: dict[str, Any]) -> str | None:
    user = content.get("user")
    if not isinstance(user, dict):
        return None
    slug = _slug(user.get("user"))
    token = _token(user.get("metas"))
    if slug is None or token is None:
        return None
    if content.get("subdomain") != slug or content.get("proxy_name") != f"{slug}.{slug}":
        return None
    if content.get("proxy_type") != "http":
        return None
    if content.get("custom_domains") or content.get("locations"):
        return None
    if not registry.verify_token(slug, token):
        return None
    return slug


def _check_ping(registry: Registry, content: dict[str, Any]) -> str | None:
    user = content.get("user")
    if not isinstance(user, dict):
        return None
    slug = _slug(user.get("user"))
    token = _token(user.get("metas"))
    if slug is None or token is None or not registry.verify_token(slug, token):
        return None
    return slug


_CHECKS: dict[str, Callable[[Registry, dict[str, Any]], str | None]] = {
    "Login": _check_login,
    "NewProxy": _check_newproxy,
    "Ping": _check_ping,
}


def _reject(reason: str) -> dict[str, Any]:
    return {"reject": True, "reject_reason": reason}


def _decide(registry: Registry, query_op: str, body: bytes) -> tuple[dict[str, Any], str | None]:
    """Return (answer, validated slug for the log). Never raises: any failure is a reject."""
    try:
        if query_op not in _CHECKS:
            return _reject(REASON_MALFORMED), None
        frame = json.loads(body)
        if not isinstance(frame, dict):
            return _reject(REASON_MALFORMED), None
        # The body op is required and must agree with the query op; there is no fallback to the query op.
        if frame.get("op") != query_op:
            return _reject(REASON_MALFORMED), None
        content = frame.get("content")
        if not isinstance(content, dict):
            return _reject(REASON_MALFORMED), None
        slug = _CHECKS[query_op](registry, content)
    except Exception:
        # The exception text is not logged or returned: it could hold a token from the request.
        return _reject(REASON_REFUSED), None
    if slug is None:
        return _reject(REASON_REFUSED), None
    return dict(ACCEPT), slug


async def _read_limited(request: Request) -> bytes | None:
    """The body, or None when it is over MAX_BODY_BYTES. The size is checked while streaming, never after parsing."""
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        return None
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_BODY_BYTES:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def create_plugin_app(registry: Registry) -> Starlette:
    """The frps plugin app for ``registry``."""

    async def handle(request: Request) -> Response:
        query_op = request.query_params.get("op", "")
        log_op = query_op if query_op in _CHECKS else "unknown"
        try:
            body = await _read_limited(request)
            if body is None:
                answer, slug = _reject(REASON_MALFORMED), None
            else:
                answer, slug = _decide(registry, query_op, body)
        except Exception:
            answer, slug = _reject(REASON_REFUSED), None
        decision = "reject" if answer.get("reject") else "accept"
        logger.info("frp %s slug=%s decision=%s", log_op, slug or "-", decision)
        return JSONResponse(answer, status_code=200)

    return Starlette(routes=[Route(PLUGIN_PATH, handle, methods=["POST"])])
