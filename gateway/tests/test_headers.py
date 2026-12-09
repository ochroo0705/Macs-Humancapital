from __future__ import annotations

import base64
import hashlib
import logging
import os

import pytest

from gateway.csp import csp_for
from gateway.tests.conftest import ACME_HOST, World, send, send_many

HSTS = "max-age=31536000; includeSubDomains"
PAGE_CSP = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"
SAMPLE = '<!doctype html><script src="/assets/x.js"></script><script>window.early = 1;</script><title>t</title>'


def _sri(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode("ascii") + "'"


def _directive(policy: str, name: str) -> str:
    for part in policy.split(";"):
        part = part.strip()
        if part.split(" ", 1)[0] == name:
            return part
    raise AssertionError(f"no {name} directive in {policy!r}")


def test_csp_hash_matches_inline_script() -> None:
    policy = csp_for(SAMPLE)

    assert _sri("window.early = 1;") in policy
    assert policy.count("'sha256-") == 1
    assert "'self'" in _directive(policy, "script-src")


def test_csp_no_unsafe_inline() -> None:
    script_src = _directive(csp_for(SAMPLE), "script-src")

    assert "'unsafe-inline'" not in script_src
    assert "'unsafe-eval'" not in script_src


def test_csp_two_inline_scripts_two_hashes() -> None:
    html = "<script>one()</script><script>two()</script><script>one()</script>"

    script_src = _directive(csp_for(html), "script-src")

    assert script_src.split() == ["script-src", "'self'", _sri("one()"), _sri("two()")]


def test_csp_ignores_json_script_type() -> None:
    html = '<script type="application/json" id="data">{"a": 1}</script>'

    assert _directive(csp_for(html), "script-src").split() == ["script-src", "'self'"]


def test_csp_module_inline_script_is_hashed() -> None:
    html = '<script type="module">init()</script>'

    assert _directive(csp_for(html), "script-src").split() == ["script-src", "'self'", _sri("init()")]


def test_csp_skips_script_inside_html_comment() -> None:
    # Documented choice: a script inside an HTML comment is not executed, so it gets no hash.
    html = "<!-- <script>hidden()</script> --><script>shown()</script>"

    assert _directive(csp_for(html), "script-src").split() == ["script-src", "'self'", _sri("shown()")]


def test_csp_fixed_directives_present() -> None:
    policy = csp_for(SAMPLE)

    assert _directive(policy, "object-src") == "object-src 'none'"
    assert _directive(policy, "frame-ancestors") == "frame-ancestors 'none'"
    assert _directive(policy, "base-uri") == "base-uri 'self'"
    assert _directive(policy, "form-action") == "form-action 'self'"


def test_csp_allows_order_pdf_preview() -> None:
    # PreviewPanel.tsx shows the order-template PDF in an <iframe> whose src is a blob: URL.
    policy = csp_for(SAMPLE)

    assert _directive(policy, "frame-src") == "frame-src 'self' blob:"
    assert "blob:" in _directive(policy, "img-src").split()
    assert "blob:" in _directive(policy, "connect-src").split()
    assert _directive(policy, "object-src") == "object-src 'none'"


def test_hsts_and_nosniff_set(world: World) -> None:
    responses = send_many(
        world.app(),
        [
            ("GET", "/", ACME_HOST, {}),
            ("GET", "/api/x", ACME_HOST, {}),
            ("GET", "/", "nobody.hr.example.test", {}),
            ("GET", "/api/relay-502", ACME_HOST, {}),
        ],
    )

    assert [r.status_code for r in responses] == [200, 200, 404, 502]
    for response in responses:
        assert response.headers["strict-transport-security"] == HSTS
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["referrer-policy"] == "same-origin"


def test_security_headers_on_router_405_413_503_and_500(
    world: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="gateway")
    # 405 from the router (TRACE is not in the route's methods), 413 from the body cap.
    trace = send(world.app(), "TRACE", "/api/x")
    too_big = send(world.app(max_body=10), "POST", "/api/x", content=b"x" * 50)
    # 503: the only build is too old for the tenant.
    (world.builds / "b1" / "build.json").write_text(
        '{"hash": "b1", "minApiVersion": 9, "built_at": "2026-01-01T00:00:00+00:00"}', encoding="utf-8"
    )
    update_pending = send(world.app(), "GET", "/employees/12/")

    async def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("boom at /srv/secret/path?token=HIDDEN")

    monkeypatch.setattr("gateway.app.forward", boom)
    unhandled = send(world.app(), "GET", "/api/x")

    assert [trace.status_code, too_big.status_code, update_pending.status_code, unhandled.status_code] == [
        405,
        413,
        503,
        500,
    ]
    for response in (trace, too_big, update_pending, unhandled):
        assert response.headers.get_list("strict-transport-security") == [HSTS]
        assert response.headers.get_list("x-content-type-options") == ["nosniff"]
        assert response.headers.get_list("referrer-policy") == ["same-origin"]
    assert unhandled.headers["content-security-policy"] == "default-src 'none'"
    assert unhandled.content == b"Internal Server Error"
    assert "boom" not in caplog.text
    assert "HIDDEN" not in caplog.text
    assert "secret" not in caplog.text


def test_relay_duplicate_security_headers_leave_one_each(world: World) -> None:
    response = send(world.app(), "GET", "/api/sec-dup")

    assert response.status_code == 200
    assert response.headers.get_list("x-content-type-options") == ["nosniff"]
    assert response.headers.get_list("strict-transport-security") == [HSTS]
    assert response.headers.get_list("referrer-policy") == ["same-origin"]


def test_csp_cache_follows_replaced_index(world: World) -> None:
    index = world.builds / "b1" / "index.html"
    index.write_text("<script>aaaa()</script>", encoding="utf-8")
    app = world.app()
    first = send(app, "GET", "/")
    assert _sri("aaaa()") in first.headers["content-security-policy"]

    # Same size, same mtime, new inode (a new file renamed over the old one).
    before = index.stat()
    replacement = world.builds / "b1" / "index.new"
    replacement.write_text("<script>bbbb()</script>", encoding="utf-8")
    os.replace(replacement, index)
    os.utime(index, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert index.stat().st_size == before.st_size
    assert index.stat().st_mtime_ns == before.st_mtime_ns

    second = send(app, "GET", "/")

    assert _sri("bbbb()") in second.headers["content-security-policy"]
    assert _sri("aaaa()") not in second.headers["content-security-policy"]


def test_csp_only_on_spa_not_api(world: World) -> None:
    responses = send_many(
        world.app(),
        [
            ("GET", "/", ACME_HOST, {}),
            ("GET", "/api/x", ACME_HOST, {}),
            ("GET", "/", "nobody.hr.example.test", {}),
            ("GET", "/api/relay-502", ACME_HOST, {}),
        ],
    )
    spa, api, not_found, offline = responses

    assert "content-security-policy" in spa.headers
    assert "default-src 'self'" in spa.headers["content-security-policy"]
    assert "content-security-policy" not in api.headers
    assert not_found.headers["content-security-policy"] == PAGE_CSP
    assert offline.headers["content-security-policy"] == PAGE_CSP


def test_served_index_csp_matches_build_index(world: World) -> None:
    index = "<!doctype html><script>boot()</script><title>x</title>"
    (world.builds / "b1" / "index.html").write_text(index, encoding="utf-8")

    response = send(world.app(), "GET", "/employees/12/")

    assert response.status_code == 200
    assert _sri("boot()") in response.headers["content-security-policy"]


def test_relay_cannot_override_security_headers(world: World) -> None:
    response = send(world.app(), "GET", "/api/sec")

    assert response.status_code == 200
    assert response.headers.get_list("x-content-type-options") == ["nosniff"]
    assert response.headers.get_list("strict-transport-security") == [HSTS]
    assert response.headers.get_list("referrer-policy") == ["same-origin"]


def test_tenant_sees_visitor_address_as_only_xff(world: World) -> None:
    response = send(
        world.app(),
        "GET",
        "/api/whoami",
        headers={
            "X-Forwarded-For": "6.6.6.6",
            "Forwarded": "for=6.6.6.6",
            "X-Real-IP": "6.6.6.6",
            "X-Forwarded-Host": "evil.example.test",
        },
    )

    assert response.status_code == 200
    recorded = world.relay.requests[-1]
    xff = [value for name, value in recorded["headers"] if name == "x-forwarded-for"]
    # The ASGI test transport's peer is 127.0.0.1 (httpx2 default).
    assert xff == ["127.0.0.1"]
    assert all("6.6.6.6" not in value for _, value in recorded["headers"])
