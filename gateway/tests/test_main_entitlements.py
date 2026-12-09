"""Config for the MCP switch: ENTITLEMENTS_URL and ENTITLEMENTS_TOKEN come as a pair, or not at all."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

import gateway.__main__ as entry
from gateway.entitlements import EntitlementCache
from gateway.tests.conftest import BASE_DOMAIN

TOKEN = "ENT-TOKEN-SECRET-123"  # noqa: S105 (test value, not a secret)
URL = "https://proxy.internal.example.test"


@pytest.fixture
def no_logging_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(entry.logging, "basicConfig", lambda **kwargs: None)


def test_neither_set_means_no_enforcement() -> None:
    assert entry.entitlements_from_env({}) is None
    assert entry.entitlements_from_env({"ENTITLEMENTS_URL": "  ", "ENTITLEMENTS_TOKEN": ""}) is None


def test_both_set_builds_a_cache_that_fetches_the_v1_path() -> None:
    cache = entry.entitlements_from_env({"ENTITLEMENTS_URL": URL + "/", "ENTITLEMENTS_TOKEN": TOKEN})

    assert isinstance(cache, EntitlementCache)
    assert cache.refresh_seconds == 60
    assert cache.max_stale_seconds == 86400


def test_fetch_uses_the_url_and_token_given(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, str]] = []

    def fake_http_fetch(url: str, token: str, timeout: float = 5) -> dict[str, bool]:
        seen.append((url, token))
        return {"acme": True}

    monkeypatch.setattr(entry, "http_fetch", fake_http_fetch)
    cache = entry.entitlements_from_env({"ENTITLEMENTS_URL": URL + "/", "ENTITLEMENTS_TOKEN": TOKEN})
    assert cache is not None

    assert cache.refresh() is True
    assert seen == [(URL + "/v1/entitlements", TOKEN)]


@pytest.mark.parametrize(
    "url",
    [
        "https://proxy.internal.example.test",
        "https://proxy.internal.example.test/base/",
        "HTTPS://proxy.internal.example.test",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://[::1]:8000",
    ],
)
def test_allowed_urls_are_accepted(url: str) -> None:
    cache = entry.entitlements_from_env({"ENTITLEMENTS_URL": url, "ENTITLEMENTS_TOKEN": TOKEN})

    assert isinstance(cache, EntitlementCache)


@pytest.mark.parametrize(
    "url",
    [
        "http://proxy.internal.example.test",
        "http://10.0.0.5",
        "http://localhost.evil.test",
        "http://[::2]:8000",
        "ftp://proxy.internal.example.test",
        "proxy.internal.example.test",
    ],
)
def test_non_https_urls_are_refused_without_printing_them(url: str) -> None:
    with pytest.raises(SystemExit, match="ENTITLEMENTS_URL") as info:
        entry.entitlements_from_env({"ENTITLEMENTS_URL": url, "ENTITLEMENTS_TOKEN": TOKEN})

    assert url not in str(info.value)
    assert TOKEN not in str(info.value)


@pytest.mark.parametrize("url", ["https://", "http://"])
def test_url_without_a_host_is_refused(url: str) -> None:
    with pytest.raises(SystemExit, match="ENTITLEMENTS_URL"):
        entry.entitlements_from_env({"ENTITLEMENTS_URL": url, "ENTITLEMENTS_TOKEN": TOKEN})


def test_only_url_set_refuses_and_does_not_print_the_token() -> None:
    with pytest.raises(SystemExit, match="ENTITLEMENTS_TOKEN") as info:
        entry.entitlements_from_env({"ENTITLEMENTS_URL": URL})

    assert URL not in str(info.value)


def test_only_token_set_refuses_and_does_not_print_the_token() -> None:
    with pytest.raises(SystemExit, match="ENTITLEMENTS_URL") as info:
        entry.entitlements_from_env({"ENTITLEMENTS_TOKEN": TOKEN})

    assert TOKEN not in str(info.value)


def test_main_refuses_to_start_with_a_half_set_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_logging_config: None
) -> None:
    started: list[bool] = []
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **kwargs: started.append(True))
    monkeypatch.delenv("GATEWAY_MODE", raising=False)
    monkeypatch.delenv("ENTITLEMENTS_URL", raising=False)
    monkeypatch.setenv("ENTITLEMENTS_TOKEN", TOKEN)
    monkeypatch.setenv("GATEWAY_BASE_DOMAIN", BASE_DOMAIN)
    monkeypatch.setenv("GATEWAY_REGISTRY", str(tmp_path / "registry.sqlite3"))

    with pytest.raises(SystemExit) as info:
        entry.main()

    assert started == []
    assert TOKEN not in str(info.value)


def test_main_passes_the_cache_to_create_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_logging_config: None
) -> None:
    seen: dict[str, Any] = {}

    def fake_create_app(*args: Any, **kwargs: Any) -> object:
        seen.update(kwargs)
        return object()

    monkeypatch.setattr(entry, "create_app", fake_create_app)
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **kwargs: None)
    monkeypatch.delenv("GATEWAY_MODE", raising=False)
    monkeypatch.setenv("ENTITLEMENTS_URL", URL)
    monkeypatch.setenv("ENTITLEMENTS_TOKEN", TOKEN)
    monkeypatch.setenv("GATEWAY_BASE_DOMAIN", BASE_DOMAIN)
    monkeypatch.setenv("GATEWAY_REGISTRY", str(tmp_path / "registry.sqlite3"))

    entry.main()

    assert isinstance(seen["entitlements"], EntitlementCache)


def test_main_passes_none_when_not_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_logging_config: None
) -> None:
    seen: dict[str, Any] = {}

    def fake_create_app(*args: Any, **kwargs: Any) -> object:
        seen.update(kwargs)
        return object()

    monkeypatch.setattr(entry, "create_app", fake_create_app)
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **kwargs: None)
    monkeypatch.delenv("GATEWAY_MODE", raising=False)
    monkeypatch.delenv("ENTITLEMENTS_URL", raising=False)
    monkeypatch.delenv("ENTITLEMENTS_TOKEN", raising=False)
    monkeypatch.setenv("GATEWAY_BASE_DOMAIN", BASE_DOMAIN)
    monkeypatch.setenv("GATEWAY_REGISTRY", str(tmp_path / "registry.sqlite3"))

    entry.main()

    assert seen["entitlements"] is None
