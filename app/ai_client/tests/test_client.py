"""Tests for the shared AI proxy client. No database and no network: the post seam is faked, and the default path runs
through a real urllib opener whose HTTPS handler is a fake."""

from __future__ import annotations

import email.message
import io
import json
import urllib.error
import urllib.request
import urllib.response
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from ai_client import client as client_module
from ai_client.client import LimitReached, ProxyClient, ProxyError, ProxyReply, ProxyUnavailable

URL = "https://ai.example.test"
KEY = "tk_test_SECRET_KEY_0123456789"
RESET = "2026-12-04T00:00:00+08:00"
SUCCESS = {"json": {"a": 1}, "model": "m", "usage": {"in": 3, "out": 4}}
LIMIT_BODY = {
    "code": "limit_reached",
    "message": "the usage limit is reached",
    "scope": "tenant",
    "measure": "tokens_total",
    "window": "day",
    "reset_at": RESET,
}


def _reply(status: int, payload: Any) -> tuple[int, bytes]:
    return status, json.dumps(payload, ensure_ascii=False).encode("utf-8")


class FakePost:
    """A stand-in for the post seam: returns the canned answer or raises the canned error, and records each call."""

    def __init__(self, answer: tuple[int, bytes] | None = None, error: BaseException | None = None) -> None:
        self.answer = answer
        self.error = error
        self.calls: list[tuple[str, bytes, dict[str, str], int]] = []

    def __call__(self, url: str, body: bytes, headers: dict[str, str], timeout: int) -> tuple[int, bytes]:
        self.calls.append((url, body, headers, timeout))
        if self.error is not None:
            raise self.error
        assert self.answer is not None
        return self.answer


class FakeHTTPS(urllib.request.HTTPSHandler):
    """Replaces the real HTTPS handler inside urllib's opener: answers without a network and records every request
    as urllib prepared it (after Content-length and Host were added, before the answer is read)."""

    def __init__(self, status: int = 200, body: bytes = b"", location: str = "", error: BaseException | None = None):
        super().__init__()
        self.status = status
        self.body = body
        self.location = location
        self.error = error
        self.requests: list[urllib.request.Request] = []

    def https_open(self, req: urllib.request.Request) -> Any:
        self.requests.append(req)
        if self.error is not None:
            raise self.error
        headers = email.message.Message()
        if self.location:
            headers["Location"] = self.location
        response: Any = urllib.response.addinfourl(io.BytesIO(self.body), headers, req.full_url, self.status)
        response.msg = "OK" if self.status == 200 else "status"  # a real HTTPResponse has .msg; urllib reads it
        return response


def _route_https(monkeypatch: pytest.MonkeyPatch, fake: FakeHTTPS) -> None:
    """Makes the client's opener use the fake HTTPS handler; the client's own handlers are kept."""
    real_build_opener = urllib.request.build_opener

    def build_with_fake(*handlers: Any) -> urllib.request.OpenerDirector:
        return real_build_opener(*handlers, fake)

    monkeypatch.setattr(urllib.request, "build_opener", build_with_fake)


def _client(post: FakePost) -> ProxyClient:
    return ProxyClient(URL, KEY, 30, post=post)


def _complete(post: FakePost, **kwargs: Any) -> ProxyReply:
    return _client(post).complete("alias-a", "sys", "usr", **kwargs)


def _header(req: urllib.request.Request, name: str) -> str | None:
    for table in (req.headers, req.unredirected_hdrs):
        for key, value in table.items():
            if key.lower() == name.lower():
                return value
    return None


def test_complete_success() -> None:
    post = FakePost(answer=_reply(200, SUCCESS))
    reply = _complete(post)
    assert reply == ProxyReply(data={"a": 1}, model="m", tokens_in=3, tokens_out=4)


def test_request_has_bearer_and_product() -> None:
    post = FakePost(answer=_reply(200, SUCCESS))
    _client(post).complete("alias-a", "sys", "usr", product="autoservice")
    url, body, headers, timeout = post.calls[0]
    assert url == f"{URL}/v1/complete"
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert headers["Content-Type"] == "application/json"
    assert headers["User-Agent"] == "MACSHumanCapital-ai-client/1"
    assert timeout == 30
    assert json.loads(body) == {
        "alias": "alias-a",
        "product": "autoservice",
        "system": "sys",
        "user": "usr",
        "schema": None,
        "max_tokens": 2000,
    }


def test_schema_is_passed_through_in_the_body() -> None:
    schema = {"type": "object", "properties": {"n": {"type": "integer"}}}
    post = FakePost(answer=_reply(200, SUCCESS))
    _complete(post, schema=schema)
    assert json.loads(post.calls[0][1])["schema"] == schema


def test_product_defaults_to_hr() -> None:
    post = FakePost(answer=_reply(200, SUCCESS))
    _complete(post)
    assert json.loads(post.calls[0][1])["product"] == "hr"


def test_url_trailing_slash_is_not_doubled() -> None:
    post = FakePost(answer=_reply(200, SUCCESS))
    ProxyClient(URL + "/", KEY, 30, post=post).complete("a", "s", "u")
    assert post.calls[0][0] == f"{URL}/v1/complete"


def test_body_is_utf8_without_escapes() -> None:
    post = FakePost(answer=_reply(200, SUCCESS))
    _client(post).complete("a", "Монгол систем", "асуулт")
    body = post.calls[0][1]
    assert "Монгол систем".encode() in body
    assert "асуулт".encode() in body


def test_key_with_trailing_newline_is_stripped_and_works() -> None:
    post = FakePost(answer=_reply(200, SUCCESS))
    ProxyClient(URL, KEY + "\n", 30, post=post).complete("a", "s", "u")
    assert post.calls[0][2]["Authorization"] == f"Bearer {KEY}"


@pytest.mark.parametrize("bad_key", ["", "   ", KEY[:10] + "\n" + KEY[10:], KEY[:10] + "\r" + KEY[10:]])
def test_invalid_key_is_refused_at_construction(bad_key: str) -> None:
    with pytest.raises(ValueError) as info:
        ProxyClient(URL, bad_key, 30, post=FakePost(answer=_reply(200, SUCCESS)))
    assert str(info.value) == "the AI proxy key is not valid"
    assert KEY not in str(info.value)


def test_empty_url_is_refused_at_construction() -> None:
    with pytest.raises(ValueError) as info:
        ProxyClient("  /", KEY, 30, post=FakePost(answer=_reply(200, SUCCESS)))
    assert str(info.value) == "the AI proxy URL is not set"


def test_limit_reached_parsed() -> None:
    with pytest.raises(LimitReached) as info:
        _complete(FakePost(answer=_reply(429, LIMIT_BODY)))
    exc = info.value
    assert isinstance(exc, ProxyError)
    assert exc.code == "limit_reached"
    assert exc.status == 429
    assert exc.scope == "tenant"
    assert exc.measure == "tokens_total"
    assert exc.window == "day"
    assert exc.reset_at.tzinfo is not None
    assert exc.reset_at == datetime(2026, 12, 4, 0, 0, tzinfo=timezone(timedelta(hours=8)))


@pytest.mark.parametrize("reset_at", ["not a date", "2026-12-04T00:00:00"], ids=["unparseable", "naive"])
def test_limit_reached_with_bad_reset_is_bad_reply(reset_at: str) -> None:
    broken = {**LIMIT_BODY, "reset_at": reset_at}
    with pytest.raises(ProxyError) as info:
        _complete(FakePost(answer=_reply(429, broken)))
    assert not isinstance(info.value, LimitReached)
    assert info.value.code == "bad_reply"
    assert info.value.status == 429


def test_bad_key_is_proxy_error_code() -> None:
    body = {"code": "bad_key", "message": "the key is unknown, revoked or expired"}
    with pytest.raises(ProxyError) as info:
        _complete(FakePost(answer=_reply(401, body)))
    assert info.value.code == "bad_key"
    assert info.value.status == 401
    assert not isinstance(info.value, (LimitReached, ProxyUnavailable))


@pytest.mark.parametrize(
    "error",
    [urllib.error.URLError("connection refused"), ConnectionResetError("reset"), OSError("network down")],
    ids=["urlerror", "connection-reset", "oserror"],
)
def test_network_error_is_unavailable(error: BaseException) -> None:
    with pytest.raises(ProxyUnavailable) as info:
        _complete(FakePost(error=error))
    assert info.value.code == "unavailable"
    assert info.value.status == 0


def test_timeout_is_unavailable() -> None:
    error = TimeoutError("timed out")  # socket.timeout is the same class on Python 3.10+
    with pytest.raises(ProxyUnavailable) as info:
        _complete(FakePost(error=error))
    assert info.value.code == "unavailable"
    assert info.value.status == 0


def test_value_error_from_transport_is_unavailable_without_its_text() -> None:
    # http.client raises ValueError with the header value in its text when a header holds CR or LF.
    post = FakePost(error=ValueError(f"Invalid header value b'Bearer {KEY}'"))
    with pytest.raises(ProxyUnavailable) as info:
        _complete(post)
    assert info.value.code == "unavailable"
    assert KEY not in str(info.value)
    assert KEY not in repr(info.value)
    assert info.value.__context__ is None
    assert info.value.__cause__ is None


@pytest.mark.parametrize(
    ("status", "raw", "expected_status"),
    [
        (200, b"<html>not json</html>", 200),
        (500, b"<html>server error</html>", 500),
        (502, b"<html>bad gateway</html>", 502),
        (200, json.dumps({"model": "m", "usage": {"in": 1, "out": 1}}).encode(), 200),
        (200, json.dumps({"json": 1, "model": "m", "usage": {"in": "x", "out": 1}}).encode(), 200),
    ],
    ids=["html-200", "html-500", "html-502", "missing-json-field", "usage-not-int"],
)
def test_non_json_reply_is_proxy_error(status: int, raw: bytes, expected_status: int) -> None:
    with pytest.raises(ProxyError) as info:
        _complete(FakePost(answer=(status, raw)))
    assert info.value.code == "bad_reply"
    assert info.value.status == expected_status


def test_reply_data_is_proxy_json_untouched() -> None:
    payload = {"items": [{"name": "Бат", "n": 1.5, "ok": None}], "empty": []}
    post = FakePost(answer=_reply(200, {"json": payload, "model": "m", "usage": {"in": 0, "out": 0}}))
    assert _complete(post).data == payload


def test_null_json_reply_is_accepted() -> None:
    post = FakePost(answer=_reply(200, {"json": None, "model": "m", "usage": {"in": 1, "out": 0}}))
    reply = _complete(post)
    assert reply.data is None
    assert reply.tokens_in == 1


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        ((401, json.dumps({"code": "bad_key", "message": "unknown key"}).encode()), None),
        ((403, json.dumps({"code": "tenant_disabled", "message": "disabled"}).encode()), None),
        ((429, json.dumps(LIMIT_BODY).encode()), None),
        ((429, json.dumps({"code": "limit_reached", "message": "x"}).encode()), None),
        ((502, json.dumps({"code": "provider_failed", "message": "could not answer"}).encode()), None),
        ((400, json.dumps({"code": "bad_request", "message": f"echoes {KEY}"}).encode()), None),
        ((500, b"<html>server error</html>"), None),
        ((200, b"not json"), None),
        (None, ConnectionError("boom")),
        (None, TimeoutError("slow")),
        (None, ValueError(f"bad header {KEY}")),
    ],
    ids=[
        "bad-key",
        "tenant-disabled",
        "limit-reached",
        "limit-reached-no-fields",
        "provider-failed",
        "bad-request-echoes-key",
        "html-500",
        "bad-reply-200",
        "connection-error",
        "timeout",
        "value-error-with-key",
    ],
)
def test_key_never_in_message_or_cause(answer: tuple[int, bytes] | None, error: BaseException | None) -> None:
    post = FakePost(answer=answer, error=error)
    with pytest.raises(ProxyError) as info:
        _complete(post)
    exc = info.value
    assert KEY not in str(exc)
    assert KEY not in repr(exc)
    assert exc.__cause__ is None
    assert exc.__context__ is None


@pytest.mark.parametrize(
    ("answer", "error"),
    [((502, json.dumps({"code": "provider_failed", "message": "x"}).encode()), None), (None, TimeoutError("slow"))],
    ids=["provider-failed", "timeout"],
)
def test_never_retries(answer: tuple[int, bytes] | None, error: BaseException | None) -> None:
    post = FakePost(answer=answer, error=error)
    with pytest.raises(ProxyError):
        _complete(post)
    assert len(post.calls) == 1


def test_default_path_sends_content_length_and_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeHTTPS(200, b'{"json": 1, "model": "m", "usage": {"in": 1, "out": 2}}')
    _route_https(monkeypatch, fake)
    reply = ProxyClient(URL, KEY, 7).complete("a", "s", "Монгол")
    assert len(fake.requests) == 1
    req = fake.requests[0]
    assert req.get_method() == "POST"
    assert req.full_url == f"{URL}/v1/complete"
    assert isinstance(req.data, bytes)
    assert _header(req, "Content-Length") == str(len(req.data))
    assert _header(req, "Authorization") == f"Bearer {KEY}"
    assert _header(req, "User-Agent") == "MACSHumanCapital-ai-client/1"
    assert reply.data == 1


def test_default_path_returns_status_and_body_for_http_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    body = b'{"code":"bad_key","message":"x"}'
    _route_https(monkeypatch, FakeHTTPS(401, body))
    assert client_module._http_post(URL, b"{}", {}, 5) == (401, body)


def test_default_path_transport_error_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    _route_https(monkeypatch, FakeHTTPS(error=urllib.error.URLError("connection refused")))
    with pytest.raises(ProxyUnavailable) as info:
        ProxyClient(URL, KEY, 5).complete("a", "s", "u")
    assert KEY not in str(info.value)
    assert info.value.__cause__ is None
    assert info.value.__context__ is None


@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_redirect_is_not_followed(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    fake = FakeHTTPS(status, b"", location="https://elsewhere.example.test/steal")
    _route_https(monkeypatch, fake)
    with pytest.raises(ProxyError) as info:
        ProxyClient(URL, KEY, 5).complete("a", "s", "u")
    assert info.value.code == "bad_reply"
    assert info.value.status == status
    assert KEY not in str(info.value)
    assert len(fake.requests) == 1
    assert fake.requests[0].full_url == f"{URL}/v1/complete"


# ---- entitlements(): GET {url}/v1/me -------------------------------------------------------------------------------


class FakeGet:
    """A stand-in for the get seam: returns the canned answer or raises the canned error, and records each call."""

    def __init__(self, answer: tuple[int, bytes] | None = None, error: BaseException | None = None) -> None:
        self.answer = answer
        self.error = error
        self.calls: list[tuple[str, dict[str, str], int]] = []

    def __call__(self, url: str, headers: dict[str, str], timeout: int) -> tuple[int, bytes]:
        self.calls.append((url, headers, timeout))
        if self.error is not None:
            raise self.error
        assert self.answer is not None
        return self.answer


def _entitlements(get: FakeGet) -> bool:
    return ProxyClient(URL, KEY, 9, get=get).entitlements()


def test_entitlements_true_and_false() -> None:
    assert _entitlements(FakeGet(answer=_reply(200, {"mcp": True}))) is True
    assert _entitlements(FakeGet(answer=_reply(200, {"mcp": False}))) is False


def test_entitlements_is_one_get_to_v1_me_with_bearer_and_no_body() -> None:
    get = FakeGet(answer=_reply(200, {"mcp": True}))
    _entitlements(get)
    assert len(get.calls) == 1
    url, headers, timeout = get.calls[0]
    assert url == f"{URL}/v1/me"
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert headers["User-Agent"] == "MACSHumanCapital-ai-client/1"
    assert timeout == 9


def test_entitlements_url_trailing_slash_is_not_doubled() -> None:
    get = FakeGet(answer=_reply(200, {"mcp": True}))
    ProxyClient(URL + "/", KEY, 9, get=get).entitlements()
    assert get.calls[0][0] == f"{URL}/v1/me"


@pytest.mark.parametrize(
    ("status", "payload", "code"),
    [
        (401, {"code": "bad_key"}, "bad_key"),
        (403, {"code": "tenant_disabled"}, "tenant_disabled"),
        (500, {"code": "server_error", "message": "x"}, "server_error"),
        (500, "<html>oops</html>", "bad_reply"),
        (301, {"code": "moved"}, "moved"),
    ],
)
def test_entitlements_non_200_is_proxy_error_with_code(status: int, payload: Any, code: str) -> None:
    raw = payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()
    with pytest.raises(ProxyError) as info:
        _entitlements(FakeGet(answer=(status, raw)))
    assert info.value.code == code
    assert info.value.status == status
    assert not isinstance(info.value, ProxyUnavailable)


@pytest.mark.parametrize(
    "raw",
    [b"not json", b"[]", b"null", b"{}", b'{"mcp": "yes"}', b'{"mcp": 1}', b'{"mcp": null}', b'{"enabled": true}'],
    ids=["not-json", "list", "null", "missing", "string", "int", "null-value", "other-key"],
)
def test_entitlements_bad_200_reply_is_bad_reply(raw: bytes) -> None:
    with pytest.raises(ProxyError) as info:
        _entitlements(FakeGet(answer=(200, raw)))
    assert info.value.code == "bad_reply"
    assert info.value.status == 200


@pytest.mark.parametrize("error", [OSError("refused"), TimeoutError("slow"), ValueError(f"bad header {KEY}")])
def test_entitlements_transport_error_is_unavailable_without_key(error: BaseException) -> None:
    with pytest.raises(ProxyUnavailable) as info:
        _entitlements(FakeGet(error=error))
    assert KEY not in str(info.value)
    assert KEY not in repr(info.value)
    assert info.value.__cause__ is None
    assert info.value.__context__ is None


def test_entitlements_key_never_in_message_even_if_echoed() -> None:
    raw = json.dumps({"code": "bad_key", "message": f"key {KEY} is wrong"}).encode()
    with pytest.raises(ProxyError) as info:
        _entitlements(FakeGet(answer=(401, raw)))
    assert KEY not in str(info.value)
    assert info.value.__cause__ is None
    assert info.value.__context__ is None


def test_entitlements_never_retries() -> None:
    get = FakeGet(error=TimeoutError("slow"))
    with pytest.raises(ProxyUnavailable):
        _entitlements(get)
    assert len(get.calls) == 1


def test_entitlements_default_get_path_sends_get_and_returns_status(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeHTTPS(200, b'{"mcp": false}')
    _route_https(monkeypatch, fake)
    assert ProxyClient(URL, KEY, 7).entitlements() is False
    assert len(fake.requests) == 1
    req = fake.requests[0]
    assert req.get_method() == "GET"
    assert req.full_url == f"{URL}/v1/me"
    assert req.data is None
    assert _header(req, "Authorization") == f"Bearer {KEY}"


def test_entitlements_default_get_path_does_not_follow_redirect(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeHTTPS(302, b"", location="https://elsewhere.example.test/steal")
    _route_https(monkeypatch, fake)
    with pytest.raises(ProxyError) as info:
        ProxyClient(URL, KEY, 5).entitlements()
    assert info.value.code == "bad_reply"
    assert info.value.status == 302
    assert len(fake.requests) == 1
    assert KEY not in str(info.value)


def test_entitlements_default_get_transport_error_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    _route_https(monkeypatch, FakeHTTPS(error=urllib.error.URLError("connection refused")))
    with pytest.raises(ProxyUnavailable) as info:
        ProxyClient(URL, KEY, 5).entitlements()
    assert KEY not in str(info.value)
    assert info.value.__cause__ is None
