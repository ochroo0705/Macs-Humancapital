"""Public gateway: one address per tenant, served from the tenant's chosen SPA build.

Routing, in order:

1. The Host names a tenant (``<slug>.<base_domain>``). Unknown, malformed or disabled: 404.
2. ``GET``/``HEAD`` under ``/apply/`` serve the build's ``apply.html`` (the self-form page), with no caching.
   Every other request under ``/api`` and ``/apply`` goes to the tenant's backend through the relay.
3. ``/static`` and ``/media`` are not served here: 404.
4. Everything else is the SPA, from the newest build whose ``minApiVersion`` the tenant meets.
   No such build: 503 "update pending". Existing files are served; ``/assets/*`` is cached forever;
   any other missing path returns the build's ``index.html`` so client-side routing works.

One line is logged per request: method, path (no query string), status and milliseconds.
Bodies, headers and query strings are never logged.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import unquote

import httpx2
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from gateway.builds import pick_build
from gateway.csp import PAGE_CSP, csp_for
from gateway.entitlements import EntitlementCache
from gateway.forward import forward
from gateway.pages import not_found_page, update_pending_page
from gateway.ratelimit import FixedWindowLimiter
from gateway.registry import Registry
from gateway.version_report import VERSION_PATH, handle_version_report

logger = logging.getLogger("gateway")

RELAY_TIMEOUT = httpx2.Timeout(connect=5, read=300, write=60, pool=5)
# Starlette treats methods=None on a function endpoint as GET only, so list the methods explicitly.
ALL_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
SPA_METHODS = ("GET", "HEAD")
ASSET_PREFIX = "/assets/"
ASSET_CACHE = "public, max-age=31536000, immutable"
INDEX_CACHE = "no-cache"
API_PREFIXES = ("/api", "/apply")
APPLY_PREFIX = "/apply/"
# The self-form's API paths carry the same secret token as the page path (app/api/apply.py).
API_APPLY_PREFIX = "/api/v1/apply/"
APPLY_PAGE = "apply.html"
# The self-form URL carries the token, so the page is never stored by a browser or a cache (as the front server).
APPLY_CACHE = "no-store"
# Client libraries that log every upstream URL, path, token and query string, at INFO.
CLIENT_LOGGERS = ("httpx2", "httpcore2", "httpx", "httpcore")
UNSERVED_PREFIXES = ("/static", "/media")
# The MCP endpoint served by the tenant. Only these paths and methods are limited (per tenant slug).
MCP_PATHS = ("/api/mcp", "/api/mcp/")
MCP_METHODS = ("POST", "GET", "DELETE")
# Set on every response by _SecurityHeaders, the outermost ASGI layer. Any copy of these names from
# the relay or from Starlette is removed first, so it never wins. HSTS is sent on every response, even
# to a plain-HTTP request: the gateway is the public face and terminates TLS itself (spec 5.1).
SECURITY_HEADERS = (
    (b"strict-transport-security", b"max-age=31536000; includeSubDomains"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"same-origin"),
)
CSP_HEADER = b"content-security-policy"
# Page policies keyed by (page path, mtime_ns, size, inode). A replaced file with an equal mtime
# still changes size or inode, so the hash list is recomputed. Entries are never evicted (few builds).
_csp_cache: dict[tuple[str, int, int, int], str] = {}
# Policy for the error page of an unhandled exception: nothing on it is allowed to run or load.
ERROR_CSP = b"default-src 'none'"


def tenant_slug(host: str, base_domain: str) -> str | None:
    """The tenant label in ``host``, or None unless host is exactly ``<label>.<base_domain>``.

    The host is lowercased, its port and one trailing dot are removed, and the label must not contain a dot.
    """
    if not host:
        return None
    name = host.strip().lower()
    if ":" in name:
        name = name.rsplit(":", 1)[0]
    if name.endswith("."):
        name = name[:-1]
    suffix = "." + base_domain.strip().lower().strip(".")
    if not name.endswith(suffix):
        return None
    label = name[: -len(suffix)]
    if not label or "." in label:
        return None
    return label


def _matches_prefix(path: str, prefixes: tuple[str, ...]) -> bool:
    return any(path == prefix or path.startswith(prefix + "/") for prefix in prefixes)


def _file_under(root: Path, relative: str) -> Path | None:
    """Return the file at root/relative, or None if it is missing or resolves outside root."""
    try:
        base = root.resolve()
        candidate = (base / relative).resolve()
        if not candidate.is_relative_to(base) or not candidate.is_file():
            return None
    except (OSError, ValueError):
        return None
    return candidate


def _set_headers_raw(
    headers: list[tuple[bytes, bytes]], pairs: Sequence[tuple[bytes, bytes]]
) -> list[tuple[bytes, bytes]]:
    """Drop every header whose name matches one in ``pairs`` (any case, all duplicates), then append ``pairs``."""
    names = {name.lower() for name, _ in pairs}
    kept = [(name, value) for name, value in headers if name.lower() not in names]
    return kept + list(pairs)


def _set_headers(response: Response, pairs: Sequence[tuple[bytes, bytes]]) -> Response:
    response.raw_headers = _set_headers_raw(list(response.raw_headers), pairs)
    return response


def _html(body: bytes, status_code: int) -> Response:
    """One of the gateway's own pages: no scripts, so the page policy."""
    response = Response(body, status_code=status_code, media_type="text/html; charset=utf-8")
    return _set_headers(response, [(CSP_HEADER, PAGE_CSP.encode("ascii"))])


def _page_csp(page: Path | None) -> str:
    """The policy for a built page (index.html or apply.html): hashes of its inline scripts.

    Fails closed (no hashes, so inline scripts are blocked) if the page is missing or cannot be read.
    """
    if page is None:
        return csp_for("")
    try:
        stat = page.stat()
        key = (str(page), stat.st_mtime_ns, stat.st_size, stat.st_ino)
    except OSError:
        return csp_for("")
    policy = _csp_cache.get(key)
    if policy is None:
        try:
            policy = csp_for(page.read_bytes().decode("utf-8"))
        except (OSError, UnicodeDecodeError):
            return csp_for("")
        _csp_cache[key] = policy
    return policy


def _apply_page(page: Path) -> Response:
    """The self-form entry page from the build, with the policy computed from its own inline scripts."""
    response = FileResponse(page, headers={"Cache-Control": APPLY_CACHE})
    return _set_headers(response, [(CSP_HEADER, _page_csp(page).encode("ascii"))])


def quiet_client_loggers() -> None:
    """Keep the HTTP client libraries at WARNING: at INFO they log the full upstream URL, token and query."""
    for name in CLIENT_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def _spa(request: Request, build: Path) -> Response:
    path = request.url.path
    relative = path.lstrip("/")
    found = _file_under(build, relative) if relative else None
    if found is not None:
        cache = ASSET_CACHE if path.startswith(ASSET_PREFIX) else INDEX_CACHE
        response = FileResponse(found, headers={"Cache-Control": cache})
        return _set_headers(response, [(CSP_HEADER, _page_csp(_file_under(build, "index.html")).encode("ascii"))])
    if path.startswith(ASSET_PREFIX):
        return PlainTextResponse("Not found", status_code=404)
    index = _file_under(build, "index.html")
    if index is None:
        return _html(update_pending_page(), 503)
    response = FileResponse(index, headers={"Cache-Control": INDEX_CACHE})
    return _set_headers(response, [(CSP_HEADER, _page_csp(index).encode("ascii"))])


def _redact_apply_token(path: str) -> str:
    """Replace the token in a decoded /apply/<token>/... or /api/v1/apply/<token>/... path with <redacted>.

    Apply tokens are secret links. The token is the first segment after the prefix, so this works on the
    decoded path the routing uses.
    """
    for prefix in (API_APPLY_PREFIX, APPLY_PREFIX):
        if path.startswith(prefix):
            _, slash, tail = path[len(prefix) :].partition("/")
            return prefix + "<redacted>" + slash + tail
    return path


def _rate_limited(retry_after: int) -> Response:
    """The refusal for both MCP buckets: 429, JSON body, Retry-After in whole seconds."""
    return JSONResponse({"error": "rate limited"}, status_code=429, headers={"Retry-After": str(retry_after)})


def _resolve_dots(path: str) -> str:
    """Remove '.' segments and apply '..' to the segment before it; '..' above the root stays at the root.

    A trailing '.' or '..' leaves a trailing slash, so '/api/mcp/.' and '/api/mcp/' both give '/api/mcp/'.
    """
    if not path.startswith("/"):
        return path
    parts = path.split("/")[1:]
    out: list[str] = []
    for index, part in enumerate(parts):
        if part in (".", ".."):
            if part == ".." and out:
                out.pop()
            if index == len(parts) - 1:
                out.append("")
            continue
        out.append(part)
    return "/" + "/".join(out)


def _path_as_tenant_sees_it(scope: Scope) -> str:
    """The path the tenant will route on: the raw target normalised as the forwarder sends it, then percent-decoded.

    httpx2 resolves '.' and '..' in the raw target before it is sent, and the tenant decodes percent-escapes
    after that; '%2E' is therefore a dot only after the forwarder has finished. The result then has its dot
    segments resolved too, so a dotted variant of an apply or MCP path is treated exactly like the plain one.
    """
    raw = scope.get("raw_path") or scope["path"].encode("utf-8")
    try:
        normalised = httpx2.URL("http://relay.invalid" + raw.decode("latin-1")).raw_path.decode("latin-1")
    except httpx2.InvalidURL:
        normalised = raw.decode("latin-1")
    return _resolve_dots(unquote(normalised))


def _log_path(scope: Scope) -> str:
    """The logged path: the tenant-seen path, apply token redacted, control characters escaped.

    Logging the decoded path matters: uvicorn unquotes the raw target before routing, so '/%61pply/<token>'
    and '/apply%2F<token>' reach the /apply handler. Redacting only the raw text would leak the token.
    """
    return _redact_apply_token(_path_as_tenant_sees_it(scope)).encode("unicode_escape").decode("ascii")


class _SecurityHeaders:
    """Outermost ASGI layer: sets the always-on headers on every HTTP response, including router 405s and 500s.

    It only rewrites the ``http.response.start`` message; the body is streamed through untouched.
    An exception that escapes the app is answered with a plain 500 if no response has started yet. The
    exception text is never logged: only method, redacted path and status.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = _set_headers_raw(list(message.get("headers", [])), SECURITY_HEADERS)
                if message["status"] == 500:
                    headers = _set_headers_raw(headers, ((CSP_HEADER, ERROR_CSP),))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        except Exception:
            logger.error("%s %s 500 unhandled error", scope["method"], _log_path(scope))
            if not started:
                await send_with_headers(
                    {
                        "type": "http.response.start",
                        "status": 500,
                        "headers": [(b"content-type", b"text/plain; charset=utf-8")],
                    }
                )
                await send({"type": "http.response.body", "body": b"Internal Server Error"})


def create_app(
    registry: Registry,
    builds_dir: Path,
    relay_url: str,
    vhost_domain: str,
    max_body: int,
    base_domain: str,
    *,
    mcp_limiter: FixedWindowLimiter | None = None,
    mcp_client_limiter: FixedWindowLimiter | None = None,
    entitlements: EntitlementCache | None = None,
) -> ASGIApp:
    """Build the public gateway for every tenant in ``registry``.

    ``mcp_limiter`` (None = no limit) counts a tenant's ``/api/mcp`` calls, keyed by tenant slug.
    ``mcp_client_limiter`` (None = no limit) counts them per tenant and TCP peer, and is checked first.
    A refused call is answered 429 and never forwarded.
    ``entitlements`` (None = not enforced) is the MCP switch from the AI proxy. A tenant it does not allow gets
    403 {"code": "mcp_not_in_plan"} on any method, before the limiters, and is never forwarded. Its first
    snapshot is loaded at startup; the background refresh is started and stopped with the app.
    """

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        refresher: asyncio.Task[None] | None = None
        if entitlements is not None:
            # Loaded before the first request, so the first MCP calls are not all refused. A failed load is only
            # logged: startup goes on, and everything stays off until a refresh works.
            await asyncio.to_thread(entitlements.refresh)
            refresher = asyncio.create_task(entitlements.run())
        try:
            yield
        finally:
            if refresher is not None:
                refresher.cancel()
                await asyncio.gather(refresher, return_exceptions=True)
            await app.state.client.aclose()

    async def answer(request: Request) -> Response:
        # Served on any Host, before tenant resolution, and never forwarded to a relay.
        if request.url.path == VERSION_PATH:
            return await handle_version_report(request, registry)
        slug = tenant_slug(request.headers.get("host", ""), base_domain)
        tenant = registry.get(slug) if slug else None
        if tenant is None or tenant.status != "active":
            return _html(not_found_page(), 404)

        path = request.url.path
        # Counted on the path the tenant will see too, so '/api/./mcp' cannot skip the limit.
        is_mcp = path in MCP_PATHS or _path_as_tenant_sees_it(request.scope) in MCP_PATHS
        if is_mcp and entitlements is not None and not entitlements.allowed(tenant.slug):
            # Before the limiters, so a refused call uses neither bucket; the body is never read.
            return JSONResponse({"code": "mcp_not_in_plan"}, status_code=403)
        if is_mcp and request.method in MCP_METHODS:
            # The per-client bucket goes first, so a flooding client is refused without using the tenant's bucket.
            # Its key is the TCP peer, the same address the forwarder sends as X-HC-Client-IP.
            if mcp_client_limiter is not None:
                peer = request.client.host if request.client else ""
                allowed, retry_after = mcp_client_limiter.allow(f"{tenant.slug}|{peer}")
                if not allowed:
                    return _rate_limited(retry_after)
            if mcp_limiter is not None:
                allowed, retry_after = mcp_limiter.allow(tenant.slug)
                if not allowed:
                    return _rate_limited(retry_after)
        if path.startswith(APPLY_PREFIX) and request.method in SPA_METHODS:
            # The self-form page is the SPA's apply.html. A build without it falls through to the relay.
            build = pick_build(builds_dir, tenant.api_version)
            if build is None:
                return _html(update_pending_page(), 503)
            page = _file_under(build, APPLY_PAGE)
            if page is not None:
                return _apply_page(page)
        if _matches_prefix(path, API_PREFIXES):
            return await forward(request, relay_url, tenant.slug, vhost_domain)
        if _matches_prefix(path, UNSERVED_PREFIXES):
            return PlainTextResponse("Not found", status_code=404)
        if request.method not in SPA_METHODS:
            return PlainTextResponse("Method not allowed", status_code=405, headers={"Allow": "GET, HEAD"})

        build = pick_build(builds_dir, tenant.api_version)
        if build is None:
            return _html(update_pending_page(), 503)
        return _spa(request, build)

    async def handle(request: Request) -> Response:
        started = time.perf_counter()
        status = 500
        try:
            response = await answer(request)
            status = response.status_code
            return response
        finally:
            elapsed_ms = (time.perf_counter() - started) * 1000
            logger.info("%s %s %s %.0fms", request.method, _log_path(request.scope), status, elapsed_ms)

    app = Starlette(routes=[Route("/{path:path}", handle, methods=ALL_METHODS)], lifespan=lifespan)
    app.state.client = httpx2.AsyncClient(timeout=RELAY_TIMEOUT, follow_redirects=False)
    app.state.max_body = max_body
    quiet_client_loggers()
    return _SecurityHeaders(app)
