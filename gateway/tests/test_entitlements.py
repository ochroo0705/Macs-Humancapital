"""The entitlement cache and its HTTP fetch. No test touches the network: fetch functions are fakes or MockTransport."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx2
import pytest

from gateway.entitlements import EntitlementCache, http_fetch, parse_entitlements

SECRET = "SECRET-TOKEN-XYZ"  # noqa: S105 (test value, not a secret)
PROXY_URL = "https://proxy.internal.example.test/v1/entitlements"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeFetch:
    """Returns the next queued answer; an exception instance in the queue is raised instead."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.calls = 0

    def __call__(self) -> dict[str, bool]:
        self.calls += 1
        answer = self.answers[0] if len(self.answers) == 1 else self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return dict(answer)


def make_cache(fetch: FakeFetch, clock: Clock, **kwargs: Any) -> EntitlementCache:
    return EntitlementCache(fetch=fetch, clock=clock, **kwargs)


def test_never_loaded_means_everything_is_off() -> None:
    cache = make_cache(FakeFetch({"acme": True}), Clock())

    assert cache.allowed("acme") is False


def test_refresh_loads_the_snapshot() -> None:
    cache = make_cache(FakeFetch({"acme": True, "beta": False}), Clock())

    assert cache.refresh() is True

    assert cache.allowed("acme") is True
    assert cache.allowed("beta") is False


def test_missing_slug_is_off() -> None:
    cache = make_cache(FakeFetch({"acme": True}), Clock())
    cache.refresh()

    assert cache.allowed("someone-else") is False


def test_allowed_never_calls_fetch() -> None:
    fetch = FakeFetch({"acme": True})
    cache = make_cache(fetch, Clock())
    cache.refresh()

    for _ in range(5):
        cache.allowed("acme")
        cache.allowed("missing")

    assert fetch.calls == 1


def test_a_successful_refresh_replaces_the_snapshot() -> None:
    clock = Clock()
    fetch = FakeFetch({"acme": True}, {"acme": False})
    cache = make_cache(fetch, clock)
    cache.refresh()
    assert cache.allowed("acme") is True

    cache.refresh()

    assert cache.allowed("acme") is False


def test_failed_refresh_keeps_the_last_good_snapshot(caplog: pytest.LogCaptureFixture) -> None:
    clock = Clock()
    fetch = FakeFetch({"acme": True}, RuntimeError("proxy down"))
    cache = make_cache(fetch, clock)
    cache.refresh()
    clock.now += 600

    with caplog.at_level(logging.WARNING, logger="gateway.entitlements"):
        assert cache.refresh() is False

    assert cache.allowed("acme") is True
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_stale_snapshot_expires_to_everything_off() -> None:
    clock = Clock()
    cache = make_cache(FakeFetch({"acme": True}, RuntimeError("down")), clock, max_stale_seconds=86400)
    cache.refresh()

    clock.now += 86400
    assert cache.allowed("acme") is True  # exactly at the limit is still fresh

    clock.now += 1
    assert cache.allowed("acme") is False


def test_a_later_successful_refresh_clears_expiry() -> None:
    clock = Clock()
    fetch = FakeFetch({"acme": True}, RuntimeError("down"), {"acme": True})
    cache = make_cache(fetch, clock, max_stale_seconds=100)
    cache.refresh()
    clock.now += 200
    cache.refresh()
    assert cache.allowed("acme") is False

    cache.refresh()

    assert cache.allowed("acme") is True


def test_failed_first_refresh_leaves_everything_off() -> None:
    cache = make_cache(FakeFetch(RuntimeError("down")), Clock())

    assert cache.refresh() is False
    assert cache.allowed("acme") is False


def test_token_and_url_never_reach_the_log(caplog: pytest.LogCaptureFixture) -> None:
    message = f"connect failed for {PROXY_URL} with Bearer {SECRET}"
    cache = make_cache(FakeFetch(ValueError(message)), Clock())

    with caplog.at_level(logging.DEBUG):
        cache.refresh()

    assert SECRET not in caplog.text
    assert "proxy.internal.example.test" not in caplog.text


def test_fetch_exception_text_is_not_propagated() -> None:
    cache = make_cache(FakeFetch(RuntimeError(f"Bearer {SECRET}")), Clock())

    # refresh() swallows the exception; it must not re-raise anything that could carry the token.
    assert cache.refresh() is False


@pytest.mark.parametrize(
    "body",
    [
        [],
        "tenants",
        {},
        {"tenants": []},
        {"tenants": {"acme": True}},
        {"tenants": {"acme": {}}},
        {"tenants": {"acme": {"mcp": "true"}}},
        {"tenants": {"acme": {"mcp": 1}}},
        {"tenants": {"acme": {"mcp": None}}},
    ],
)
def test_parse_rejects_any_other_shape(body: Any) -> None:
    with pytest.raises(ValueError):
        parse_entitlements(body)


def test_parse_accepts_the_proxy_shape() -> None:
    body = {"tenants": {"acme": {"mcp": True}, "beta": {"mcp": False}}}

    assert parse_entitlements(body) == {"acme": True, "beta": False}


def test_parse_accepts_an_empty_tenant_list() -> None:
    assert parse_entitlements({"tenants": {}}) == {}


def test_parse_ignores_extra_keys_at_both_levels() -> None:
    body = {
        "version": 2,
        "tenants": {"acme": {"mcp": True, "features": ["x"]}, "beta": {"mcp": False, "note": "n"}},
        "generated_at": "2026-12-09T00:00:00Z",
    }

    assert parse_entitlements(body) == {"acme": True, "beta": False}


def test_http_fetch_accepts_a_body_of_exactly_one_mebibyte(monkeypatch: pytest.MonkeyPatch) -> None:
    head = b'{"tenants": {"acme": {"mcp": true}}, "pad": "'
    tail = b'"}'
    body = head + b"x" * (1024 * 1024 - len(head) - len(tail)) + tail
    assert len(body) == 1024 * 1024

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=body)

    assert http_fetch(PROXY_URL, SECRET, transport=_mock_client(handler)) == {"acme": True}


def test_http_fetch_refuses_a_body_over_one_mebibyte() -> None:
    body = b'{"tenants": {}, "pad": "' + b"x" * (1024 * 1024) + b'"}'
    assert len(body) > 1024 * 1024

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=body)

    with pytest.raises(ValueError, match="1 MiB"):
        http_fetch(PROXY_URL, SECRET, transport=_mock_client(handler))


def _mock_client(handler: Any) -> httpx2.MockTransport:
    return httpx2.MockTransport(handler)


def test_http_fetch_sends_bearer_and_parses(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={"tenants": {"acme": {"mcp": True}}})

    result = http_fetch(PROXY_URL, SECRET, transport=_mock_client(handler))

    assert result == {"acme": True}
    assert len(seen) == 1
    assert seen[0].method == "GET"
    assert seen[0].headers["authorization"] == f"Bearer {SECRET}"
    assert str(seen[0].url) == PROXY_URL


def test_http_fetch_does_not_follow_redirects() -> None:
    seen: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(str(request.url))
        if len(seen) == 1:
            return httpx2.Response(302, headers={"location": "https://elsewhere.example.test/x"})
        return httpx2.Response(200, json={"tenants": {}})

    with pytest.raises(ValueError):
        http_fetch(PROXY_URL, SECRET, transport=_mock_client(handler))

    assert seen == [PROXY_URL]


@pytest.mark.parametrize("status", [401, 404, 500])
def test_http_fetch_refuses_non_200_without_the_token(status: int) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, text=f"echo {SECRET}")

    with pytest.raises(ValueError) as info:
        http_fetch(PROXY_URL, SECRET, transport=_mock_client(handler))

    assert SECRET not in str(info.value)
    assert str(status) in str(info.value)


def test_http_fetch_refuses_non_json() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, text="<html>not json</html>")

    with pytest.raises(ValueError):
        http_fetch(PROXY_URL, SECRET, transport=_mock_client(handler))


def test_http_fetch_refuses_wrong_shape() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"tenants": {"acme": {"mcp": "yes"}}})

    with pytest.raises(ValueError):
        http_fetch(PROXY_URL, SECRET, transport=_mock_client(handler))


def test_run_refreshes_repeatedly_and_stops_on_cancel() -> None:
    fetch = FakeFetch({"acme": True})
    cache = EntitlementCache(fetch=fetch, refresh_seconds=0, clock=Clock())

    async def go() -> None:
        task = asyncio.create_task(cache.run())
        while fetch.calls < 3:
            await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(go())

    assert fetch.calls >= 3
    assert cache.allowed("acme") is True


def test_run_keeps_going_after_a_failed_refresh() -> None:
    fetch = FakeFetch(RuntimeError("down"), RuntimeError("down"), {"acme": True})
    cache = EntitlementCache(fetch=fetch, refresh_seconds=0, clock=Clock())

    async def go() -> None:
        task = asyncio.create_task(cache.run())
        while cache.allowed("acme") is False:
            await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(go())

    assert fetch.calls == 3


def test_defaults_are_sixty_seconds_and_one_day() -> None:
    cache = EntitlementCache(fetch=FakeFetch({}), clock=Clock())

    assert cache.refresh_seconds == 60
    assert cache.max_stale_seconds == 86400
