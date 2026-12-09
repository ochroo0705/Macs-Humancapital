"""Only the MACS AI proxy is offered on the assistant settings page. The other providers are hidden, not removed:
PROVIDER_CHOICES keeps all five, so a row already set to a hidden provider still shows and keeps its value."""

import pytest

from assistant.catalog import PROVIDER_CHOICES, VISIBLE_PROVIDERS, visible_provider_choices
from assistant.forms import AssistantSettingsForm
from assistant.models import AssistantSettings

pytestmark = pytest.mark.django_db

BLANK = ("", "---------")
PROXY = ("proxy", "MACS AI (төв үйлчилгээ)")
CLAUDE = ("claude", "Claude (Anthropic)")
HIDDEN = ["claude", "gemini", "deepseek", "groq"]
SECRET = "sk-ant-saved-secret-123"  # noqa: S105


def _data(**changes: str) -> dict[str, str]:
    data = {
        "provider": "proxy",
        "proxy_url": "https://ai.example.mn",
        "api_key": "mac_key_value_123456",
        "model": "hc-default",
        "timeout": "15",
    }
    data.update(changes)
    return data


def test_only_proxy_is_visible() -> None:
    assert VISIBLE_PROVIDERS == ("proxy",)
    assert visible_provider_choices() == [PROXY]


def test_hidden_providers_stay_in_provider_choices() -> None:
    values = [value for value, _ in PROVIDER_CHOICES]
    assert values == ["claude", "gemini", "deepseek", "groq", "proxy"]


@pytest.mark.parametrize("current", HIDDEN)
def test_current_hidden_provider_is_added(current: str) -> None:
    choices = visible_provider_choices(current)

    assert (current, dict(PROVIDER_CHOICES)[current]) in choices
    assert PROXY in choices
    assert len(choices) == 2


def test_current_proxy_adds_nothing_new() -> None:
    assert visible_provider_choices("proxy") == [PROXY]


@pytest.mark.parametrize("current", ["", "nope", "CLAUDE"])
def test_unknown_or_empty_current_is_ignored(current: str) -> None:
    assert visible_provider_choices(current) == [PROXY]


def test_fresh_form_offers_blank_and_proxy_only() -> None:
    form = AssistantSettingsForm()

    assert list(form.fields["provider"].choices) == [BLANK, PROXY]


def test_claude_row_form_keeps_claude() -> None:
    form = AssistantSettingsForm(instance=AssistantSettings(pk=1, provider="claude", api_key=SECRET))

    assert list(form.fields["provider"].choices) == [BLANK, CLAUDE, PROXY]


def test_hidden_provider_is_rejected_for_fresh_instance() -> None:
    form = AssistantSettingsForm(data=_data(provider="deepseek"))

    assert form.is_valid() is False
    invalid = str(form.fields["provider"].error_messages["invalid_choice"]) % {"value": "deepseek"}
    assert form.errors["provider"] == [invalid]
    assert AssistantSettings.objects.count() == 0


def test_proxy_is_accepted_for_fresh_instance() -> None:
    form = AssistantSettingsForm(data=_data())

    assert form.is_valid(), form.errors


def test_saved_claude_row_can_still_be_saved_as_claude() -> None:
    instance = AssistantSettings(pk=1, provider="claude", api_key=SECRET, model="claude-haiku-5-5", timeout=15)
    form = AssistantSettingsForm(data=_data(provider="claude", model="claude-haiku-5-5", api_key=""), instance=instance)

    assert form.is_valid(), form.errors
    assert form.cleaned_data["provider"] == "claude"
