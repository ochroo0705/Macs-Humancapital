from __future__ import annotations

import json
import logging
import os
import shutil
from pathlib import Path

import pytest

import gateway.__main__ as entry
from gateway.app import create_app, tenant_slug
from gateway.csp import csp_for
from gateway.pages import not_found_page, update_pending_page
from gateway.ratelimit import FixedWindowLimiter
from gateway.tests.conftest import (
    ACME_HOST,
    BASE_DOMAIN,
    DEFAULT_MAX_BODY,
    VHOST_DOMAIN,
    World,
    make_build,
    send,
    send_many,
    send_raw_many,
)

NOT_FOUND_HOSTS = ["nobody.hr.example.test", "hr.example.test", "a.b.hr.example.test", "acme.other.test"]


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("acme.hr.example.test", "acme"),
        ("ACME.HR.example.test", "acme"),
        ("acme.hr.example.test:8443", "acme"),
        ("acme.hr.example.test.", "acme"),
        ("acme.hr.example.test.:443", "acme"),
        ("hr.example.test", None),
        ("x.acme.hr.example.test", None),
        ("acme.other.test", None),
        ("acme2.hr.example.test", "acme2"),
        ("", None),
    ],
)
def test_tenant_slug_rules(host: str, expected: str | None) -> None:
    assert tenant_slug(host, BASE_DOMAIN) == expected


def test_unknown_host_not_found(world: World) -> None:
    calls = []
    for host in NOT_FOUND_HOSTS:
        calls.append(("GET", "/", host, {}))
        calls.append(("GET", "/api/x", host, {}))

    responses = send_many(world.app(), calls)

    for response in responses:
        assert response.status_code == 404
        assert response.content == not_found_page()
    assert world.relay.requests == []


def test_disabled_tenant_not_found(world: World) -> None:
    world.registry.set_status("acme", "disabled")

    responses = send_many(
        world.app(),
        [("GET", "/", ACME_HOST, {}), ("GET", "/api/x", ACME_HOST, {}), ("GET", "/assets/app.js", ACME_HOST, {})],
    )

    assert [r.status_code for r in responses] == [404, 404, 404]
    assert all(r.content == not_found_page() for r in responses)
    assert world.relay.requests == []


def test_host_with_port_and_caps_resolves(world: World) -> None:
    responses = send_many(
        world.app(),
        [("GET", "/", "ACME.hr.example.test:8443", {}), ("GET", "/", "acme.hr.example.test.", {})],
    )

    assert [r.status_code for r in responses] == [200, 200]
    assert all(b"OLD-INDEX" in r.content for r in responses)


def test_acme_and_acme2_do_not_cross(world: World) -> None:
    world.add_tenant("acme2", api_version=3)
    make_build(
        world.builds,
        "b3",
        3,
        "2026-06-01T00:00:00+00:00",
        index="<!doctype html><title>NEW-INDEX</title>",
    )

    responses = send_many(
        world.app(),
        [
            ("GET", "/", "acme.hr.example.test", {}),
            ("GET", "/", "acme2.hr.example.test", {}),
            ("GET", "/api/x", "acme.hr.example.test", {}),
            ("GET", "/api/x", "acme2.hr.example.test", {}),
        ],
    )

    assert b"OLD-INDEX" in responses[0].content
    assert b"NEW-INDEX" in responses[1].content
    hosts = [dict(r["headers"])["host"] for r in world.relay.requests]
    assert hosts == [f"acme.{VHOST_DOMAIN}", f"acme2.{VHOST_DOMAIN}"]


def test_root_serves_index_of_picked_build(world: World) -> None:
    make_build(world.builds, "b2", 1, "2026-06-01T00:00:00+00:00", index="<!doctype html><title>NEWEST</title>")
    make_build(world.builds, "b9", 9, "2026-12-01T00:00:00+00:00", index="<!doctype html><title>TOO-NEW</title>")

    response = send(world.app(), "GET", "/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"
    assert b"NEWEST" in response.content
    assert b"TOO-NEW" not in response.content


def test_tenant_too_old_gets_update_pending(world: World) -> None:
    shutil.rmtree(world.builds / "b1")
    make_build(world.builds, "b5", 5, "2026-06-01T00:00:00+00:00")

    page = send(world.app(), "GET", "/employees/12/")
    api = send(world.app(), "GET", "/api/x")

    assert page.status_code == 503
    assert page.content == update_pending_page()
    assert page.headers["content-type"].startswith("text/html")
    # The API does not depend on the SPA build, so it still reaches the relay.
    assert api.status_code == 200


def test_spa_fallback_and_asset_cache_headers(world: World) -> None:
    (world.builds / "b1" / "robots.txt").write_text("User-agent: *", encoding="utf-8")

    responses = send_many(
        world.app(),
        [
            ("GET", "/assets/app.js", ACME_HOST, {}),
            ("GET", "/assets/missing.js", ACME_HOST, {}),
            ("GET", "/employees/12/", ACME_HOST, {}),
            ("GET", "/robots.txt", ACME_HOST, {}),
            ("POST", "/employees/12/", ACME_HOST, {}),
        ],
    )
    asset, missing, spa, robots, post = responses

    assert asset.status_code == 200
    assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert missing.status_code == 404
    assert spa.status_code == 200
    assert b"OLD-INDEX" in spa.content
    assert spa.headers["cache-control"] == "no-cache"
    assert robots.status_code == 200
    assert robots.content == b"User-agent: *"
    assert post.status_code == 405
    assert world.relay.requests == []


def test_path_traversal_blocked(world: World) -> None:
    (world.builds / "secret.txt").write_text("SECRET-ONE", encoding="utf-8")
    (world.tmp / "top-secret.txt").write_text("SECRET-TWO", encoding="utf-8")

    paths = ["/%2e%2e/secret.txt", "/%2e%2e%2fsecret.txt", "/..%2f..%2ftop-secret.txt", "/assets/..%2f..%2fsecret.txt"]
    responses = send_many(world.app(), [("GET", p, ACME_HOST, {}) for p in paths])

    for response in responses:
        assert b"SECRET" not in response.content


def test_static_and_media_404(world: World) -> None:
    responses = send_many(
        world.app(),
        [("GET", "/static/app.js", ACME_HOST, {}), ("GET", "/media/photo.png", ACME_HOST, {})],
    )

    assert [r.status_code for r in responses] == [404, 404]
    assert all(r.headers["content-type"].startswith("text/plain") for r in responses)
    assert world.relay.requests == []


def test_logs_have_no_body(world: World, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="gateway")

    response = send(
        world.app(),
        "POST",
        "/api/notes?token=QUERYSECRET",
        content=b"BODYSECRET",
        headers={"X-Api-Key": "HEADERSECRET"},
    )

    assert response.status_code == 200
    records = [r for r in caplog.records if r.name == "gateway"]
    assert len(records) == 1
    message = records[0].getMessage()
    assert "POST" in message
    assert "/api/notes" in message
    assert "200" in message
    for secret in ("QUERYSECRET", "BODYSECRET", "HEADERSECRET", "token="):
        assert secret not in message
    assert "?" not in message
    assert VHOST_DOMAIN not in caplog.text


def test_lookalike_hosts_not_found(world: World) -> None:
    hosts = ["evilacme.hr.example.test", "acme.hr.example.test.evil.com", "a.b.hr.example.test"]
    calls = [
        (method, path, host, {})
        for host in hosts
        for method, path in [("GET", "/"), ("GET", "/api/x"), ("GET", "/apply/x")]
    ]

    responses = send_many(world.app(), calls)

    assert all(r.status_code == 404 and r.content == not_found_page() for r in responses)
    assert world.relay.requests == []


def test_prefix_lookalikes_are_not_forwarded(world: World) -> None:
    responses = send_many(world.app(), [("GET", "/applyx", ACME_HOST, {}), ("GET", "/apiary", ACME_HOST, {})])

    assert [r.status_code for r in responses] == [200, 200]
    assert all(b"OLD-INDEX" in r.content for r in responses)
    assert world.relay.requests == []


def test_symlink_inside_build_pointing_outside_is_not_served(world: World) -> None:
    secret = world.tmp / "escape-secret.txt"
    secret.write_text("SECRET-LINK", encoding="utf-8")
    link = world.builds / "b1" / "assets" / "escape.txt"
    try:
        os.symlink(secret, link)
    except OSError:
        pytest.skip("creating symlinks needs extra privilege on this Windows account")

    response = send(world.app(), "GET", "/assets/escape.txt")

    assert b"SECRET-LINK" not in response.content
    assert response.status_code == 404


def test_apply_token_redacted_in_logs(world: World, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="gateway")

    response = send(world.app(), "GET", "/apply/SECRET123/x?q=1")

    assert response.status_code == 200
    messages = [r.getMessage() for r in caplog.records if r.name == "gateway"]
    assert len(messages) == 1
    assert "/apply/<redacted>/x" in messages[0]
    assert "SECRET123" not in caplog.text


@pytest.fixture
def no_logging_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """main() calls logging.basicConfig; stub it so the test does not change the process's logging."""
    monkeypatch.setattr(entry.logging, "basicConfig", lambda **kwargs: None)


@pytest.mark.parametrize(
    "path",
    [
        "/%61pply/SECRET123/x",
        "/apply%2FSECRET123/x",
        "/apply/SECRET%2F123",
        "/api/v1/apply/SECRET123",
        "/api/v1/apply/SECRET123/draft",
        "/api/v1/apply/SECRET123/submit",
        "/api/v1/%61pply/SECRET123",
    ],
)
def test_encoded_apply_paths_redacted_in_logs(world: World, caplog: pytest.LogCaptureFixture, path: str) -> None:
    caplog.set_level(logging.INFO, logger="gateway")

    send(world.app(), "GET", path)

    records = [r for r in caplog.records if r.name == "gateway"]
    assert len(records) == 1
    assert "<redacted>" in records[0].getMessage()
    for record in records:
        assert "SECRET" not in record.getMessage()
        assert all("SECRET" not in str(arg) for arg in record.args)
    assert "SECRET" not in caplog.text


def test_main_disables_uvicorn_access_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_logging_config: None
) -> None:
    captured: dict = {}
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **kwargs: captured.update(kwargs))
    monkeypatch.delenv("GATEWAY_TLS_CERT", raising=False)
    monkeypatch.delenv("GATEWAY_TLS_KEY", raising=False)
    monkeypatch.setenv("GATEWAY_BASE_DOMAIN", BASE_DOMAIN)
    monkeypatch.setenv("GATEWAY_REGISTRY", str(tmp_path / "registry.sqlite3"))

    entry.main()

    assert captured["access_log"] is False


def test_main_requires_base_domain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_logging_config: None) -> None:
    monkeypatch.delenv("GATEWAY_BASE_DOMAIN", raising=False)
    monkeypatch.delenv("GATEWAY_TLS_CERT", raising=False)
    monkeypatch.delenv("GATEWAY_TLS_KEY", raising=False)
    monkeypatch.setenv("GATEWAY_REGISTRY", str(tmp_path / "registry.sqlite3"))

    with pytest.raises(SystemExit, match="GATEWAY_BASE_DOMAIN"):
        entry.main()


def test_forwarded_request_logs_no_url_even_with_root_at_info(world: World, caplog: pytest.LogCaptureFixture) -> None:
    # httpx2 logs the full upstream URL at INFO. With the root at INFO, neither the token nor the query may appear.
    caplog.set_level(logging.INFO)

    response = send(world.app(), "GET", "/api/v1/apply/SECRET123?x=SECRETQ")

    assert response.status_code == 200
    assert any("<redacted>" in r.getMessage() for r in caplog.records if r.name == "gateway")
    for record in caplog.records:
        message = record.getMessage()
        assert "SECRET123" not in message
        assert "SECRETQ" not in message
    assert "SECRET123" not in caplog.text
    assert "SECRETQ" not in caplog.text


APPLY_PAGE_HTML = "<!doctype html><script>boot()</script><title>APPLY-PAGE</title>"


def test_get_apply_serves_build_apply_page(world: World) -> None:
    (world.builds / "b1" / "apply.html").write_text(APPLY_PAGE_HTML, encoding="utf-8")

    response = send(world.app(), "GET", "/apply/tok/")

    assert response.status_code == 200
    assert b"APPLY-PAGE" in response.content
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-security-policy"] == csp_for(APPLY_PAGE_HTML)
    assert world.relay.requests == []


def test_post_apply_still_relayed(world: World) -> None:
    (world.builds / "b1" / "apply.html").write_text(APPLY_PAGE_HTML, encoding="utf-8")

    response = send(world.app(), "POST", "/apply/tok/", content=b"x")

    assert response.status_code == 200
    assert b"APPLY-PAGE" not in response.content
    assert [r["path"] for r in world.relay.requests] == ["/apply/tok/"]


def test_get_apply_without_apply_html_falls_back_to_relay(world: World) -> None:
    response = send(world.app(), "GET", "/apply/tok/")

    assert response.status_code == 200
    assert [r["path"] for r in world.relay.requests] == ["/apply/tok/"]


BETA_HOST = "beta.hr.example.test"


def _limited_app(world: World, per_minute: int, per_client: FixedWindowLimiter | None = None):
    return create_app(
        world.registry,
        world.builds,
        world.relay.url,
        VHOST_DOMAIN,
        DEFAULT_MAX_BODY,
        BASE_DOMAIN,
        mcp_limiter=FixedWindowLimiter(per_minute),
        mcp_client_limiter=per_client,
    )


def test_mcp_path_is_limited_per_tenant_with_429_and_retry_after(world: World) -> None:
    world.add_tenant("beta", api_version=1)
    app = _limited_app(world, 2)

    calls = [
        ("POST", "/api/mcp", ACME_HOST, {}),
        ("GET", "/api/mcp/", ACME_HOST, {}),
        ("POST", "/api/mcp", ACME_HOST, {}),
        ("DELETE", "/api/mcp", BETA_HOST, {}),
    ]
    first, second, refused, other_tenant = send_many(app, calls)

    assert first.status_code == 200
    assert second.status_code == 200
    assert refused.status_code == 429
    assert refused.json() == {"error": "rate limited"}
    retry_after = refused.headers["retry-after"]
    assert retry_after.isdigit() and 1 <= int(retry_after) <= 60
    assert refused.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"
    assert other_tenant.status_code == 200
    # The refused request never reached the relay: two acme calls and one beta call only.
    assert len(world.relay.requests) == 3
    hosts = [dict(r["headers"])["host"] for r in world.relay.requests]
    assert hosts == [f"acme.{VHOST_DOMAIN}", f"acme.{VHOST_DOMAIN}", f"beta.{VHOST_DOMAIN}"]


def test_other_api_paths_are_not_limited(world: World) -> None:
    app = _limited_app(world, 1)

    responses = send_many(
        app,
        [
            ("POST", "/api/v1/notes", ACME_HOST, {}),
            ("POST", "/api/v1/notes", ACME_HOST, {}),
            ("POST", "/api/mcpx", ACME_HOST, {}),
            ("POST", "/api/mcp/extra", ACME_HOST, {}),
            ("POST", "/api/mcp", ACME_HOST, {}),
        ],
    )

    assert [r.status_code for r in responses] == [200, 200, 200, 200, 200]
    assert len(world.relay.requests) == 5


def test_limit_does_not_log_or_read_the_body(world: World, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="gateway")
    app = _limited_app(world, 1)

    send_many(app, [("POST", "/api/mcp", ACME_HOST, {"content": b"BODYSECRET"})])
    refused = send_many(app, [("POST", "/api/mcp", ACME_HOST, {"content": b"BODYSECRET"})])[0]

    assert refused.status_code == 429
    records = [r for r in caplog.records if r.name == "gateway"]
    assert len(records) == 2
    assert records[1].getMessage().split()[-2] == "429"
    assert "BODYSECRET" not in caplog.text
    assert "Bearer" not in caplog.text
    assert len(world.relay.requests) == 1


def test_no_limiter_keeps_mcp_path_unlimited(world: World) -> None:
    responses = send_many(world.app(), [("POST", "/api/mcp", ACME_HOST, {}) for _ in range(5)])

    assert [r.status_code for r in responses] == [200] * 5


@pytest.mark.parametrize("value", ["abc", "-1", "1.5"])
def test_mcp_per_minute_rejects_bad_values(value: str) -> None:
    with pytest.raises(SystemExit, match="GATEWAY_MCP_PER_MINUTE"):
        entry.mcp_per_minute({"GATEWAY_MCP_PER_MINUTE": value})


def test_mcp_per_minute_defaults_to_600_and_accepts_zero() -> None:
    assert entry.mcp_per_minute({}) == 600
    assert entry.mcp_per_minute({"GATEWAY_MCP_PER_MINUTE": ""}) == 600
    assert entry.mcp_per_minute({"GATEWAY_MCP_PER_MINUTE": "0"}) == 0
    assert entry.mcp_per_minute({"GATEWAY_MCP_PER_MINUTE": " 30 "}) == 30


MCP_VARIANTS = [
    b"/api/./mcp",
    b"/api/x/../mcp",
    b"/api/../api/mcp",
    b"/api/mcp/.",
    b"/api/mcp/./",
    b"/api/mcp/../mcp",
    b"/api/%2E/mcp",
    b"/api/%2e/mcp",
    b"/api/x/%2E%2E/mcp",
    b"/api/mcp/%2E",
    b"/api/mcp%2F",
    b"/api/%6Dcp",
]


@pytest.mark.parametrize("variant", MCP_VARIANTS, ids=lambda v: v.decode())
def test_mcp_path_variants_share_the_tenant_limit(world: World, variant: bytes) -> None:
    app = _limited_app(world, 2)

    statuses = [status for status, _ in send_raw_many(app, [b"/api/mcp", b"/api/mcp", variant])]

    assert statuses == [200, 200, 429]
    # Two plain calls reached the relay; the variant was refused and not forwarded.
    assert len(world.relay.requests) == 2


def test_mcp_variants_mixed_with_plain_calls_count_together(world: World) -> None:
    app = _limited_app(world, 3)

    statuses = [
        status for status, _ in send_raw_many(app, [b"/api/./mcp", b"/api/mcp", b"/api/x/%2E%2E/mcp", b"/api/mcp/."])
    ]

    assert statuses == [200, 200, 200, 429]
    assert len(world.relay.requests) == 3


def test_dotted_paths_that_are_not_mcp_are_not_limited(world: World) -> None:
    app = _limited_app(world, 1)

    statuses = [
        status for status, _ in send_raw_many(app, [b"/api/x/../v1/notes", b"/api/x/../v1/notes", b"/api/./mcpx"])
    ]

    assert statuses == [200, 200, 200]


APPLY_VARIANTS = [
    b"/api/./v1/apply/SECRET123/x",
    b"/api/x/%2E%2E/v1/apply/SECRET123",
    b"/api/v1/apply/./SECRET123",
    b"/api/v1/%2E/apply/SECRET123/draft",
    b"/apply/./SECRET123/",
    b"/apply/%2E/SECRET123/x",
    b"/apply/../apply/SECRET123/x",
]


@pytest.mark.parametrize("path", APPLY_VARIANTS, ids=lambda v: v.decode())
def test_dotted_apply_paths_redacted_in_logs(world: World, caplog: pytest.LogCaptureFixture, path: bytes) -> None:
    caplog.set_level(logging.INFO)

    send_raw_many(world.app(), [path])

    records = [r for r in caplog.records if r.name == "gateway"]
    assert len(records) == 1
    assert "<redacted>" in records[0].getMessage()
    assert "SECRET123" not in caplog.text


def _client_app(world: World, tenant_limit: int, client_limit: int) -> tuple:
    client_limiter = FixedWindowLimiter(client_limit, max_keys=10_000)
    app = _limited_app(world, tenant_limit, per_client=client_limiter)
    return app, client_limiter


def test_flooding_client_is_limited_while_another_client_is_allowed(world: World) -> None:
    app, _ = _client_app(world, tenant_limit=100, client_limit=2)

    statuses = send_raw_many(
        app,
        [b"/api/mcp"] * 4,
        peers=["10.0.0.1", "10.0.0.1", "10.0.0.1", "10.0.0.2"],
    )

    assert [status for status, _ in statuses] == [200, 200, 429, 200]
    assert json.loads(statuses[2][1]) == {"error": "rate limited"}


def test_refused_flood_does_not_use_the_tenant_bucket(world: World) -> None:
    # Tenant bucket 3, client bucket 2. Client A sends 5: two pass, three are refused by its own bucket.
    # Client B's single call must still pass, because only A's two passing calls used the tenant bucket.
    app, _ = _client_app(world, tenant_limit=3, client_limit=2)

    statuses = send_raw_many(
        app,
        [b"/api/mcp"] * 6,
        peers=["10.0.0.1"] * 5 + ["10.0.0.2"],
    )

    assert [status for status, _ in statuses] == [200, 200, 429, 429, 429, 200]
    assert len(world.relay.requests) == 3


def test_tenant_bucket_still_limits_many_clients_combined(world: World) -> None:
    app, _ = _client_app(world, tenant_limit=3, client_limit=10)

    statuses = send_raw_many(
        app,
        [b"/api/mcp"] * 4,
        peers=["10.0.0.1", "10.0.0.2", "10.0.0.3", "10.0.0.4"],
    )

    assert [status for status, _ in statuses] == [200, 200, 200, 429]
    assert len(world.relay.requests) == 3


@pytest.mark.parametrize("variant", MCP_VARIANTS, ids=lambda v: v.decode())
def test_mcp_variants_share_the_client_bucket(world: World, variant: bytes) -> None:
    app, _ = _client_app(world, tenant_limit=100, client_limit=2)

    statuses = [status for status, _ in send_raw_many(app, [b"/api/mcp", b"/api/mcp", variant])]

    assert statuses == [200, 200, 429]


def test_unknown_and_disabled_tenants_create_no_client_keys(world: World) -> None:
    app, client_limiter = _client_app(world, tenant_limit=100, client_limit=2)

    send_many(
        app,
        [("POST", "/api/mcp", "nobody.hr.example.test", {}), ("POST", "/api/mcp", "acme.other.test", {})],
    )
    assert client_limiter._windows == {}

    world.registry.set_status("acme", "disabled")
    send_many(app, [("POST", "/api/mcp", ACME_HOST, {})])
    assert client_limiter._windows == {}


def test_full_client_table_refuses_a_new_client_with_429(world: World) -> None:
    client_limiter = FixedWindowLimiter(100, max_keys=1)
    app = _limited_app(world, 100, per_client=client_limiter)

    statuses = send_raw_many(app, [b"/api/mcp"] * 3, peers=["10.0.0.1", "10.0.0.2", "10.0.0.1"])

    assert [status for status, _ in statuses] == [200, 429, 200]
    assert json.loads(statuses[1][1]) == {"error": "rate limited"}
    assert len(client_limiter._windows) == 1


def test_client_limit_zero_is_off(world: World) -> None:
    app = _limited_app(world, 100, per_client=FixedWindowLimiter(0))

    statuses = send_raw_many(app, [b"/api/mcp"] * 5, peers=["10.0.0.1"] * 5)

    assert [status for status, _ in statuses] == [200] * 5


@pytest.mark.parametrize("value", ["abc", "-1", "1.5"])
def test_mcp_per_ip_per_minute_rejects_bad_values(value: str) -> None:
    with pytest.raises(SystemExit, match="GATEWAY_MCP_PER_IP_PER_MINUTE"):
        entry.mcp_per_ip_per_minute({"GATEWAY_MCP_PER_IP_PER_MINUTE": value})


def test_mcp_per_ip_per_minute_defaults_to_120_and_accepts_zero() -> None:
    assert entry.mcp_per_ip_per_minute({}) == 120
    assert entry.mcp_per_ip_per_minute({"GATEWAY_MCP_PER_IP_PER_MINUTE": ""}) == 120
    assert entry.mcp_per_ip_per_minute({"GATEWAY_MCP_PER_IP_PER_MINUTE": "0"}) == 0
    assert entry.mcp_per_ip_per_minute({"GATEWAY_MCP_PER_IP_PER_MINUTE": " 45 "}) == 45


def test_main_wires_both_mcp_limiters(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_logging_config: None) -> None:
    seen: dict = {}

    def fake_create_app(*args, **kwargs):
        seen.update(kwargs)
        return object()

    monkeypatch.setattr(entry, "create_app", fake_create_app)
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **kwargs: None)
    monkeypatch.delenv("GATEWAY_TLS_CERT", raising=False)
    monkeypatch.delenv("GATEWAY_TLS_KEY", raising=False)
    monkeypatch.delenv("GATEWAY_MCP_PER_MINUTE", raising=False)
    monkeypatch.delenv("GATEWAY_MCP_PER_IP_PER_MINUTE", raising=False)
    monkeypatch.setenv("GATEWAY_BASE_DOMAIN", BASE_DOMAIN)
    monkeypatch.setenv("GATEWAY_REGISTRY", str(tmp_path / "registry.sqlite3"))

    entry.main()
    assert isinstance(seen["mcp_limiter"], FixedWindowLimiter)
    assert isinstance(seen["mcp_client_limiter"], FixedWindowLimiter)

    monkeypatch.setenv("GATEWAY_MCP_PER_IP_PER_MINUTE", "0")
    entry.main()
    assert seen["mcp_client_limiter"] is None
    assert isinstance(seen["mcp_limiter"], FixedWindowLimiter)
