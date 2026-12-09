"""The ASGI dispatcher: /api/mcp goes to the MCP app when enabled, everything else to Django."""

import asyncio
import importlib
import itertools
import json
from collections.abc import Iterator
from typing import Any

import pytest
from accounts.models import User
from hr_mcp import app as hr_app
from hr_mcp.tests.helpers import HEADERS, INIT_PARAMS, FakeHost, commit_for_other_threads
from hr_mcp.tokens import issue_token
from starlette.testclient import TestClient
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from config.mcp_mount import MCP_PUBLIC_PATH, build_application

PASSWORD = "x-long-pass-123"  # noqa: S105
HOST = "localhost:8000"
MAX_BODY = 1_048_576
_ids = itertools.count(1)


async def _send_json(send: Send, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        }
    )
    await send({"type": "http.response.body", "body": body})


class RecordingDjango:
    """Stands in for Django's ASGI app: records the paths it is called with and answers 404 JSON."""

    def __init__(self) -> None:
        self.paths: list[str] = []

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            raise AssertionError("the dispatcher must answer lifespan itself")
        self.paths.append(scope["path"])
        await _send_json(send, 404, {"error": "django"})


class RecordingMcp:
    """Stands in for the MCP app: records the scopes and bodies it gets, and answers 200."""

    def __init__(self) -> None:
        self.scopes: list[Scope] = []
        self.bodies: list[bytes] = []

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        self.scopes.append(scope)
        body = b""
        more = True
        while more:
            message = await receive()
            body += message.get("body", b"")
            more = message.get("more_body", False)
        self.bodies.append(body)
        await _send_json(send, 200, {"ok": True})


def _post(
    client: TestClient,
    path: str,
    token: str | None = None,
    *,
    host: str = HOST,
    method: str = "tools/list",
    params: dict[str, Any] | None = None,
) -> Any:
    headers = dict(HEADERS, Host=host)
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    body = {"jsonrpc": "2.0", "id": next(_ids), "method": method, "params": params or {}}
    return client.post(path, json=body, headers=headers)


def _drive(
    app: ASGIApp,
    headers: list[tuple[bytes, bytes]],
    messages: list[Message],
    *,
    method: str = "POST",
    path: str = MCP_PUBLIC_PATH,
) -> tuple[list[Message], int]:
    """Call the ASGI app directly with scripted request messages; returns (sent messages, receive call count).

    After the scripted messages, receive returns http.disconnect. The run is capped at 5 s, so a hang fails the test.
    """
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": headers,
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 50000),
    }
    queue = list(messages)
    sent: list[Message] = []
    receive_calls = 0

    async def receive() -> Message:
        nonlocal receive_calls
        receive_calls += 1
        if queue:
            return queue.pop(0)
        return {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        sent.append(message)

    asyncio.run(asyncio.wait_for(app(scope, receive, send), timeout=5))
    return sent, receive_calls


BEARER = (b"authorization", b"Bearer mhc_token")


@pytest.fixture
def user() -> User:
    return User.objects.create_user("mcp_mount_user", password=PASSWORD)


@pytest.fixture
def fake_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hr_app, "HrHost", FakeHost)


def test_disabled_sends_api_mcp_to_django() -> None:
    django = RecordingDjango()
    app = build_application(django, None)
    with TestClient(app) as client:
        response = _post(client, MCP_PUBLIC_PATH, "mhc_anything")

    assert response.status_code == 404
    assert django.paths == [MCP_PUBLIC_PATH]


def test_lifespan_works_when_disabled() -> None:
    django = RecordingDjango()
    app = build_application(django, None)
    with TestClient(app):
        pass

    assert django.paths == []


@pytest.mark.django_db(transaction=True)
def test_enabled_tools_list_with_valid_token(user: User, fake_host: None) -> None:
    _row, raw = issue_token(user, "Test client")
    commit_for_other_threads()
    django = RecordingDjango()
    app = build_application(django, hr_app.make_app)
    with TestClient(app) as client:
        _post(client, MCP_PUBLIC_PATH, raw, method="initialize", params=INIT_PARAMS)
        response = _post(client, MCP_PUBLIC_PATH, raw)

    assert response.status_code == 200
    names = [tool["name"] for tool in response.json()["result"]["tools"]]
    assert "describe_data" in names
    assert "run_query" in names
    assert django.paths == []


@pytest.mark.django_db(transaction=True)
def test_bad_or_missing_token_is_401(user: User, fake_host: None) -> None:
    issue_token(user, "Test client")
    app = build_application(RecordingDjango(), hr_app.make_app)
    with TestClient(app) as client:
        bad = _post(client, MCP_PUBLIC_PATH, "mhc_not-a-real-token")
        missing = _post(client, MCP_PUBLIC_PATH, None)

    assert bad.status_code == 401
    assert missing.status_code == 401
    assert "result" not in bad.text


@pytest.mark.django_db(transaction=True)
def test_session_cookie_only_is_401(user: User, fake_host: None) -> None:
    issue_token(user, "Test client")
    app = build_application(RecordingDjango(), hr_app.make_app)
    with TestClient(app) as client:
        client.cookies.set("sessionid", "not-a-real-session")
        response = _post(client, MCP_PUBLIC_PATH, None)

    assert response.status_code == 401
    assert "result" not in response.text


@pytest.mark.parametrize("path", ["/api/mcpx", "/api/mcp/extra", "/api/v1/meta", "/mcp"])
def test_other_paths_go_to_django(path: str) -> None:
    django = RecordingDjango()
    mcp = RecordingMcp()
    app = build_application(django, lambda: mcp)
    with TestClient(app) as client:
        client.get(path, headers={"Host": HOST})

    assert django.paths == [path]
    assert mcp.scopes == []


def test_trailing_slash_is_accepted() -> None:
    django = RecordingDjango()
    mcp = RecordingMcp()
    app = build_application(django, lambda: mcp)
    with TestClient(app) as client:
        response = _post(client, MCP_PUBLIC_PATH + "/", "mhc_token")

    assert response.status_code == 200
    assert django.paths == []
    assert mcp.scopes[0]["path"] == "/mcp"
    assert mcp.scopes[0]["raw_path"] == b"/mcp"


@pytest.mark.django_db(transaction=True)
def test_host_not_allowed_is_421(user: User, fake_host: None) -> None:
    _row, raw = issue_token(user, "Test client")
    app = build_application(RecordingDjango(), hr_app.make_app)
    with TestClient(app) as client:
        response = _post(client, MCP_PUBLIC_PATH, raw, host="evil.example")

    assert response.status_code == 421
    assert "result" not in response.text


def test_body_above_limit_is_413() -> None:
    mcp = RecordingMcp()
    app = build_application(RecordingDjango(), lambda: mcp)
    with TestClient(app) as client:
        response = client.post(
            MCP_PUBLIC_PATH,
            content=b"x" * (MAX_BODY + 1),
            headers={"Host": HOST, "Authorization": "Bearer mhc_token", "Content-Type": "application/json"},
        )

    assert response.status_code == 413
    assert response.json() == {"error": "request too large"}
    assert mcp.scopes == []


def test_chunked_body_above_limit_is_413() -> None:
    mcp = RecordingMcp()
    app = build_application(RecordingDjango(), lambda: mcp)
    chunks = [b"x" * 600_000, b"x" * 600_000]  # no Content-Length: the limit is counted as the body arrives
    with TestClient(app) as client:
        response = client.post(
            MCP_PUBLIC_PATH,
            content=iter(chunks),
            headers={"Host": HOST, "Authorization": "Bearer mhc_token", "Content-Type": "application/json"},
        )

    assert response.status_code == 413
    assert mcp.scopes == []


def test_body_exactly_at_limit_is_passed_on() -> None:
    mcp = RecordingMcp()
    app = build_application(RecordingDjango(), lambda: mcp)
    with TestClient(app) as client:
        response = client.post(
            MCP_PUBLIC_PATH,
            content=b"x" * MAX_BODY,
            headers={"Host": HOST, "Authorization": "Bearer mhc_token", "Content-Type": "application/json"},
        )

    assert response.status_code == 200
    assert len(mcp.bodies) == 1
    assert len(mcp.bodies[0]) == MAX_BODY


def test_asgi_module_uses_dispatcher(settings: Any) -> None:
    settings.MCP_ENABLED = False
    module = importlib.import_module("config.asgi")
    module = importlib.reload(module)

    assert callable(module.application)


@pytest.fixture
def enabled_asgi(settings: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[ASGIApp]:
    """config.asgi reloaded with MCP_ENABLED on and the fake HR host; restored to the original setting afterwards."""
    original = settings.MCP_ENABLED
    monkeypatch.setattr(hr_app, "HrHost", FakeHost)
    settings.MCP_ENABLED = True
    try:
        yield importlib.reload(importlib.import_module("config.asgi")).application
    finally:
        settings.MCP_ENABLED = original
        importlib.reload(importlib.import_module("config.asgi"))


def test_enabled_asgi_module_refuses_no_token_and_leaves_other_paths_to_django(enabled_asgi: ASGIApp) -> None:
    with TestClient(enabled_asgi) as client:
        no_token = _post(client, MCP_PUBLIC_PATH, None)
        other = client.get("/api/mcpx")

    assert no_token.status_code == 401
    assert no_token.json() == {"error": "unauthorized"}
    assert other.status_code == 404
    assert "unauthorized" not in other.text  # Django's own 404 page, not the dispatcher's 401


@pytest.mark.django_db(transaction=True)
def test_enabled_asgi_module_lists_tools_with_valid_token(enabled_asgi: ASGIApp, user: User) -> None:
    _row, raw = issue_token(user, "Test client")
    commit_for_other_threads()
    with TestClient(enabled_asgi) as client:
        _post(client, MCP_PUBLIC_PATH, raw, method="initialize", params=INIT_PARAMS)
        response = _post(client, MCP_PUBLIC_PATH, raw)

    assert response.status_code == 200
    names = [tool["name"] for tool in response.json()["result"]["tools"]]
    assert "run_query" in names


@pytest.mark.parametrize(
    "extra_headers",
    [
        [],
        [(b"authorization", b"Basic abc123")],
        [(b"authorization", b"Bearer    ")],
        [(b"content-length", b"2000000")],  # oversized, but unauthenticated: 401 wins, the body is never read
    ],
)
def test_unauthenticated_request_is_401_before_any_body_is_read(extra_headers: list[tuple[bytes, bytes]]) -> None:
    mcp = RecordingMcp()
    app = build_application(RecordingDjango(), lambda: mcp)
    sent, receive_calls = _drive(app, extra_headers, [{"type": "http.request", "body": b"x", "more_body": True}])

    assert sent[0]["status"] == 401
    assert dict(sent[0]["headers"])[b"www-authenticate"] == b"Bearer"
    assert json.loads(sent[1]["body"]) == {"error": "unauthorized"}
    assert receive_calls == 0
    assert mcp.scopes == []


@pytest.mark.parametrize("length", [b"-5", b"abc", b"1.5", b""])
def test_invalid_content_length_is_400_and_not_passed_on(length: bytes) -> None:
    mcp = RecordingMcp()
    app = build_application(RecordingDjango(), lambda: mcp)
    sent, receive_calls = _drive(app, [BEARER, (b"content-length", length)], [])

    assert sent[0]["status"] == 400
    assert json.loads(sent[1]["body"]) == {"error": "bad content-length"}
    assert receive_calls == 0
    assert mcp.scopes == []


def test_multi_chunk_body_arrives_in_order_and_is_replayed_intact() -> None:
    mcp = RecordingMcp()
    app = build_application(RecordingDjango(), lambda: mcp)
    chunks = [b"first-", b"second-", b"third"]
    with TestClient(app) as client:
        response = client.post(
            MCP_PUBLIC_PATH,
            content=iter(chunks),
            headers={"Host": HOST, "Authorization": "Bearer mhc_token", "Content-Type": "application/json"},
        )

    assert response.status_code == 200
    assert mcp.bodies == [b"".join(chunks)]


def test_client_disconnect_mid_body_returns_without_calling_mcp() -> None:
    mcp = RecordingMcp()
    app = build_application(RecordingDjango(), lambda: mcp)
    messages: list[Message] = [{"type": "http.request", "body": b"partial", "more_body": True}]
    sent, _receive_calls = _drive(app, [BEARER], messages)  # then receive() reports http.disconnect

    assert sent == []
    assert mcp.scopes == []


@pytest.mark.parametrize("method", ["HEAD", "OPTIONS"])
def test_head_and_options_on_api_mcp_reach_the_mcp_app_like_other_methods(method: str) -> None:
    mcp = RecordingMcp()
    app = build_application(RecordingDjango(), lambda: mcp)
    with TestClient(app) as client:
        response = client.request(method, MCP_PUBLIC_PATH, headers={"Host": HOST, "Authorization": "Bearer mhc_token"})

    assert response.status_code == 200
    assert [scope["method"] for scope in mcp.scopes] == [method]


@pytest.mark.parametrize("path", [MCP_PUBLIC_PATH, MCP_PUBLIC_PATH + "/"])
@pytest.mark.parametrize("method", ["GET", "DELETE"])
def test_get_and_delete_with_bearer_are_405_and_never_reach_the_mcp_app(method: str, path: str) -> None:
    mcp = RecordingMcp()
    app = build_application(RecordingDjango(), lambda: mcp)
    sent, _receive_calls = _drive(app, [BEARER], [], method=method, path=path)

    assert sent[0]["status"] == 405
    assert dict(sent[0]["headers"])[b"allow"] == b"POST"
    assert json.loads(sent[1]["body"]) == {"error": "method not allowed"}
    assert mcp.scopes == []


@pytest.mark.parametrize("method", ["GET", "DELETE"])
def test_get_and_delete_without_bearer_are_401_not_405(method: str) -> None:
    mcp = RecordingMcp()
    app = build_application(RecordingDjango(), lambda: mcp)
    sent, _receive_calls = _drive(app, [], [], method=method)

    assert sent[0]["status"] == 401
    assert json.loads(sent[1]["body"]) == {"error": "unauthorized"}
    assert mcp.scopes == []


def test_post_with_bearer_still_reaches_the_mcp_app() -> None:
    mcp = RecordingMcp()
    app = build_application(RecordingDjango(), lambda: mcp)
    sent, _receive_calls = _drive(app, [BEARER], [{"type": "http.request", "body": b"{}", "more_body": False}])

    assert sent[0]["status"] == 200
    assert [scope["method"] for scope in mcp.scopes] == ["POST"]
