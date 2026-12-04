"""Tests for the proxy provider kind: ProxyProvider sends each model call to the central AI proxy (app/ai_client)."""

import json
from datetime import UTC, date, datetime
from typing import Any

import pytest
from ai_client.client import LimitReached, ProxyError, ProxyReply, ProxyUnavailable

from assistant import providers
from assistant.check import check_connection
from assistant.config import AssistantConfig
from assistant.entries import ENTRIES
from assistant.providers import Choice, LimitReachedError, ProviderError, ProxyProvider, build_provider, is_enabled

KEY = "tenant-key-secret"  # noqa: S105
QUESTION = "ажилтанд чөлөө яаж оруулах вэ"
RESET_AT = datetime(2026, 12, 4, 0, 0, tzinfo=UTC)
CHOOSE_DATA = {"entry": "leave.record", "also": "", "lead": "Ингэж бүртгэнэ."}
PLAN_DATA = {
    "tool": "staff_table",
    "entry": "",
    "also": "",
    "lead": "",
    "parts": [{"param": "department", "value": "Санхүү"}],
    "unmapped": ["ажилтан"],
    "want": "count",
    "chart_kind": "",
    "chart_by": "",
}
JSON_SYSTEM = "Return a JSON object about the columns."
JSON_USER = "Column headings: Нэр, Регистр"
SCHEMA_X: dict[str, Any] = {"type": "object", "properties": {"sql": {"type": "string"}}, "required": ["sql"]}


def _reply(data: Any) -> ProxyReply:
    return ProxyReply(data=data, model="claude-haiku-5-5", tokens_in=120, tokens_out=15)


class FakeProxy:
    """Stands in for ai_client.client.ProxyClient: records each complete() call, then answers or raises."""

    def __init__(self, reply: ProxyReply | None = None, exc: BaseException | None = None) -> None:
        self.reply = _reply(CHOOSE_DATA) if reply is None else reply
        self.exc = exc
        self.calls: list[dict[str, Any]] = []

    def complete(self, **kw: Any) -> ProxyReply:
        self.calls.append(kw)
        if self.exc is not None:
            raise self.exc
        return self.reply


def _proxy(client: FakeProxy | None = None, product: str = "hr") -> ProxyProvider:
    fake = FakeProxy() if client is None else client
    return ProxyProvider(api_key=KEY, model="hc-default", timeout=5, client=fake, product=product)


def test_proxy_choose_uses_alias_and_counts_tokens() -> None:
    fake = FakeProxy()
    provider = _proxy(fake)
    assert provider.choose(QUESTION, ENTRIES) == Choice("leave.record", "", "Ингэж бүртгэнэ.")
    assert fake.calls[0]["alias"] == "hc-default"
    assert fake.calls[0]["schema"] is None
    assert (provider.tokens_in, provider.tokens_out) == (120, 15)


def test_proxy_plan_max_tokens_800_and_complete_json_2000() -> None:
    plan_fake = FakeProxy(_reply(PLAN_DATA))
    _proxy(plan_fake).plan(QUESTION, ENTRIES, [], {}, date(2026, 12, 3))
    assert plan_fake.calls[0]["max_tokens"] == 800

    json_fake = FakeProxy(_reply({"matches": []}))
    assert _proxy(json_fake).complete_json(JSON_SYSTEM, JSON_USER) == {"matches": []}
    assert json_fake.calls[0]["max_tokens"] == 2000
    assert json_fake.calls[0]["system"] == JSON_SYSTEM
    assert json_fake.calls[0]["user"] == JSON_USER


def test_proxy_complete_json_sends_schema_as_text_not_as_field() -> None:
    fake = FakeProxy(_reply({"sql": "SELECT 1"}))
    _proxy(fake).complete_json(JSON_SYSTEM, JSON_USER, schema=SCHEMA_X)
    assert fake.calls[0]["schema"] is None
    assert fake.calls[0]["system"].startswith(JSON_SYSTEM)
    assert json.dumps(SCHEMA_X, ensure_ascii=False) in fake.calls[0]["system"]


def test_limit_reached_becomes_limit_reached_error() -> None:
    limit = LimitReached(scope="tenant", measure="calls", window="day", reset_at=RESET_AT)
    with pytest.raises(LimitReachedError) as info:
        _proxy(FakeProxy(exc=limit)).choose(QUESTION, ENTRIES)
    assert info.value.reset_at == RESET_AT
    assert isinstance(info.value, ProviderError)


@pytest.mark.parametrize(
    ("exc", "text"),
    [
        (ProxyError("bad_key", 401), "proxy bad_key"),
        (ProxyError("tenant_disabled", 403), "proxy tenant_disabled"),
        (ProxyError("provider_failed", 502), "proxy provider_failed"),
        (ProxyUnavailable(), "proxy unavailable"),
    ],
)
def test_other_proxy_error_is_provider_error(exc: ProxyError, text: str) -> None:
    with pytest.raises(ProviderError) as info:
        _proxy(FakeProxy(exc=exc)).choose(QUESTION, ENTRIES)
    assert type(info.value) is ProviderError
    assert str(info.value) == text


@pytest.mark.parametrize(
    "exc",
    [
        ProxyUnavailable(),
        ProxyError("provider_failed", 502),
        LimitReached(scope="tenant", measure="calls", window="minute", reset_at=RESET_AT),
    ],
)
def test_no_tenant_side_retry(exc: ProxyError) -> None:
    fake = FakeProxy(exc=exc)
    with pytest.raises(ProviderError):
        _proxy(fake).complete_json(JSON_SYSTEM, JSON_USER)
    assert len(fake.calls) == 1


@pytest.mark.parametrize(
    "exc",
    [
        LimitReached(scope="tenant", measure="tokens_total", window="month", reset_at=RESET_AT),
        ProxyError("bad_key", 401),
        ProxyUnavailable(),
    ],
)
def test_proxy_error_has_no_context(exc: ProxyError) -> None:
    with pytest.raises(ProviderError) as info:
        _proxy(FakeProxy(exc=exc)).choose(QUESTION, ENTRIES)
    assert info.value.__context__ is None
    assert info.value.__cause__ is None
    assert KEY not in str(info.value)


@pytest.mark.parametrize("data", [None, [], "text", 5])
def test_proxy_non_object_reply_is_provider_error(data: Any) -> None:
    with pytest.raises(ProviderError) as info:
        _proxy(FakeProxy(_reply(data))).complete_json(JSON_SYSTEM, JSON_USER)
    assert str(info.value) == "the model reply does not match the schema"


@pytest.mark.django_db
@pytest.mark.parametrize(("url", "expected"), [("https://proxy.test", True), ("", False)])
def test_is_enabled_proxy_needs_url(settings: Any, url: str, expected: bool) -> None:
    settings.ASSISTANT_PROVIDER = "proxy"
    settings.ASSISTANT_API_KEY = KEY
    settings.ASSISTANT_MODEL = "hc-default"
    settings.AI_PROXY_URL = url
    assert is_enabled() is expected


def test_build_provider_proxy(settings: Any) -> None:
    settings.AI_PROXY_URL = "https://proxy.test"
    provider = build_provider(AssistantConfig("proxy", KEY, "hc-default", 15))
    assert isinstance(provider, ProxyProvider)
    assert provider.name == "proxy"
    assert provider.model == "hc-default"
    settings.AI_PROXY_URL = ""
    assert build_provider(AssistantConfig("proxy", KEY, "hc-default", 15)) is None


def test_saved_proxy_address_beats_the_env_one_and_stands_alone(settings: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    monkeypatch.setattr(providers, "ProxyClient", lambda url, key, timeout: seen.append(url) or FakeProxy())
    settings.AI_PROXY_URL = "https://env.test"
    assert isinstance(
        build_provider(AssistantConfig("proxy", KEY, "hc-default", 15, "https://saved.test")), ProxyProvider
    )
    assert seen == ["https://saved.test"]
    # An empty saved address falls back to the env one; with neither there is no provider.
    build_provider(AssistantConfig("proxy", KEY, "hc-default", 15, ""))
    assert seen[-1] == "https://env.test"
    settings.AI_PROXY_URL = ""
    assert build_provider(AssistantConfig("proxy", KEY, "hc-default", 15, "")) is None
    assert build_provider(AssistantConfig("proxy", KEY, "hc-default", 15, "https://saved.test")) is not None


def test_check_connection_works_with_proxy(settings: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    settings.AI_PROXY_URL = "https://proxy.test"
    fake = FakeProxy()
    monkeypatch.setattr(providers, "ProxyClient", lambda url, key, timeout: fake)
    ok, message = check_connection({"provider": "proxy", "api_key": KEY, "model": "hc-default", "timeout": 15})
    assert ok is True and "Холбогдлоо" in message
    assert fake.calls[0]["alias"] == "hc-default"


def test_check_connection_reports_proxy_failure(settings: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    settings.AI_PROXY_URL = "https://proxy.test"
    fake = FakeProxy(exc=ProxyUnavailable())
    monkeypatch.setattr(providers, "ProxyClient", lambda url, key, timeout: fake)
    ok, message = check_connection({"provider": "proxy", "api_key": KEY, "model": "hc-default", "timeout": 15})
    assert ok is False and message == "Холбогдсонгүй: proxy unavailable"


@pytest.mark.parametrize(("url", "key"), [("   ", KEY), ("https://proxy.test", f"bad\n{KEY}")])
def test_proxy_bad_url_or_key_builds_none(settings: Any, caplog: pytest.LogCaptureFixture, url: str, key: str) -> None:
    settings.AI_PROXY_URL = url
    assert build_provider(AssistantConfig("proxy", key, "hc-default", 15)) is None
    assert KEY not in caplog.text


@pytest.mark.django_db
@pytest.mark.parametrize("provider", ["claude", "gemini", "groq", "deepseek"])
def test_existing_providers_unchanged(settings: Any, provider: str) -> None:
    settings.ASSISTANT_PROVIDER = provider
    settings.ASSISTANT_API_KEY = "k"
    settings.ASSISTANT_MODEL = "m"
    settings.AI_PROXY_URL = ""
    assert is_enabled() is True
    settings.ASSISTANT_PROVIDER = "other"
    assert is_enabled() is False


@pytest.mark.parametrize(("product", "expected"), [("hr", "hr"), ("autoservice", "autoservice")])
def test_proxy_product_header_default_hr(product: str, expected: str) -> None:
    fake = FakeProxy()
    _proxy(fake, product=product).choose(QUESTION, ENTRIES)
    assert fake.calls[0]["product"] == expected


def test_proxy_product_defaults_to_hr() -> None:
    fake = FakeProxy()
    ProxyProvider(api_key=KEY, model="hc-default", timeout=5, client=fake).choose(QUESTION, ENTRIES)
    assert fake.calls[0]["product"] == "hr"
