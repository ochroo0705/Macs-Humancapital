"""Forward a tenant's /api and /apply requests to the relay, and stream the answer back.

Adapted from front_server/proxy.py. The relay (frps) routes by Host, so every request goes to the
relay address with ``Host: <slug>.<vhost_domain>``. Client-supplied forwarding headers are dropped
and replaced with values the gateway knows: the TCP peer, https, and the original Host.

The shared HTTP client and the body size cap come from ``request.app.state`` (set by ``create_app``),
so the signature stays the one the routing code expects.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx2
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response, StreamingResponse

from gateway.csp import PAGE_CSP
from gateway.pages import OFFLINE_MARKER, offline_page

# Lowercased header names as bytes. Headers travel as raw bytes end to end: Starlette decodes
# incoming values as latin-1 and httpx2 encodes str values as ASCII, so a UTF-8 byte would fail.
HOP_BY_HOP = frozenset(
    {
        b"connection",
        b"keep-alive",
        b"proxy-authenticate",
        b"proxy-authorization",
        b"te",
        b"trailers",
        b"transfer-encoding",
        b"upgrade",
    }
)
# Forwarding headers a client may send. The gateway sets its own, so these are never passed on.
FORWARDED_HEADER = b"forwarded"
# Client-IP headers a client may invent. The backend must only trust the peer address the gateway sets.
# x-hc-client-ip is the gateway's own visitor-address header (see _request_headers): a client copy is dropped.
CLIENT_IP_HEADERS = frozenset({b"x-real-ip", b"x-client-ip", b"true-client-ip", b"cf-connecting-ip", b"x-hc-client-ip"})
# The gateway's own TLS marker for the tenant (see _request_headers). A client copy is dropped, any case.
GATEWAY_PROTO_HEADER = b"x-hc-forwarded-proto"
BAD_REQUEST_TEXT = "Bad request"
TOO_LARGE_TEXT = "Request body too large"
RELAY_BAD_GATEWAY = 502
RELAY_NOT_FOUND = 404
# frps answers 404 for an offline tenant. Only this many bytes of a 404 are read to look for the marker.
NOT_FOUND_SNIFF_BYTES = 64 * 1024


class _BodyTooLarge(Exception):
    """Raised inside the upload stream so that the upstream request is aborted."""


def _has_body(request: Request) -> bool:
    return "content-length" in request.headers or "transfer-encoding" in request.headers


def _target_url(request: Request, relay_url: str) -> str | None:
    """Upstream URL for this request, or None when it would not stay on relay_url's scheme, host and port.

    Routing uses the percent-decoded path, but the forwarded path is the raw one. A raw target
    such as '%2F@host/x' decodes to a routable path yet would move the authority, so it is refused.
    """
    raw_path = request.scope.get("raw_path")
    path = raw_path if raw_path is not None else request.url.path.encode("utf-8")
    if not path.startswith(b"/"):
        return None
    query = request.scope["query_string"].decode("latin-1")
    url = relay_url.rstrip("/") + path.decode("latin-1")
    if query:
        url += "?" + query
    try:
        target = httpx2.URL(url)
        expected = httpx2.URL(relay_url)
    except httpx2.InvalidURL:
        return None
    if (target.scheme, target.host, target.port, target.userinfo) != (
        expected.scheme,
        expected.host,
        expected.port,
        b"",
    ):
        return None
    return url


def _request_headers(request: Request, slug: str, vhost_domain: str) -> list[tuple[bytes, bytes]]:
    """Client headers as raw bytes, minus hop-by-hop and forwarding headers, plus the gateway's own."""
    pairs: list[tuple[bytes, bytes]] = []
    host: bytes | None = None
    for name, value in request.scope["headers"]:
        lowered = name.lower()
        if lowered == b"host" and host is None:
            host = value
        if lowered in HOP_BY_HOP or lowered == b"host" or lowered == FORWARDED_HEADER:
            continue
        if lowered in CLIENT_IP_HEADERS or lowered == GATEWAY_PROTO_HEADER:
            continue
        if lowered.startswith(b"x-forwarded-"):
            continue
        pairs.append((name, value))

    # frps routes by Host: the tenant's slug under the vhost domain.
    pairs.append((b"Host", f"{slug}.{vhost_domain}".encode("ascii")))
    # Only the TCP peer is trusted as the client address; any X-Forwarded-For from the client is dropped.
    # Visitor address behind frp: the tenant must read X-HC-Client-IP, not X-Forwarded-For. frps APPENDS its
    # own peer to X-Forwarded-For, so the last XFF entry is the gateway, not the visitor. X-HC-Client-IP is
    # set here once from the TCP peer, and any client copy is stripped above.
    # The gateway terminates TLS itself (spec 5.1), so the TCP peer IS the visitor. Any proxy placed in front of
    # the gateway needs a separate decision first: until then, the peer would name that proxy, not the visitor.
    client_ip = request.client.host if request.client else None
    if client_ip:
        pairs.append((b"X-Forwarded-For", client_ip.encode("ascii")))
        pairs.append((b"X-HC-Client-IP", client_ip.encode("ascii")))
    pairs.append((b"X-Forwarded-Proto", b"https"))
    # The tenant reads this one (SECURE_PROXY_SSL_HEADER_NAME): frps overwrites X-Forwarded-Proto with http.
    pairs.append((b"X-HC-Forwarded-Proto", b"https"))
    if host:
        pairs.append((b"X-Forwarded-Host", host))
    return pairs


def _offline() -> Response:
    return Response(
        offline_page(),
        status_code=502,
        media_type="text/html; charset=utf-8",
        headers={"Content-Security-Policy": PAGE_CSP},
    )


async def _read_head(chunks: AsyncIterator[bytes], limit: int) -> tuple[bytes, bool]:
    """Read chunks until at least ``limit`` bytes are held or the body ends. Returns (bytes, body_ended)."""
    head = bytearray()
    while len(head) < limit:
        try:
            head += await chunks.__anext__()
        except StopAsyncIteration:
            return bytes(head), True
    return bytes(head), False


async def forward(request: Request, relay_url: str, slug: str, vhost_domain: str) -> Response:
    """Send the request to the relay for tenant ``slug`` and stream the answer back.

    The body is never held in memory. Over ``app.state.max_body`` the answer is 413; a relay that is
    down, times out, or itself answers 502 gets the offline page.
    """
    client: httpx2.AsyncClient = request.app.state.client
    max_body: int = request.app.state.max_body

    target = _target_url(request, relay_url)
    if target is None:
        return PlainTextResponse(BAD_REQUEST_TEXT, status_code=400)

    declared = request.headers.get("content-length")
    if declared is not None and declared.strip().isdigit() and int(declared) > max_body:
        return PlainTextResponse(TOO_LARGE_TEXT, status_code=413)

    too_large = False

    async def upload() -> AsyncIterator[bytes]:
        nonlocal too_large
        sent = 0
        async for chunk in request.stream():
            sent += len(chunk)
            if sent > max_body:
                too_large = True
                raise _BodyTooLarge
            yield chunk

    outgoing = client.build_request(
        request.method,
        target,
        headers=_request_headers(request, slug, vhost_domain),
        content=upload() if _has_body(request) else None,
    )
    try:
        upstream = await client.send(outgoing, stream=True)
    except Exception as exc:
        if too_large:
            return PlainTextResponse(TOO_LARGE_TEXT, status_code=413)
        if isinstance(exc, httpx2.TransportError):
            return _offline()
        raise

    if upstream.status_code == RELAY_BAD_GATEWAY:
        await upstream.aclose()
        return _offline()

    chunks = upstream.aiter_raw()
    head = b""
    rest_done = False
    if upstream.status_code == RELAY_NOT_FOUND:
        # Only a 404 is looked at before it is sent: frps's offline page carries OFFLINE_MARKER. A tenant's own
        # 404 is passed on as it is, so its first bytes are held back only until this check is done.
        head, rest_done = await _read_head(chunks, NOT_FOUND_SNIFF_BYTES)
        if OFFLINE_MARKER in head:
            await upstream.aclose()
            return _offline()

    async def relay() -> AsyncIterator[bytes]:
        try:
            if head:
                yield head
            if not rest_done:
                async for chunk in chunks:
                    yield chunk
        finally:
            await upstream.aclose()

    response = StreamingResponse(
        relay(),
        status_code=upstream.status_code,
        background=BackgroundTask(upstream.aclose),
    )
    # Raw pairs, not a dict and not decoded text: repeated Set-Cookie and non-ASCII values pass unchanged.
    response.raw_headers = [(name, value) for name, value in upstream.headers.raw if name.lower() not in HOP_BY_HOP]
    return response
