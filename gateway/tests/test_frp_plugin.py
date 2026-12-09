"""Tests for the frps registry plugin handler (gateway/frp_plugin.py).

frps calls the handler for Login, NewProxy and Ping. Each call must be answered with HTTP 200 and
{"reject": false, "unchange": true} or {"reject": true, "reject_reason": "<fixed text>"}.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import pytest

from gateway.__main__ import plugin_run_kwargs
from gateway.frp_plugin import MAX_BODY_BYTES, REASON_MALFORMED, REASON_REFUSED, create_plugin_app
from gateway.registry import Registry
from gateway.tests.conftest import send

PATH = "/frp-handler"
TOKEN_MARK = "TOKEN-MARK-QWERTY-99"  # noqa: S105 - a fake token, only checked for absence in replies and logs
ALLOWED_REASONS = {REASON_REFUSED, REASON_MALFORMED}


@pytest.fixture
def registry(tmp_path: Path) -> Registry:
    return Registry(str(tmp_path / "registry.sqlite3"))


@pytest.fixture
def acme(registry: Registry) -> str:
    """Add an active tenant 'acme' and return its plain token."""
    return registry.add("acme", "Acme", "ops")


@pytest.fixture
def beta(registry: Registry) -> str:
    """Add an active tenant 'beta' and return its plain token."""
    return registry.add("beta", "Beta", "ops")


def _post(app: Any, op: str, payload: dict[str, Any] | None = None, raw: bytes | None = None) -> Any:
    url = f"{PATH}?version=0.0.1&op={op}"
    if raw is not None:
        return send(app, "POST", url, host="127.0.0.1", content=raw, headers={"content-type": "application/json"})
    return send(app, "POST", url, host="127.0.0.1", json=payload)


def _login_frame(slug: str, token: str, run_id: str = "run-1") -> dict[str, Any]:
    content = {
        "version": "0.72.0",
        "hostname": "tenant-pc",
        "os": "windows",
        "arch": "amd64",
        "user": slug,
        "privilege_key": "signature",
        "timestamp": 1,
        "run_id": run_id,
        "metas": {"token": token},
        "pool_count": 0,
    }
    return {"version": "0.0.1", "op": "Login", "content": content}


def _newproxy_frame(slug: str, token: str, **overrides: Any) -> dict[str, Any]:
    """The NewProxy shape real frps v0.72.0 sends, for tenant ``slug``."""
    content: dict[str, Any] = {
        "user": {"user": slug, "metas": {"token": token}, "run_id": "run-1"},
        "proxy_name": f"{slug}.{slug}",
        "proxy_type": "http",
        "subdomain": slug,
    }
    content.update(overrides)
    return {"version": "0.0.1", "op": "NewProxy", "content": content}


def _ping_frame(slug: str, token: str | None, run_id: str = "run-1") -> dict[str, Any]:
    user: dict[str, Any] = {"user": slug, "run_id": run_id}
    if token is not None:
        user["metas"] = {"token": token}
    content = {"user": user, "timestamp": 1, "privilege_key": "signature"}
    return {"version": "0.0.1", "op": "Ping", "content": content}


def _decision(resp: Any) -> dict[str, Any]:
    assert resp.status_code == 200
    return resp.json()


def _assert_accepted(resp: Any) -> None:
    assert _decision(resp) == {"reject": False, "unchange": True}


def _assert_rejected(resp: Any) -> str:
    body = _decision(resp)
    assert body.get("reject") is True
    reason = body["reject_reason"]
    assert reason in ALLOWED_REASONS
    return reason


def _asgi_post(app: Any, query: str, chunks: list[bytes], headers: list[tuple[bytes, bytes]]) -> dict[str, Any]:
    """Call the ASGI app directly with exact headers and body chunks. Returns the decoded JSON reply.

    Used where the test client cannot send the case: a lying Content-Length, or a chunked body with no length.
    """
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": PATH,
        "raw_path": PATH.encode("ascii"),
        "root_path": "",
        "query_string": query.encode("ascii"),
        "headers": [(b"host", b"127.0.0.1"), *headers],
        "server": ("127.0.0.1", 8091),
        "client": ("127.0.0.1", 50000),
    }
    pending = list(chunks)

    async def receive() -> dict[str, Any]:
        if not pending:
            return {"type": "http.request", "body": b"", "more_body": False}
        chunk = pending.pop(0)
        return {"type": "http.request", "body": chunk, "more_body": bool(pending)}

    sent: list[dict[str, Any]] = []

    async def send_message(message: dict[str, Any]) -> None:
        sent.append(message)

    asyncio.run(app(scope, receive, send_message))
    start = next(m for m in sent if m["type"] == "http.response.start")
    assert start["status"] == 200
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return json.loads(body)


# Login


def test_login_accepts_active_tenant(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    _assert_accepted(_post(app, "Login", _login_frame("acme", acme)))


def test_login_rejects_wrong_token(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "Login", _login_frame("acme", "not-the-token")))


def test_login_rejects_disabled(registry: Registry, acme: str) -> None:
    registry.set_status("acme", "disabled")
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "Login", _login_frame("acme", acme)))


def test_login_rejects_unknown_slug(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "Login", _login_frame("nobody", acme)))


def test_other_tenants_token_rejected_under_slug_login(registry: Registry, acme: str, beta: str) -> None:
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "Login", _login_frame("acme", beta)))


def test_other_tenants_token_rejected_under_slug_newproxy(registry: Registry, acme: str, beta: str) -> None:
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "NewProxy", _newproxy_frame("acme", beta)))


def test_other_tenants_token_rejected_under_slug_ping(registry: Registry, acme: str, beta: str) -> None:
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "Ping", _ping_frame("acme", beta)))


# NewProxy


def test_newproxy_accepts_real_shape(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    _assert_accepted(_post(app, "NewProxy", _newproxy_frame("acme", acme)))


def test_newproxy_accepts_empty_custom_domains_and_locations(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    frame = _newproxy_frame("acme", acme, custom_domains=[], locations=[])
    _assert_accepted(_post(app, "NewProxy", frame))


def test_newproxy_requires_subdomain_equal_user(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "NewProxy", _newproxy_frame("acme", acme, subdomain="other")))
    _assert_rejected(_post(app, "NewProxy", _newproxy_frame("acme", "wrong-token")))


def test_newproxy_requires_proxy_name_slug_dot_slug(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "NewProxy", _newproxy_frame("acme", acme, proxy_name="acme")))
    _assert_rejected(_post(app, "NewProxy", _newproxy_frame("acme", acme, proxy_name="other.other")))


def test_newproxy_requires_proxy_type_http(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "NewProxy", _newproxy_frame("acme", acme, proxy_type="tcp")))


def test_newproxy_rejects_custom_domains(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "NewProxy", _newproxy_frame("acme", acme, custom_domains=["evil.example"])))


def test_newproxy_rejects_locations(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "NewProxy", _newproxy_frame("acme", acme, locations=["/admin"])))


# Ping


def test_ping_accepts_active(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    _assert_accepted(_post(app, "Ping", _ping_frame("acme", acme)))


def test_ping_rejects_after_disable(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    _assert_accepted(_post(app, "Ping", _ping_frame("acme", acme)))
    registry.set_status("acme", "disabled")
    _assert_rejected(_post(app, "Ping", _ping_frame("acme", acme)))


def test_ping_without_metas_rejected(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "Ping", _ping_frame("acme", None)))


def test_ping_with_other_tenants_token_rejected(registry: Registry, acme: str, beta: str) -> None:
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "Ping", _ping_frame("acme", beta)))


# Malformed and unknown requests


def test_unknown_op_rejected(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    frame = _login_frame("acme", acme)
    resp = send(app, "POST", f"{PATH}?version=0.0.1&op=Logout", host="127.0.0.1", json=frame)
    _assert_rejected(resp)


def test_missing_query_op_rejected(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    resp = send(app, "POST", f"{PATH}?version=0.0.1", host="127.0.0.1", json=_login_frame("acme", acme))
    _assert_rejected(resp)


def test_body_without_op_rejected(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    frame = _login_frame("acme", acme)
    del frame["op"]
    _assert_rejected(_post(app, "Login", frame))


def test_body_op_disagreeing_with_query_rejected(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    # The query says Login, the body says Ping. Both would verify, so only the op check can refuse this.
    frame = _ping_frame("acme", acme)
    _assert_rejected(_post(app, "Login", frame))


def test_malformed_body_rejected(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    _assert_rejected(_post(app, "Login", raw=b"{not json"))
    _assert_rejected(_post(app, "Login", raw=b"[1, 2, 3]"))
    _assert_rejected(_post(app, "Login", {"version": "0.0.1", "op": "Login", "content": "text"}))
    # A Login without the token field is refused, not a crash.
    frame = _login_frame("acme", acme)
    del frame["content"]["metas"]
    _assert_rejected(_post(app, "Login", frame))


def test_oversize_declared_body_rejected(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    padding = "x" * (MAX_BODY_BYTES + 1)
    raw = ('{"version":"0.0.1","op":"Login","content":{"pad":"' + padding + '"}}').encode("ascii")
    assert len(raw) > MAX_BODY_BYTES
    assert _assert_rejected(_post(app, "Login", raw=raw)) == REASON_MALFORMED


def test_chunked_body_over_limit_rejected_before_parsing(registry: Registry, acme: str) -> None:
    """No Content-Length, streamed in pieces: the limit is enforced while streaming."""
    app = create_plugin_app(registry)
    valid = json.dumps(_login_frame("acme", acme)).encode("ascii")
    padding = b" " * (MAX_BODY_BYTES + 1)
    body = valid + padding
    pieces = [body[i : i + 4096] for i in range(0, len(body), 4096)]
    reply = _asgi_post(app, "op=Login", pieces, [(b"content-type", b"application/json")])
    assert reply == {"reject": True, "reject_reason": REASON_MALFORMED}


def test_lying_content_length_body_over_limit_rejected(registry: Registry, acme: str) -> None:
    """Content-Length says 10 bytes, but the body streams more than the limit: refused on the streamed count."""
    app = create_plugin_app(registry)
    valid = json.dumps(_login_frame("acme", acme)).encode("ascii")
    body = valid + b" " * (MAX_BODY_BYTES + 1)
    reply = _asgi_post(app, "op=Login", [body], [(b"content-length", b"10")])
    assert reply == {"reject": True, "reject_reason": REASON_MALFORMED}


def test_reason_never_contains_token(registry: Registry, acme: str) -> None:
    app = create_plugin_app(registry)
    replies = [
        _post(app, "Login", _login_frame("acme", TOKEN_MARK)),
        _post(app, "NewProxy", _newproxy_frame("acme", TOKEN_MARK)),
        _post(app, "Ping", _ping_frame("ghost", TOKEN_MARK)),
        _post(app, "Logout", _login_frame("acme", TOKEN_MARK)),
        _post(app, "Login", raw=("{" + TOKEN_MARK).encode("ascii")),
    ]
    for resp in replies:
        assert TOKEN_MARK not in resp.text
        _assert_rejected(resp)


def test_decisions_are_logged_without_token(registry: Registry, acme: str, caplog: pytest.LogCaptureFixture) -> None:
    app = create_plugin_app(registry)
    caplog.set_level(logging.INFO)
    _post(app, "Login", _login_frame("acme", TOKEN_MARK))
    _post(app, "Login", _login_frame("acme", acme))
    text = "\n".join(record.getMessage() for record in caplog.records)
    assert TOKEN_MARK not in text
    assert acme not in text
    assert "Login" in text


def test_handler_error_becomes_reject(registry: Registry, acme: str, monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_plugin_app(registry)

    def boom(slug: str) -> None:
        raise RuntimeError("database is on fire")

    monkeypatch.setattr(registry, "get", boom)
    resp = _post(app, "Login", _login_frame("acme", acme))
    _assert_rejected(resp)
    assert "database is on fire" not in resp.text


# Entry point


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "example.com", "::ffff:127.0.0.1"])  # noqa: S104
def test_non_loopback_bind_refused(host: str) -> None:
    with pytest.raises(SystemExit):
        plugin_run_kwargs({"GATEWAY_PLUGIN_HOST": host})


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "::1", "localhost"])
def test_loopback_bind_accepted(host: str) -> None:
    kwargs = plugin_run_kwargs({"GATEWAY_PLUGIN_HOST": host})
    assert kwargs["host"] == host


def test_plugin_defaults_to_loopback_8091() -> None:
    kwargs = plugin_run_kwargs({})
    assert kwargs["host"] == "127.0.0.1"
    assert kwargs["port"] == 8091
    assert kwargs["access_log"] is False
