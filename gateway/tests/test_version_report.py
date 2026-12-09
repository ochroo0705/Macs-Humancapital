from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest
from starlette.requests import Request
from starlette.responses import Response

from gateway.tests.conftest import ACME_HOST, World, send
from gateway.version_report import handle_version_report

VERSION_PATH = "/_registry/version"
BETA_HOST = "beta.hr.example.test"
UNKNOWN_HOST = "anything.example"
BETA_TOKEN_MARK = "TOKEN-MARK-XYZ-42"  # noqa: S105 - a fake wrong token, only checked for absence in logs
UNAUTHORIZED = b'{"error":"unauthorized"}'
BAD_VERSION = b'{"error":"bad_version"}'


@pytest.fixture
def beta(world: World) -> str:
    """Add an active tenant 'beta' with a known token; return the token."""
    token = world.registry.add("beta", "Beta", "ops")
    world.registry.set_version("beta", "1.0.0", 1)
    return token


def _auth(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}


def _post(world: World, host: str, headers: dict[str, Any], **kwargs: Any):
    return send(world.app(), "POST", VERSION_PATH, host=host, headers=headers, **kwargs)


def test_version_report_requires_token(world: World, beta: str) -> None:
    before = world.registry.get("beta")
    good_versions = {"x-hc-backend-version": "2.0.0", "x-hc-api-version": "2"}
    cases = [
        {},
        {"x-hc-slug": "beta", **good_versions},
        {"authorization": f"Bearer {beta}", **good_versions},
        {"x-hc-slug": "beta", "authorization": "Bearer wrong-token", **good_versions},
        {"x-hc-slug": "beta", "authorization": f"Basic {beta}", **good_versions},
        {"x-hc-slug": "ghost", "authorization": f"Bearer {beta}", **good_versions},
        {"x-hc-slug": "", "authorization": f"Bearer {beta}", **good_versions},
    ]
    responses = [_post(world, BETA_HOST, headers) for headers in cases]
    # A correct token for a disabled tenant must be refused with the same 401.
    world.registry.set_status("beta", "disabled")
    responses.append(_post(world, BETA_HOST, {"x-hc-slug": "beta", "authorization": f"Bearer {beta}", **good_versions}))
    world.registry.set_status("beta", "active")

    for response in responses:
        assert response.status_code == 401
        assert response.content == UNAUTHORIZED
        assert response.headers["content-type"].startswith("application/json")
    assert world.registry.get("beta") == before
    assert world.relay.requests == []


def test_version_report_stores_versions(world: World, beta: str) -> None:
    before = world.registry.get("beta")
    assert before is not None and before.last_seen is None

    response = _post(
        world,
        BETA_HOST,
        {
            "x-hc-slug": "beta",
            **_auth(beta),
            "x-hc-backend-version": "2.4.1",
            "x-hc-api-version": "7",
        },
        # The body is never read, so anything sent here must be ignored.
        content=b'{"backend_version": "ignored", "api_version": 99}',
    )

    assert response.status_code == 204
    assert response.content == b""
    tenant = world.registry.get("beta")
    assert tenant is not None
    assert tenant.backend_version == "2.4.1"
    assert tenant.api_version == 7
    assert tenant.last_seen is not None
    assert world.relay.requests == []


@pytest.mark.parametrize(
    ("backend", "api"),
    [
        ("2.0.0", "abc"),
        ("2.0.0", "0"),
        ("2.0.0", "1.5"),
        ("2.0.0", "1000001"),
        ("2.0.0", "-3"),
        ("2.0.0", ""),
        ("", "2"),
        ("x" * 65, "2"),
        ("vérsion".encode(), "2"),
        ("2.0.0", "99999999999999999999999"),
        # Arabic-Indic digits: sent as UTF-8 bytes, which the app reads as latin-1 text and rejects.
        ("2.0.0", "١٢".encode()),
        ("2.0.0", "+5"),
        ("2.0.0", "5_0"),
        ("2.0.0", "1e3"),
        ("2.0.0", "-1"),
        ("2.0.0", "05x"),
    ],
)
def test_version_report_bad_version_400(world: World, beta: str, backend: Any, api: Any) -> None:
    before = world.registry.get("beta")
    headers = {
        "x-hc-slug": "beta",
        **_auth(beta),
        "x-hc-backend-version": backend,
        "x-hc-api-version": api,
    }

    response = _post(world, BETA_HOST, headers)

    assert response.status_code == 400
    assert response.content == BAD_VERSION
    assert world.registry.get("beta") == before


def test_version_report_not_forwarded_and_has_security_headers(world: World, beta: str) -> None:
    good = {"x-hc-slug": "beta", **_auth(beta), "x-hc-backend-version": "2.0.0", "x-hc-api-version": "2"}
    response = _post(world, BETA_HOST, good)
    refused = _post(world, BETA_HOST, {"x-hc-slug": "beta", "x-hc-backend-version": "2.0.0"})
    bad_version = _post(world, BETA_HOST, {**good, "x-hc-api-version": "abc"})
    wrong_method = send(world.app(), "GET", VERSION_PATH, host=BETA_HOST, headers=good)

    assert response.status_code == 204
    assert refused.status_code == 401
    assert bad_version.status_code == 400
    assert wrong_method.status_code == 405
    assert world.relay.requests == []
    for name, value in (
        ("strict-transport-security", "max-age=31536000; includeSubDomains"),
        ("x-content-type-options", "nosniff"),
    ):
        for answer in (response, refused, bad_version, wrong_method):
            assert answer.headers[name] == value


def test_version_report_head_is_405(world: World, beta: str) -> None:
    response = send(
        world.app(),
        "HEAD",
        VERSION_PATH,
        host=BETA_HOST,
        headers={"x-hc-slug": "beta", **_auth(beta), "x-hc-backend-version": "2.0.0", "x-hc-api-version": "2"},
    )

    assert response.status_code == 405
    assert response.headers["allow"] == "POST"
    assert response.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert world.relay.requests == []


def _direct_post(world: World, raw_headers: list[tuple[bytes, bytes]]) -> Response:
    """Call the handler with a Starlette Request built from raw header bytes, bypassing the HTTP client."""
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": VERSION_PATH,
        "raw_path": VERSION_PATH.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": raw_headers,
        "server": ("gateway.local", 80),
        "client": ("127.0.0.1", 50000),
    }

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def go() -> Response:
        return await handle_version_report(Request(scope, receive), world.registry)

    return asyncio.run(go())


def _raw_headers(token: str, api: bytes) -> list[tuple[bytes, bytes]]:
    return [
        (b"x-hc-slug", b"beta"),
        (b"authorization", f"Bearer {token}".encode()),
        (b"x-hc-backend-version", b"2.0.0"),
        (b"x-hc-api-version", api),
    ]


def test_version_report_padded_api_version_direct_scope(world: World, beta: str) -> None:
    # The HTTP server strips optional whitespace around a header value before the app sees it, so a
    # padded value never reaches the handler from a real client. The handler itself does NOT trim:
    # b" 5 " is refused with 400 (deliberately strict), while the unpadded b"5" is accepted as a control.
    control = _direct_post(world, _raw_headers(beta, b"5"))
    padded = _direct_post(world, _raw_headers(beta, b" 5 "))

    assert control.status_code == 204
    assert padded.status_code == 400
    assert padded.body == BAD_VERSION
    tenant = world.registry.get("beta")
    assert tenant is not None and tenant.api_version == 5  # set by the control call only


@pytest.mark.parametrize("method", ["GET", "PUT", "PATCH", "DELETE", "OPTIONS"])
def test_version_report_wrong_method_405(world: World, beta: str, method: str) -> None:
    response = send(
        world.app(),
        method,
        VERSION_PATH,
        host=BETA_HOST,
        headers={"x-hc-slug": "beta", **_auth(beta), "x-hc-backend-version": "2.0.0", "x-hc-api-version": "2"},
    )

    assert response.status_code == 405
    assert response.headers["allow"] == "POST"
    assert world.relay.requests == []


def test_version_report_token_never_logged(world: World, beta: str, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    version_mark = "BACKEND-VERSION-MARK-9"

    response = _post(
        world,
        BETA_HOST,
        {
            "x-hc-slug": "beta",
            **_auth(beta),
            "x-hc-backend-version": version_mark,
            "x-hc-api-version": "3",
        },
    )
    refused = _post(world, BETA_HOST, {"x-hc-slug": "beta", "authorization": f"Bearer {BETA_TOKEN_MARK}"})

    assert response.status_code == 204
    assert refused.status_code == 401
    gateway_records = [r for r in caplog.records if r.name == "gateway"]
    assert len(gateway_records) == 2
    for record in caplog.records:
        assert beta not in record.getMessage()
        assert BETA_TOKEN_MARK not in record.getMessage()
        assert version_mark not in record.getMessage()
    assert beta not in caplog.text
    assert BETA_TOKEN_MARK not in caplog.text
    assert version_mark not in caplog.text


def test_version_report_works_on_unknown_host(world: World, beta: str) -> None:
    response = _post(
        world,
        UNKNOWN_HOST,
        {"x-hc-slug": "beta", **_auth(beta), "x-hc-backend-version": "2.0.0", "x-hc-api-version": "5"},
    )

    assert response.status_code == 204
    tenant = world.registry.get("beta")
    assert tenant is not None and tenant.api_version == 5
    assert world.relay.requests == []


def test_existing_tenant_routes_unchanged(world: World) -> None:
    response = send(world.app(), "GET", "/", host=ACME_HOST)

    assert response.status_code == 200
    assert b"OLD-INDEX" in response.content
    assert response.headers["cache-control"] == "no-cache"
