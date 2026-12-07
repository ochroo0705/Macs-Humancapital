"""Tests for the Claude adapter and the admin-console settings (provider, key, model, timeout)."""

import io
import json
import urllib.error
from email.message import Message
from typing import Any

import pytest
from accounts.models import User
from django.contrib.auth.models import Group
from django.test import Client

from assistant import config
from assistant.catalog import MODELS
from assistant.entries import ENTRIES
from assistant.models import AssistantSettings
from assistant.plan import Plan
from assistant.prompt import JSON_REPLY, question_block
from assistant.providers import CLAUDE_URL, Choice, ClaudeProvider, ProviderError, get_provider, is_enabled
from assistant.tests.helpers import fake_plan

PASSWORD = "Test-pass-1"  # noqa: S105
SECRET = "sk-ant-test-secret"  # noqa: S105
QUESTION = "ажилтанд чөлөө яаж оруулах вэ"


def _reply(text: str) -> bytes:
    return json.dumps({"content": [{"type": "text", "text": text}]}).encode()


class FakePost:
    def __init__(self, reply: bytes | None = None, exc: BaseException | None = None) -> None:
        self.reply, self.exc = reply, exc
        self.calls: list[tuple[str, dict[str, Any], dict[str, str], int]] = []

    def __call__(self, url: str, body: bytes, headers: dict[str, str], timeout: int) -> bytes:
        self.calls.append((url, json.loads(body), headers, timeout))
        if self.exc is not None:
            raise self.exc
        assert self.reply is not None
        return self.reply


def _claude(post: FakePost) -> ClaudeProvider:
    return ClaudeProvider(api_key=SECRET, model="claude-haiku-5-5", timeout=7, post=post)


def test_claude_choice_parsed() -> None:
    post = FakePost(_reply('{"entry":"leave.record","also":"","lead":"Ингэж бүртгэнэ."}'))
    assert _claude(post).choose(QUESTION, ENTRIES) == Choice("leave.record", "", "Ингэж бүртгэнэ.")


def test_claude_tolerates_text_around_the_object() -> None:
    post = FakePost(_reply('Here: ```json\n{"entry":"","also":"","lead":""}\n```'))
    assert _claude(post).choose(QUESTION, ENTRIES) == Choice("", "", "")


def test_claude_request_shape() -> None:
    post = FakePost(_reply('{"entry":"","also":"","lead":""}'))
    _claude(post).choose(QUESTION, ENTRIES)
    url, body, headers, timeout = post.calls[0]
    assert url == CLAUDE_URL
    assert headers["x-api-key"] == SECRET
    assert headers["anthropic-version"]
    assert timeout == 7
    assert body["model"] == "claude-haiku-5-5"
    assert "temperature" not in body  # newer Claude models reject the parameter (HTTP 400)
    assert body["system"].endswith(JSON_REPLY)
    assert body["messages"] == [{"role": "user", "content": question_block(QUESTION)}]


@pytest.mark.parametrize(
    "reply", [b"not json", _reply("no object here"), _reply('{"entry": 5, "also": "", "lead": ""}')]
)
def test_claude_bad_reply_is_provider_error(reply: bytes) -> None:
    with pytest.raises(ProviderError):
        _claude(FakePost(reply)).choose(QUESTION, ENTRIES)


def test_claude_http_error_keeps_status_but_not_the_key() -> None:
    err = urllib.error.HTTPError(CLAUDE_URL, 401, "bad " + SECRET, Message(), None)
    with pytest.raises(ProviderError, match="HTTP 401") as info:
        _claude(FakePost(exc=err)).choose(QUESTION, ENTRIES)
    assert SECRET not in str(info.value)
    assert info.value.__cause__ is None


def test_claude_network_error_is_provider_error() -> None:
    with pytest.raises(ProviderError):
        _claude(FakePost(exc=TimeoutError("slow"))).choose(QUESTION, ENTRIES)


def test_every_listed_model_belongs_to_a_known_provider() -> None:
    assert set(MODELS) == {"claude", "deepseek", "gemini", "groq", "proxy"}
    assert all(models for models in MODELS.values())


# --- the live configuration ------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_env_is_used_until_the_row_is_saved(settings: Any) -> None:
    settings.ASSISTANT_PROVIDER, settings.ASSISTANT_API_KEY = "claude", "k"
    settings.ASSISTANT_MODEL, settings.ASSISTANT_TIMEOUT = "claude-haiku-5-5", 9
    assert config.current() == config.AssistantConfig("claude", "k", "claude-haiku-5-5", 9)
    assert is_enabled()


@pytest.mark.django_db
def test_saved_row_overrides_env(settings: Any) -> None:
    settings.ASSISTANT_PROVIDER, settings.ASSISTANT_API_KEY = "claude", "env-key"
    settings.ASSISTANT_MODEL = "claude-haiku-5-5"
    AssistantSettings.objects.create(
        pk=1, provider="groq", api_key="db-key", model="llama-3.3-70b-versatile", timeout=20
    )
    assert config.current() == config.AssistantConfig("groq", "db-key", "llama-3.3-70b-versatile", 20)
    provider = get_provider()
    assert provider is not None and provider.name == "groq"


@pytest.mark.django_db
def test_saved_row_with_no_provider_switches_the_assistant_off(settings: Any) -> None:
    settings.ASSISTANT_PROVIDER, settings.ASSISTANT_API_KEY = "claude", "k"
    settings.ASSISTANT_MODEL = "claude-haiku-5-5"
    AssistantSettings.objects.create(pk=1, provider="", api_key="k", model="", timeout=15)
    assert not is_enabled()
    assert get_provider() is None


@pytest.mark.django_db
def test_get_provider_builds_claude() -> None:
    AssistantSettings.objects.create(pk=1, provider="claude", api_key="k", model="claude-haiku-5-5", timeout=11)
    provider = get_provider()
    assert isinstance(provider, ClaudeProvider)
    assert provider.model == "claude-haiku-5-5"


# --- the admin page --------------------------------------------------------------------------------------------------


def _login(client: Client, group: str | None) -> None:
    user = User.objects.create_user(f"set_{group}", password=PASSWORD, is_staff=True)
    if group is not None:
        user.groups.add(Group.objects.get(name=group))
    client.force_login(user)


def _form(**over: Any) -> dict[str, Any]:
    data = {"provider": "claude", "api_key": SECRET, "model": "claude-sonnet-5-5", "timeout": "20"}
    data.update(over)
    return data


# --- why a call failed, visible in the admin log ----------------------------------------------------------------------


def _http_error(code: int, body: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(CLAUDE_URL, code, "x", Message(), io.BytesIO(body.encode()))


def test_claude_http_error_carries_the_providers_message() -> None:
    err = _http_error(401, '{"type":"error","error":{"type":"authentication_error","message":"invalid x-api-key"}}')
    with pytest.raises(ProviderError) as info:
        _claude(FakePost(exc=err)).choose(QUESTION, ENTRIES)
    assert str(info.value) == "HTTP 401: invalid x-api-key"


def test_provider_message_never_contains_the_key() -> None:
    err = _http_error(400, json.dumps({"error": {"message": f"bad key {SECRET} here"}}))
    with pytest.raises(ProviderError) as info:
        _claude(FakePost(exc=err)).choose(QUESTION, ENTRIES)
    assert SECRET not in str(info.value)


def test_non_http_failure_names_the_exception_type() -> None:
    with pytest.raises(ProviderError, match="TimeoutError"):
        _claude(FakePost(exc=TimeoutError("slow"))).choose(QUESTION, ENTRIES)


# --- «Холболт шалгах» -------------------------------------------------------------------------------------------------



class _Stub:
    name, model = "claude", "claude-haiku-5-5"

    def __init__(self, exc: BaseException | None = None) -> None:
        self.exc = exc

    def choose(self, *args: Any, **kwargs: Any) -> Choice:
        if self.exc is not None:
            raise self.exc
        return Choice("", "", "")

    def plan(
        self,
        question: str,
        entries: Any,
        words: Any,
        phrases: Any,
        today: Any,
        previous: str = "",
        refusals: Any = (),
        table_examples: Any = (),
        field_hints: Any = (),
    ) -> Plan:
        return fake_plan(self, question, entries)
