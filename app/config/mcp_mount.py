"""ASGI dispatcher: the MCP app answers /api/mcp, Django answers everything else.

The MCP app runs inside the tenant's own Django process. This module is pure ASGI, so it does not
touch Django or the HR apps: the caller passes in the Django app and, when MCP is enabled, a factory
that builds the MCP app. When the factory is None, /api/mcp is a plain Django request (a 404).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence

from starlette.types import ASGIApp, Message, Receive, Scope, Send

__all__ = ["MCP_INNER_PATH", "MCP_PUBLIC_PATH", "build_application"]

MCP_PUBLIC_PATH = "/api/mcp"
MCP_INNER_PATH = "/mcp"
_MCP_PUBLIC_PATHS = frozenset({MCP_PUBLIC_PATH, MCP_PUBLIC_PATH + "/"})
_REFUSED_METHODS = frozenset({"GET", "DELETE"})


async def _send_json(
    send: Send, status: int, payload: dict[str, str], extra: Sequence[tuple[bytes, bytes]] = ()
) -> None:
    body = json.dumps(payload).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                *extra,
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


async def _answer_lifespan(receive: Receive, send: Send) -> None:
    while True:
        message = await receive()
        if message["type"] == "lifespan.startup":
            await send({"type": "lifespan.startup.complete"})
        elif message["type"] == "lifespan.shutdown":
            await send({"type": "lifespan.shutdown.complete"})
            return


def _has_bearer(scope: Scope) -> bool:
    """True when the first Authorization header uses the Bearer scheme with a non-empty token (as sqlmcp reads it)."""
    for name, value in scope.get("headers", []):
        if name.lower() == b"authorization":
            scheme, _, token = value.decode("latin-1").partition(" ")
            return scheme.lower() == "bearer" and bool(token.strip())
    return False


def _declared_length(scope: Scope) -> int | None:
    """The Content-Length value, None when absent. Raises ValueError when it is not a plain non-negative number."""
    for name, value in scope.get("headers", []):
        if name.lower() == b"content-length":
            text = value.decode("latin-1").strip()
            if not text.isascii() or not text.isdigit():
                raise ValueError("bad content-length")
            return int(text)
    return None


async def _serve_mcp(mcp_app: ASGIApp, scope: Scope, receive: Receive, send: Send, max_body: int) -> None:
    # Refuse unauthenticated requests before reading any body; the MCP app would answer 401 anyway.
    if not _has_bearer(scope):
        await _send_json(send, 401, {"error": "unauthorized"}, [(b"www-authenticate", b"Bearer")])
        return
    # The server is stateless JSON: it opens no server-to-client stream, so GET (SSE) and DELETE are refused here.
    if scope["method"] in _REFUSED_METHODS:
        await _send_json(send, 405, {"error": "method not allowed"}, [(b"allow", b"POST")])
        return
    try:
        declared = _declared_length(scope)
    except ValueError:
        await _send_json(send, 400, {"error": "bad content-length"})
        return
    if declared is not None and declared > max_body:
        await _send_json(send, 413, {"error": "request too large"})
        return

    # Read the body here, counting it as it arrives, so an oversized body never reaches the MCP app.
    parts: list[bytes] = []
    total = 0
    while True:
        message: Message = await receive()
        if message["type"] != "http.request":
            return  # the client went away before the body was complete
        chunk = message.get("body", b"")
        total += len(chunk)
        if total > max_body:
            await _send_json(send, 413, {"error": "request too large"})
            return
        parts.append(chunk)
        if not message.get("more_body", False):
            break

    body = b"".join(parts)
    replayed = False

    async def replay_receive() -> Message:
        # First the buffered body, then the real receive (it waits for the client to disconnect).
        nonlocal replayed
        if not replayed:
            replayed = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    inner_scope = dict(scope, path=MCP_INNER_PATH, raw_path=MCP_INNER_PATH.encode(), root_path="")
    await mcp_app(inner_scope, replay_receive, send)


def build_application(
    django_app: ASGIApp,
    mcp_factory: Callable[[], ASGIApp] | None,
    *,
    max_body: int = 1_048_576,
) -> ASGIApp:
    """The ASGI app the server runs: MCP at /api/mcp when mcp_factory is given, Django otherwise.

    The lifespan is delegated to the MCP app when there is one (it starts the MCP session manager);
    otherwise this dispatcher answers the lifespan messages itself, since Django's handler has none.
    """
    mcp_app = mcp_factory() if mcp_factory is not None else None

    async def application(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            if mcp_app is not None:
                await mcp_app(scope, receive, send)
            else:
                await _answer_lifespan(receive, send)
            return
        if scope["type"] == "http" and mcp_app is not None and scope["path"] in _MCP_PUBLIC_PATHS:
            await _serve_mcp(mcp_app, scope, receive, send, max_body)
            return
        await django_app(scope, receive, send)

    return application
