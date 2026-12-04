from __future__ import annotations

import asyncio
import socket
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2
import pytest
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

from gateway.app import create_app
from gateway.registry import Registry

BASE_DOMAIN = "hr.example.test"
VHOST_DOMAIN = "tunnel.example.test"
DEFAULT_MAX_BODY = 1024 * 1024
START_TIMEOUT = 10.0
ALL_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
ACME_HOST = "acme.hr.example.test"


@dataclass
class _Running:
    server: uvicorn.Server
    thread: threading.Thread
    port: int

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=START_TIMEOUT)


def _start(app: Starlette) -> _Running:
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=0,
        log_level="warning",
        lifespan="on",
        proxy_headers=False,
        access_log=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + START_TIMEOUT
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise RuntimeError("fake relay did not start")
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    return _Running(server=server, thread=thread, port=port)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@dataclass
class FakeRelay:
    """Stands in for the relay (frps side). Every request is recorded; the body is only counted."""

    url: str
    requests: list[dict[str, Any]] = field(default_factory=list)
    _running: _Running | None = None

    def stop(self) -> None:
        if self._running is not None:
            self._running.stop()


OFFLINE_404_BODY = b"<!doctype html><html><body><!-- hc-frps-offline --><p>no route found</p></body></html>"
# 200 KiB, patterned so that a dropped or reordered chunk changes the bytes.
BIG_404_BODY = bytes(range(256)) * 800
MARKER_200_BODY = b"<!-- hc-frps-offline --> a tenant page that quotes the marker"


def _relay_app(requests: list[dict[str, Any]]) -> Starlette:
    async def echo(request: Request) -> Response:
        if request.url.path == "/api/relay-502":
            return PlainTextResponse("relay says bad gateway", status_code=502)
        if request.url.path == "/api/relay-404-offline":
            return Response(OFFLINE_404_BODY, status_code=404, media_type="text/html")
        if request.url.path == "/api/relay-404":
            return PlainTextResponse("tenant says not found", status_code=404)
        if request.url.path == "/api/relay-404-big":
            return Response(BIG_404_BODY, status_code=404, media_type="application/octet-stream")
        if request.url.path == "/api/big-200":
            return Response(BIG_404_BODY, status_code=200, media_type="application/octet-stream")
        if request.url.path == "/api/marker-200":
            return Response(MARKER_200_BODY, status_code=200, media_type="text/html")
        if request.url.path == "/api/hop":
            hop = PlainTextResponse("hop")
            hop.raw_headers += [
                (b"keep-alive", b"timeout=5"),
                (b"proxy-authenticate", b'Basic realm="relay"'),
                (b"transfer-encoding", b"chunked"),
            ]
            return hop
        if request.url.path == "/api/sec":
            sec = PlainTextResponse("sec")
            sec.raw_headers += [
                (b"x-content-type-options", b"sniff"),
                (b"strict-transport-security", b"max-age=0"),
                (b"referrer-policy", b"unsafe-url"),
            ]
            return sec
        if request.url.path == "/api/sec-dup":
            dup = PlainTextResponse("dup")
            dup.raw_headers += [
                (b"x-content-type-options", b"sniff"),
                (b"x-content-type-options", b"sniff-again"),
                (b"strict-transport-security", b"max-age=0"),
                (b"strict-transport-security", b"max-age=1"),
                (b"referrer-policy", b"unsafe-url"),
                (b"referrer-policy", b"no-referrer"),
            ]
            return dup
        if request.url.path == "/api/cookie":
            cookie = PlainTextResponse("cookie")
            cookie.raw_headers += [
                (b"set-cookie", b"sid=abc; Path=/; HttpOnly; Secure"),
                (b"set-cookie", b"pref=1; Path=/; Max-Age=60"),
            ]
            return cookie
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
        requests.append(
            {
                "method": request.method,
                "path": request.url.path,
                "raw_path": request.scope["raw_path"].decode("latin-1"),
                "query": request.url.query,
                "headers": [(k.decode("latin-1").lower(), v.decode("latin-1")) for k, v in request.headers.raw],
                "body_size": size,
            }
        )
        return JSONResponse({"ok": True, "path": request.url.path, "body_size": size})

    return Starlette(routes=[Route("/{path:path}", echo, methods=ALL_METHODS)])


@dataclass
class World:
    """A registry with one active tenant 'acme', a builds folder and a fake relay, all in tmp_path."""

    tmp: Path
    registry: Registry
    builds: Path
    relay: FakeRelay

    def app(self, relay_url: str | None = None, max_body: int = DEFAULT_MAX_BODY):
        return create_app(
            self.registry,
            self.builds,
            relay_url if relay_url is not None else self.relay.url,
            VHOST_DOMAIN,
            max_body,
            BASE_DOMAIN,
        )

    def add_tenant(self, slug: str, api_version: int = 1) -> None:
        self.registry.add(slug, slug.title(), "ops")
        self.registry.set_version(slug, "1.0.0", api_version)


def make_build(
    builds: Path,
    name: str,
    min_api: int,
    built_at: str,
    index: str = "<!doctype html><title>app</title>",
) -> Path:
    folder = builds / name
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(index, encoding="utf-8")
    (folder / "assets" / "app.js").write_text("console.log('app')", encoding="utf-8")
    (folder / "build.json").write_text(
        f'{{"hash": "{name}", "minApiVersion": {min_api}, "built_at": "{built_at}"}}',
        encoding="utf-8",
    )
    return folder


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    builds = tmp_path / "builds"
    builds.mkdir()
    make_build(builds, "b1", 1, "2026-01-01T00:00:00+00:00", index="<!doctype html><title>OLD-INDEX</title>")
    requests: list[dict[str, Any]] = []
    running = _start(_relay_app(requests))
    relay = FakeRelay(url=f"http://127.0.0.1:{running.port}", requests=requests, _running=running)
    registry = Registry(str(tmp_path / "registry.sqlite3"))
    state = World(tmp=tmp_path, registry=registry, builds=builds, relay=relay)
    state.add_tenant("acme", api_version=1)
    try:
        yield state
    finally:
        relay.stop()


@pytest.fixture
def dead_relay_url() -> str:
    """A URL where nothing listens, so connecting to it is refused."""
    return f"http://127.0.0.1:{_free_port()}"


def send_many(app: Starlette, calls: list[tuple[str, str, str, dict[str, Any]]]) -> list[httpx2.Response]:
    """Send each (method, path, host, kwargs) through the gateway app in one event loop, in order."""

    async def go() -> list[httpx2.Response]:
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://gateway.local") as client:
            responses = []
            for method, path, host, kwargs in calls:
                extra = dict(kwargs.pop("headers", {}))
                headers = {"host": host, **extra}
                responses.append(await client.request(method, path, headers=headers, **kwargs))
            return responses

    return asyncio.run(go())


def send(app: Starlette, method: str, path: str, host: str = ACME_HOST, **kwargs: Any) -> httpx2.Response:
    return send_many(app, [(method, path, host, kwargs)])[0]


def send_raw_many(
    app: Starlette, raw_paths: list[bytes], host: str = ACME_HOST, peers: list[str] | None = None
) -> list[tuple[int, bytes]]:
    """Call the ASGI app with exact raw targets, bypassing any client-side URL normalisation.

    ``peers`` optionally gives the TCP peer address for each target (default 127.0.0.1).
    Returns (status, body) per target, in order, all in one event loop.
    """
    from urllib.parse import unquote

    async def one(raw_path: bytes, peer: str) -> tuple[int, bytes]:
        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": unquote(raw_path.decode("latin-1")),
            "raw_path": raw_path,
            "root_path": "",
            "query_string": b"",
            "headers": [(b"host", host.encode("ascii"))],
            "server": ("gateway.local", 80),
            "client": (peer, 50000),
        }
        messages: list[dict[str, Any]] = []

        delivered = False

        async def receive() -> dict[str, Any]:
            # First call: the (empty) request body. After that, block like a real server until the
            # response is finished; returning at once would spin Starlette's disconnect watcher.
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await asyncio.Event().wait()
            return {"type": "http.disconnect"}

        async def send_message(message: dict[str, Any]) -> None:
            messages.append(message)

        await app(scope, receive, send_message)
        status = next(m["status"] for m in messages if m["type"] == "http.response.start")
        body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
        return status, body

    async def go() -> list[tuple[int, bytes]]:
        addresses = peers if peers is not None else ["127.0.0.1"] * len(raw_paths)
        return [await one(raw, peer) for raw, peer in zip(raw_paths, addresses, strict=True)]

    return asyncio.run(go())
