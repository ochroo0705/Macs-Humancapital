from __future__ import annotations

from collections.abc import AsyncIterator

import httpx2
import pytest
from starlette.requests import Request

from gateway.forward import _target_url
from gateway.pages import offline_page
from gateway.tests.conftest import (
    ACME_HOST,
    BIG_404_BODY,
    MARKER_200_BODY,
    VHOST_DOMAIN,
    World,
    send,
    send_raw_many,
)


def _header_values(headers: list[tuple[str, str]], name: str) -> list[str]:
    return [value for key, value in headers if key == name]


def test_api_forwarded_with_method_path_query(world: World) -> None:
    response = send(
        world.app(),
        "POST",
        "/api/employees/12/leave/?a=1&b=%D0%9F",
        content=b"hello",
    )

    assert response.status_code == 200
    assert response.json()["path"] == "/api/employees/12/leave/"
    assert len(world.relay.requests) == 1
    seen = world.relay.requests[0]
    assert seen["method"] == "POST"
    assert seen["path"] == "/api/employees/12/leave/"
    assert seen["query"] == "a=1&b=%D0%9F"
    assert seen["body_size"] == 5
    # frps routes by Host: the tenant's slug under the vhost domain, never the public host.
    assert _header_values(seen["headers"], "host") == [f"acme.{VHOST_DOMAIN}"]


def test_apply_forwarded(world: World) -> None:
    response = send(world.app(), "GET", "/apply/secret-token-value")

    assert response.status_code == 200
    assert [r["path"] for r in world.relay.requests] == ["/apply/secret-token-value"]


def test_client_xff_dropped(world: World) -> None:
    response = send(
        world.app(),
        "GET",
        "/api/x",
        headers={
            "X-Forwarded-For": "1.2.3.4",
            "X-Forwarded-Proto": "http",
            "X-Forwarded-Host": "evil.example.test",
            "X-Forwarded-Port": "1",
            "Forwarded": "for=1.2.3.4;proto=http",
        },
    )

    assert response.status_code == 200
    seen = world.relay.requests[0]
    headers = seen["headers"]
    # Only the TCP peer (the ASGI client, 127.0.0.1 under httpx2's ASGITransport) is trusted.
    assert _header_values(headers, "x-forwarded-for") == ["127.0.0.1"]
    assert _header_values(headers, "x-forwarded-proto") == ["https"]
    assert _header_values(headers, "x-forwarded-host") == [ACME_HOST]
    assert _header_values(headers, "x-forwarded-port") == []
    assert _header_values(headers, "forwarded") == []
    assert "1.2.3.4" not in str(headers)
    assert "evil.example.test" not in str(headers)


def test_oversize_body_413(world: World) -> None:
    app = world.app(max_body=1024)

    response = send(app, "POST", "/api/upload", content=b"x" * 2048)

    assert response.status_code == 413
    assert world.relay.requests == []


def test_oversize_chunked_body_413(world: World) -> None:
    app = world.app(max_body=1024)

    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(3):
            yield b"x" * 512

    # An async generator body has no Content-Length, so only the streamed count can catch it.
    response = send(app, "POST", "/api/upload", content=chunks())

    assert response.status_code == 413


def test_relay_down_gets_offline_page(world: World, dead_relay_url: str) -> None:
    app = world.app(relay_url=dead_relay_url)

    response = send(app, "GET", "/api/x")

    assert response.status_code == 502
    assert response.headers["content-type"].startswith("text/html")
    assert response.content == offline_page()


def test_request_without_body_has_no_content_length_and_is_forwarded(world: World) -> None:
    response = send(world.app(), "DELETE", "/api/item/3")

    assert response.status_code == 200
    seen = world.relay.requests[0]
    assert seen["method"] == "DELETE"
    assert seen["body_size"] == 0


@pytest.mark.parametrize("path", ["/api", "/api/", "/api/a/b", "/apply", "/apply/tok"])
def test_api_and_apply_prefixes_go_to_relay(world: World, path: str) -> None:
    response = send(world.app(), "GET", path)

    assert response.status_code == 200
    assert world.relay.requests[-1]["path"] == path


def test_relay_502_is_mapped_to_offline_page(world: World) -> None:
    response = send(world.app(), "GET", "/api/relay-502")

    assert response.status_code == 502
    assert response.content == offline_page()
    assert response.headers["content-type"].startswith("text/html")


@pytest.mark.parametrize("name", ["X-Real-IP", "X-Client-IP", "True-Client-IP", "CF-Connecting-IP"])
def test_client_real_ip_headers_dropped(world: World, name: str) -> None:
    response = send(world.app(), "GET", "/api/x", headers={name: "9.9.9.9"})

    assert response.status_code == 200
    seen = world.relay.requests[0]["headers"]
    assert _header_values(seen, name.lower()) == []
    assert "9.9.9.9" not in str(seen)


def test_relay_hop_by_hop_headers_not_copied(world: World) -> None:
    response = send(world.app(), "GET", "/api/hop")

    assert response.status_code == 200
    for name in ("keep-alive", "proxy-authenticate", "transfer-encoding"):
        assert name not in response.headers


def test_relay_set_cookie_passes_unchanged(world: World) -> None:
    response = send(world.app(), "GET", "/api/cookie")

    cookies = [value for key, value in response.headers.multi_items() if key.lower() == "set-cookie"]
    assert cookies == ["sid=abc; Path=/; HttpOnly; Secure", "pref=1; Path=/; Max-Age=60"]


# (raw target, is an /api target). Non-api targets must be answered by the SPA, never by the relay.
DOT_CASES = [
    (b"/api/../x", True),
    (b"/api/%2e%2e/x", True),
    (b"/api/..%2f..%2fsecret", True),
    (b"/api//host/x", True),
    (b"//host/x", False),
    (b"/%2e%2e/secret", False),
]


def test_dot_segment_targets_stay_on_relay_origin(world: World) -> None:
    app = world.app()
    before = len(world.relay.requests)

    outcomes = send_raw_many(app, [raw for raw, _ in DOT_CASES])

    forwarded = world.relay.requests[before:]
    expected_forwards = sum(1 for _, is_api in DOT_CASES if is_api)
    assert len(forwarded) == expected_forwards
    for (raw, is_api), (status, body) in zip(DOT_CASES, outcomes, strict=True):
        if is_api:
            # The relay answered (200) or the gateway refused; nothing is silently dropped.
            assert status in (200, 400, 404), raw
        else:
            assert status == 200 and b"OLD-INDEX" in body, raw
    for seen in forwarded:
        assert _header_values(seen["headers"], "host") == [f"acme.{VHOST_DOMAIN}"]
        assert not seen["raw_path"].startswith("//")


def _request_for(raw_path: bytes, query: bytes = b"") -> Request:
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": raw_path.decode("latin-1"),
        "raw_path": raw_path,
        "root_path": "",
        "query_string": query,
        "headers": [(b"host", b"acme.hr.example.test")],
        "server": ("127.0.0.1", 8000),
        "client": ("127.0.0.1", 50000),
    }
    return Request(scope)


RELAY_BASE = "http://127.0.0.1:9000"


TARGET_CASES = [
    (b"/api/ok", RELAY_BASE + "/api/ok"),
    (b"/%2F@127.0.0.1:9/x", RELAY_BASE + "/%2F@127.0.0.1:9/x"),
    (b"//127.0.0.1:9/x", RELAY_BASE + "//127.0.0.1:9/x"),
    (b"/a%40b", RELAY_BASE + "/a%40b"),
    (rb"/\evil.example/x", RELAY_BASE + "/\\evil.example/x"),
    (b"@127.0.0.1:9/x", None),
    (b"%2F@127.0.0.1:9/x", None),
    (b"http://127.0.0.1:9/x", None),
]


@pytest.mark.parametrize(("raw_path", "expected"), TARGET_CASES)
def test_target_url_is_relay_origin_or_refused(raw_path: bytes, expected: str | None) -> None:
    result = _target_url(_request_for(raw_path), RELAY_BASE)

    assert result == expected
    if result is not None:
        parsed = httpx2.URL(result)
        origin = httpx2.URL(RELAY_BASE)
        assert (parsed.scheme, parsed.host, parsed.port) == (origin.scheme, origin.host, origin.port)
        assert parsed.userinfo == b""


def test_target_url_builds_query_from_raw_query_string() -> None:
    assert _target_url(_request_for(b"/api/a", b"q=1&r=2"), RELAY_BASE) == "http://127.0.0.1:9000/api/a?q=1&r=2"


def test_visitor_address_header_is_tcp_peer_and_client_copy_dropped(world: World) -> None:
    response = send(
        world.app(),
        "GET",
        "/api/x",
        headers={"X-HC-Client-IP": "6.6.6.6", "X-Forwarded-For": "6.6.6.6"},
    )

    assert response.status_code == 200
    headers = world.relay.requests[0]["headers"]
    # Exactly one gateway-set X-HC-Client-IP: the TCP peer (127.0.0.1 under the ASGI test transport).
    assert _header_values(headers, "x-hc-client-ip") == ["127.0.0.1"]
    assert _header_values(headers, "x-forwarded-for") == ["127.0.0.1"]
    assert "6.6.6.6" not in str(headers)


def test_client_x_hc_client_ip_is_stripped_case_insensitively(world: World) -> None:
    response = send(world.app(), "GET", "/api/x", headers={"x-hc-CLIENT-ip": "6.6.6.6"})

    assert response.status_code == 200
    headers = world.relay.requests[0]["headers"]
    assert _header_values(headers, "x-hc-client-ip") == ["127.0.0.1"]
    assert "6.6.6.6" not in str(headers)


@pytest.mark.parametrize(
    ("method", "path", "kwargs"), [("GET", "/apply/tok", {}), ("POST", "/api/upload", {"content": b"abc"})]
)
def test_visitor_address_header_sent_for_apply_and_post(world: World, method: str, path: str, kwargs: dict) -> None:
    response = send(world.app(), method, path, headers={"X-HC-Client-IP": "6.6.6.6"}, **kwargs)

    assert response.status_code == 200
    headers = world.relay.requests[-1]["headers"]
    assert _header_values(headers, "x-hc-client-ip") == ["127.0.0.1"]
    assert "6.6.6.6" not in str(headers)


def test_relay_404_with_offline_marker_gets_offline_page(world: World) -> None:
    response = send(world.app(), "GET", "/api/relay-404-offline")

    assert response.status_code == 502
    assert response.headers["content-type"].startswith("text/html")
    assert response.content == offline_page()


def test_relay_404_without_marker_passes_through_unchanged(world: World) -> None:
    response = send(world.app(), "GET", "/api/relay-404")

    assert response.status_code == 404
    assert response.content == b"tenant says not found"
    assert response.headers["content-type"].startswith("text/plain")


def test_relay_404_large_body_passes_through_byte_for_byte(world: World) -> None:
    response = send(world.app(), "GET", "/api/relay-404-big")

    assert response.status_code == 404
    assert response.content == BIG_404_BODY


def test_marker_in_200_body_is_ignored(world: World) -> None:
    response = send(world.app(), "GET", "/api/marker-200")

    assert response.status_code == 200
    assert response.content == MARKER_200_BODY


def test_relay_200_body_is_streamed_not_buffered(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    original = httpx2.Response.aread

    async def guarded(self: httpx2.Response) -> bytes:
        # Only the relay's answer (127.0.0.1) must stream; the test client's own responses are not guarded.
        if self.request.url.host == "127.0.0.1":
            raise AssertionError("relay answer was read into memory")
        return await original(self)

    monkeypatch.setattr(httpx2.Response, "aread", guarded)

    response = send(world.app(), "GET", "/api/big-200")

    assert response.status_code == 200
    assert response.content == BIG_404_BODY


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [("GET", "/api/x", {}), ("GET", "/apply/tok", {}), ("POST", "/api/upload", {"content": b"abc"})],
)
def test_gateway_sends_https_marker_and_drops_client_copy(world: World, method: str, path: str, kwargs: dict) -> None:
    response = send(
        world.app(),
        method,
        path,
        headers={"X-HC-Forwarded-Proto": "http", "X-Forwarded-Proto": "http"},
        **kwargs,
    )

    assert response.status_code == 200
    headers = world.relay.requests[-1]["headers"]
    # The gateway terminates TLS itself, so it sets exactly one https marker; the client's copy is dropped.
    assert _header_values(headers, "x-hc-forwarded-proto") == ["https"]
    assert _header_values(headers, "x-forwarded-proto") == ["https"]
