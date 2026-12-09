"""The MCP switch in the gateway app: a tenant without MCP in its plan is refused before any limit or forward."""

from __future__ import annotations

from typing import Any

import pytest
from starlette.testclient import TestClient

from gateway.app import create_app
from gateway.entitlements import EntitlementCache
from gateway.ratelimit import FixedWindowLimiter
from gateway.tests.conftest import (
    ACME_HOST,
    BASE_DOMAIN,
    DEFAULT_MAX_BODY,
    VHOST_DOMAIN,
    World,
    send_many,
    send_raw_many,
)

BETA_HOST = "beta.hr.example.test"


class Proxy:
    """A fake AI proxy answer: change ``tenants`` and the next refresh picks it up."""

    def __init__(self, tenants: dict[str, bool]) -> None:
        self.tenants = dict(tenants)
        self.fail = False
        self.calls = 0

    def __call__(self) -> dict[str, bool]:
        self.calls += 1
        if self.fail:
            raise RuntimeError("proxy unreachable")
        return dict(self.tenants)


def _entitled_app(world: World, proxy: Proxy, per_minute: int = 0) -> tuple[Any, EntitlementCache]:
    cache = EntitlementCache(fetch=proxy)
    cache.refresh()
    app = create_app(
        world.registry,
        world.builds,
        world.relay.url,
        VHOST_DOMAIN,
        DEFAULT_MAX_BODY,
        BASE_DOMAIN,
        mcp_limiter=FixedWindowLimiter(per_minute) if per_minute else None,
        entitlements=cache,
    )
    return app, cache


def test_mcp_refused_with_403_when_plan_is_off(world: World) -> None:
    app, _ = _entitled_app(world, Proxy({"acme": False}))

    (response,) = send_many(app, [("POST", "/api/mcp", ACME_HOST, {"content": b"BODY"})])

    assert response.status_code == 403
    assert response.json() == {"code": "mcp_not_in_plan"}
    assert world.relay.requests == []


@pytest.mark.parametrize("method", ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def test_every_method_is_refused_when_off(world: World, method: str) -> None:
    app, _ = _entitled_app(world, Proxy({"acme": False}))

    (response,) = send_many(app, [(method, "/api/mcp", ACME_HOST, {})])

    assert response.status_code == 403
    assert response.json() == {"code": "mcp_not_in_plan"}
    assert world.relay.requests == []


def test_mcp_is_forwarded_when_on(world: World) -> None:
    app, _ = _entitled_app(world, Proxy({"acme": True}))

    (response,) = send_many(app, [("POST", "/api/mcp", ACME_HOST, {})])

    assert response.status_code == 200
    assert len(world.relay.requests) == 1


def test_refused_call_does_not_use_the_limiter(world: World) -> None:
    # Limit 1. Three refused calls must not spend it: once the tenant is switched on, the first call passes.
    proxy = Proxy({"acme": False})
    app, cache = _entitled_app(world, proxy, per_minute=1)

    refused = send_many(app, [("POST", "/api/mcp", ACME_HOST, {})] * 3)
    assert [r.status_code for r in refused] == [403, 403, 403]

    proxy.tenants["acme"] = True
    cache.refresh()
    allowed = send_many(app, [("POST", "/api/mcp", ACME_HOST, {}), ("POST", "/api/mcp", ACME_HOST, {})])

    assert [r.status_code for r in allowed] == [200, 429]


def test_refusal_is_per_tenant(world: World) -> None:
    world.add_tenant("beta", api_version=1)
    app, _ = _entitled_app(world, Proxy({"acme": False, "beta": True}))

    acme, beta = send_many(app, [("POST", "/api/mcp", ACME_HOST, {}), ("POST", "/api/mcp", BETA_HOST, {})])

    assert acme.status_code == 403
    assert beta.status_code == 200


def test_missing_tenant_in_snapshot_is_refused(world: World) -> None:
    app, _ = _entitled_app(world, Proxy({}))

    (response,) = send_many(app, [("POST", "/api/mcp", ACME_HOST, {})])

    assert response.status_code == 403


@pytest.mark.parametrize("variant", [b"/api/./mcp", b"/api/mcp/", b"/api/mcp/.", b"/api/x/%2E%2E/mcp", b"/api/%2e/mcp"])
def test_dotted_and_slash_variants_are_refused_when_off(world: World, variant: bytes) -> None:
    app, _ = _entitled_app(world, Proxy({"acme": False}))

    statuses = [status for status, _ in send_raw_many(app, [variant, b"/api/mcp"])]

    assert statuses == [403, 403]
    assert world.relay.requests == []


def test_non_mcp_api_path_is_unaffected_when_off(world: World) -> None:
    app, _ = _entitled_app(world, Proxy({"acme": False}))

    responses = send_many(app, [("POST", "/api/v1/notes", ACME_HOST, {}), ("POST", "/api/mcpx", ACME_HOST, {})])

    assert [r.status_code for r in responses] == [200, 200]
    assert len(world.relay.requests) == 2


def test_not_configured_keeps_mcp_open(world: World) -> None:
    app = world.app()

    responses = send_many(app, [("POST", "/api/mcp", ACME_HOST, {})] * 3)

    assert [r.status_code for r in responses] == [200, 200, 200]


def test_startup_loads_the_snapshot_before_the_first_request(world: World) -> None:
    proxy = Proxy({"acme": True})
    cache = EntitlementCache(fetch=proxy, refresh_seconds=3600)
    app = create_app(
        world.registry,
        world.builds,
        world.relay.url,
        VHOST_DOMAIN,
        DEFAULT_MAX_BODY,
        BASE_DOMAIN,
        entitlements=cache,
    )

    with TestClient(app) as client:
        response = client.post("/api/mcp", headers={"host": ACME_HOST})

    assert response.status_code == 200
    assert proxy.calls >= 1


def test_failed_startup_refresh_does_not_stop_startup(world: World) -> None:
    proxy = Proxy({"acme": True})
    proxy.fail = True
    cache = EntitlementCache(fetch=proxy, refresh_seconds=3600)
    app = create_app(
        world.registry,
        world.builds,
        world.relay.url,
        VHOST_DOMAIN,
        DEFAULT_MAX_BODY,
        BASE_DOMAIN,
        entitlements=cache,
    )

    with TestClient(app) as client:
        response = client.post("/api/mcp", headers={"host": ACME_HOST})
        page = client.get("/", headers={"host": ACME_HOST})

    assert response.status_code == 403
    assert page.status_code != 500


def test_shutdown_completes_while_the_refresh_loop_sleeps(world: World) -> None:
    proxy = Proxy({"acme": True})
    cache = EntitlementCache(fetch=proxy, refresh_seconds=3600)
    app = create_app(
        world.registry,
        world.builds,
        world.relay.url,
        VHOST_DOMAIN,
        DEFAULT_MAX_BODY,
        BASE_DOMAIN,
        entitlements=cache,
    )

    with TestClient(app):
        pass

    assert proxy.calls >= 1
