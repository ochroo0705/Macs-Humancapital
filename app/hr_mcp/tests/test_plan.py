"""Tests for hr_mcp.plan: whether the tenant's AI plan includes the MCP connection. No network: the fetch seam is
faked, the assistant's configuration is replaced by a fake, and the clock is passed in explicitly. Cache state is
cleared before and after each test."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
from ai_client.client import ProxyError, ProxyUnavailable
from assistant import config as assistant_config
from assistant.config import AssistantConfig

from hr_mcp import plan

URL = "https://ai.example.test"
KEY = "tk_test_PLAN_KEY_0123456789"
TTL = 300
RETRY = 30


class FakeFetch:
    """The fetch seam: answers from a list (the last item repeats; an exception item is raised), and records calls."""

    def __init__(self, *answers: Any, delay: float = 0.0) -> None:
        self.answers = list(answers)
        self.delay = delay
        self.calls: list[tuple[str, str, int]] = []
        self.lock = threading.Lock()

    def __call__(self, url: str, key: str, timeout: int) -> bool:
        with self.lock:
            self.calls.append((url, key, timeout))
            answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if self.delay:
            time.sleep(self.delay)
        if isinstance(answer, BaseException):
            raise answer
        return bool(answer)


@pytest.fixture(autouse=True)
def _clean_cache() -> Iterator[None]:
    plan.reset_cache()
    yield
    plan.reset_cache()


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> AssistantConfig:
    cfg = AssistantConfig(provider="proxy", api_key=KEY, model="hc-default", timeout=7, proxy_url=URL)
    monkeypatch.setattr(assistant_config, "current", lambda: cfg)
    return cfg


def _use(monkeypatch: pytest.MonkeyPatch, fetch: FakeFetch) -> FakeFetch:
    monkeypatch.setattr(plan, "_fetch_entitlements", fetch)
    return fetch


def test_not_configured_is_false_and_never_fetches(settings: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    fetch = _use(monkeypatch, FakeFetch(True))
    settings.AI_PROXY_URL = ""
    monkeypatch.setattr(
        assistant_config, "current", lambda: AssistantConfig(provider="", api_key="", model="", timeout=5)
    )
    assert plan.ai_connection_in_plan(now=0) is False
    assert fetch.calls == []


def test_blank_key_is_false_and_never_fetches(monkeypatch: pytest.MonkeyPatch) -> None:
    fetch = _use(monkeypatch, FakeFetch(True))
    cfg = AssistantConfig(provider="proxy", api_key="  ", model="m", timeout=5, proxy_url=URL)
    monkeypatch.setattr(assistant_config, "current", lambda: cfg)
    assert plan.ai_connection_in_plan(now=0) is False
    assert fetch.calls == []


def test_console_url_wins_over_setting_and_timeout_is_used(
    configured: AssistantConfig, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.AI_PROXY_URL = "https://other.example.test"
    fetch = _use(monkeypatch, FakeFetch(True))
    assert plan.ai_connection_in_plan(now=0) is True
    assert fetch.calls == [(URL, KEY, 7)]


def test_url_falls_back_to_setting_when_console_empty(settings: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = AssistantConfig(provider="proxy", api_key=KEY, model="m", timeout=7)
    monkeypatch.setattr(assistant_config, "current", lambda: cfg)
    settings.AI_PROXY_URL = "https://setting.example.test"
    fetch = _use(monkeypatch, FakeFetch(False))
    assert plan.ai_connection_in_plan(now=0) is False
    assert fetch.calls[0][0] == "https://setting.example.test"


@pytest.mark.parametrize("answer", [True, False])
def test_answer_is_kept_for_300_seconds(
    configured: AssistantConfig, monkeypatch: pytest.MonkeyPatch, answer: bool
) -> None:
    fetch = _use(monkeypatch, FakeFetch(answer, not answer))
    assert plan.ai_connection_in_plan(now=1000) is answer
    assert plan.ai_connection_in_plan(now=1000 + TTL - 1) is answer
    assert len(fetch.calls) == 1
    assert plan.ai_connection_in_plan(now=1000 + TTL) is (not answer)
    assert len(fetch.calls) == 2


def test_failed_refresh_keeps_last_known_answer_at_any_age(
    configured: AssistantConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetch = _use(monkeypatch, FakeFetch(True, ProxyUnavailable()))
    assert plan.ai_connection_in_plan(now=0) is True
    assert plan.ai_connection_in_plan(now=10 * 86400) is True  # ten days later the refresh fails; the answer stays
    assert len(fetch.calls) == 2


def test_never_answered_and_failing_is_false(configured: AssistantConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    fetch = _use(monkeypatch, FakeFetch(ProxyUnavailable()))
    assert plan.ai_connection_in_plan(now=0) is False
    assert len(fetch.calls) == 1


def test_retry_after_failure_is_throttled_to_30_seconds(
    configured: AssistantConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetch = _use(monkeypatch, FakeFetch(ProxyUnavailable(), ProxyUnavailable(), True))
    assert plan.ai_connection_in_plan(now=0) is False
    assert plan.ai_connection_in_plan(now=RETRY - 1) is False
    assert len(fetch.calls) == 1  # inside the 30 seconds the proxy is not asked again
    assert plan.ai_connection_in_plan(now=RETRY) is False  # the retry happens and fails again
    assert len(fetch.calls) == 2
    assert plan.ai_connection_in_plan(now=2 * RETRY) is True  # the proxy answers now
    assert len(fetch.calls) == 3


def test_stale_answer_is_retried_only_every_30_seconds(
    configured: AssistantConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetch = _use(monkeypatch, FakeFetch(True, ProxyUnavailable()))
    assert plan.ai_connection_in_plan(now=0) is True
    assert plan.ai_connection_in_plan(now=TTL) is True  # stale; the refresh fails; the last answer is kept
    assert plan.ai_connection_in_plan(now=TTL + 1) is True
    assert plan.ai_connection_in_plan(now=TTL + RETRY - 1) is True
    assert len(fetch.calls) == 2


def test_config_change_drops_the_old_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    holder = {"cfg": AssistantConfig(provider="proxy", api_key="tk_one", model="m", timeout=5, proxy_url=URL)}
    monkeypatch.setattr(assistant_config, "current", lambda: holder["cfg"])
    fetch = _use(monkeypatch, FakeFetch(True, False))
    assert plan.ai_connection_in_plan(now=0) is True
    holder["cfg"] = AssistantConfig(provider="proxy", api_key="tk_two", model="m", timeout=5, proxy_url=URL)
    assert plan.ai_connection_in_plan(now=1) is False  # a new key is another tenant: the old answer is not reused
    assert len(fetch.calls) == 2


def test_reset_cache_forgets_the_answer(configured: AssistantConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    fetch = _use(monkeypatch, FakeFetch(True, False))
    assert plan.ai_connection_in_plan(now=0) is True
    plan.reset_cache()
    assert plan.ai_connection_in_plan(now=1) is False
    assert len(fetch.calls) == 2


def test_concurrent_callers_share_one_fetch(configured: AssistantConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    fetch = _use(monkeypatch, FakeFetch(True, delay=0.05))
    results: list[bool] = []
    threads = [threading.Thread(target=lambda: results.append(plan.ai_connection_in_plan(now=0))) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [True] * 8
    assert len(fetch.calls) == 1


def test_proxy_error_of_any_kind_counts_as_failure(
    configured: AssistantConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetch = _use(monkeypatch, FakeFetch(ProxyError("tenant_disabled", 403), True))
    assert plan.ai_connection_in_plan(now=0) is False
    assert plan.ai_connection_in_plan(now=RETRY) is True
    assert len(fetch.calls) == 2
