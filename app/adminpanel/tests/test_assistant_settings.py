"""The assistant settings service: load_assistant_settings, save_assistant_settings and
test_assistant_connection (adminpanel.assistant_settings). The key is write-only: no payload carries it, and a
connection message never echoes it."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from accounts import audit_context
from accounts.models import User
from assistant.models import AssistantSettings
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied
from django.http import Http404

from adminpanel import assistant_settings as service
from adminpanel.assistant_settings import load_assistant_settings, save_assistant_settings
from adminpanel.assistant_settings import test_assistant_connection as run_connection_test
from adminpanel.models import ADDITION, CHANGE, AdminAction

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
SECRET = "sk-ant-saved-secret-123"  # noqa: S105
ENV_KEY = "sk-ant-env-secret-456"  # noqa: S105
MODEL_MESSAGE = "Загварын нэр буруу байна (латин үсэг, тоо, . _ : / - л болно)."


@pytest.fixture(autouse=True)
def _clean_context() -> Iterator[None]:
    audit_context.clear_context()
    yield
    audit_context.clear_context()


def _user(name: str, perms: tuple[str, ...] = (), superuser: bool = False, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=staff)
    for codename in perms:
        user.user_permissions.add(Permission.objects.get(content_type__app_label="assistant", codename=codename))
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture
def actor() -> User:
    """A superuser: may view, change and test the settings."""
    user = _user("assistant_settings_actor", superuser=True)
    audit_context.set_context(user, None)
    return user


def _values(**changes: str) -> dict[str, str]:
    """A valid save for the visible provider (proxy). The other providers are hidden from the page, so a fresh row
    can no longer be saved with them; a row already set to one keeps it (see test_visible_providers.py)."""
    values = {
        "provider": "proxy",
        "proxy_url": "https://ai.example.mn",
        "api_key": "",
        "model": "hc-default",
        "timeout": "15",
    }
    values.update(changes)
    return values


def test_providers_list_offers_only_proxy_for_a_fresh_row(actor: User, settings: Any) -> None:
    settings.ASSISTANT_PROVIDER = ""

    out = load_assistant_settings(actor)

    assert [provider["value"] for provider in out["providers"]] == ["proxy"]
    assert out["providers"][0]["models"] == ["hc-default"]


def test_providers_list_offers_only_proxy_for_a_proxy_row(actor: User) -> None:
    AssistantSettings.objects.create(pk=1, provider="proxy", api_key=SECRET, model="hc-default", timeout=15)

    out = load_assistant_settings(actor)

    assert [provider["value"] for provider in out["providers"]] == ["proxy"]


def test_providers_list_keeps_a_hidden_provider_the_row_already_uses(actor: User) -> None:
    AssistantSettings.objects.create(pk=1, provider="claude", api_key=SECRET, model="claude-haiku-5-5", timeout=15)

    out = load_assistant_settings(actor)

    assert [provider["value"] for provider in out["providers"]] == ["claude", "proxy"]
    claude = next(provider for provider in out["providers"] if provider["value"] == "claude")
    assert "claude-haiku-5-5" in claude["models"]


def test_providers_list_keeps_a_hidden_env_provider_for_a_fresh_row(actor: User, settings: Any) -> None:
    settings.ASSISTANT_PROVIDER = "claude"
    settings.ASSISTANT_API_KEY = ENV_KEY

    out = load_assistant_settings(actor)

    assert [provider["value"] for provider in out["providers"]] == ["claude", "proxy"]


def test_no_row_loads_env_values_and_writes_nothing(actor: User, settings: Any) -> None:
    settings.ASSISTANT_PROVIDER = "claude"
    settings.ASSISTANT_API_KEY = ENV_KEY
    settings.ASSISTANT_MODEL = "claude-haiku-5-5"
    settings.ASSISTANT_TIMEOUT = 20

    out = load_assistant_settings(actor)

    assert AssistantSettings.objects.count() == 0
    assert out["is_new"] is True
    assert out["has_key"] is True
    assert out["can_change"] is True
    values = {field["name"]: field["value"] for field in out["fields"]}
    assert values["provider"] == "claude"
    assert values["model"] == "claude-haiku-5-5"
    assert values["timeout"] == "20"


def test_key_never_in_payload(actor: User) -> None:
    AssistantSettings.objects.create(pk=1, provider="claude", api_key=SECRET, model="claude-haiku-5-5", timeout=15)

    out = load_assistant_settings(actor)

    assert out["has_key"] is True
    assert SECRET not in json.dumps(out, ensure_ascii=False, default=str)
    key_field = next(field for field in out["fields"] if field["name"] == "api_key")
    assert key_field["value"] == ""


def test_empty_key_box_keeps_saved_key(actor: User) -> None:
    AssistantSettings.objects.create(pk=1, provider="claude", api_key=SECRET, model="claude-haiku-5-5", timeout=15)

    result = save_assistant_settings(actor, _values(api_key="", timeout="9"))

    assert result["ok"] is True
    row = AssistantSettings.objects.get(pk=1)
    assert row.api_key == SECRET
    assert row.timeout == 9


def test_provider_without_key_refused(actor: User, settings: Any) -> None:
    settings.ASSISTANT_API_KEY = ""

    result = save_assistant_settings(actor, _values(api_key=""))

    assert result["ok"] is False
    assert "api_key" in result["field_errors"]
    assert AssistantSettings.objects.count() == 0


def test_provider_empty_turns_off_without_key(actor: User, settings: Any) -> None:
    settings.ASSISTANT_API_KEY = ""

    result = save_assistant_settings(actor, _values(provider="", api_key="", model=""))

    assert result["ok"] is True
    assert result["id"] == 1
    assert AssistantSettings.objects.get(pk=1).provider == ""


def test_bad_model_name_refused_with_django_message(actor: User) -> None:
    result = save_assistant_settings(actor, _values(api_key=SECRET, model="bad model!"))

    assert result["ok"] is False
    assert result["field_errors"]["model"] == [MODEL_MESSAGE]
    assert AssistantSettings.objects.count() == 0


def test_first_save_creates_row_and_one_log_entry_without_key(actor: User) -> None:
    result = save_assistant_settings(actor, _values(api_key=SECRET))

    assert result["ok"] is True
    assert result["id"] == 1
    assert AssistantSettings.objects.get(pk=1).api_key == SECRET
    entries = list(AdminAction.objects.filter(user_id=actor.pk))
    assert len(entries) == 1
    assert entries[0].action_flag == ADDITION
    assert SECRET not in entries[0].change_message


def test_later_save_logs_a_change(actor: User) -> None:
    AssistantSettings.objects.create(pk=1, provider="claude", api_key=SECRET, model="claude-haiku-5-5", timeout=15)

    result = save_assistant_settings(actor, _values(api_key="", timeout="12"))

    assert result["ok"] is True
    entry = AdminAction.objects.get(user_id=actor.pk)
    assert entry.action_flag == CHANGE
    assert SECRET not in entry.change_message


def test_connection_test_saves_nothing(actor: User, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []

    def fake_check(values: dict[str, Any]) -> tuple[bool, str]:
        seen.append(values)
        return True, "Холбогдлоо (5 мс)."

    monkeypatch.setattr(service, "check_connection", fake_check)

    result = run_connection_test(actor, _values(api_key=SECRET))

    assert result == {"ok": True, "message": "Холбогдлоо (5 мс)."}
    assert seen[0]["api_key"] == SECRET
    assert AssistantSettings.objects.count() == 0


def test_connection_uses_saved_key_when_box_is_empty(actor: User, monkeypatch: pytest.MonkeyPatch) -> None:
    AssistantSettings.objects.create(pk=1, provider="claude", api_key=SECRET, model="claude-haiku-5-5", timeout=15)
    seen: list[dict[str, Any]] = []

    def fake_check(values: dict[str, Any]) -> tuple[bool, str]:
        seen.append(values)
        return True, "Холбогдлоо (5 мс)."

    monkeypatch.setattr(service, "check_connection", fake_check)

    run_connection_test(actor, _values(api_key=""))

    assert seen[0]["api_key"] == SECRET


def test_connection_message_does_not_echo_key(actor: User, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_check(values: dict[str, Any]) -> tuple[bool, str]:
        return False, f"Холбогдсонгүй: HTTP 401: invalid x-api-key {values['api_key']}"

    monkeypatch.setattr(service, "check_connection", fake_check)

    result = run_connection_test(actor, _values(api_key=SECRET))

    assert result["ok"] is False
    assert SECRET not in result["message"]
    assert "«…»" in result["message"]


def test_connection_form_problem_answers_not_ok(actor: User) -> None:
    result = run_connection_test(actor, _values(api_key=SECRET, model="bad model!"))

    assert result["ok"] is False
    assert "Загвар: " in result["message"]
    assert MODEL_MESSAGE in result["message"]


def test_view_only_user_cannot_test_or_save(actor: User) -> None:
    viewer = _user("assistant_settings_viewer", perms=("view_assistantsettings",))
    audit_context.set_context(viewer, None)

    assert load_assistant_settings(viewer)["can_change"] is False
    with pytest.raises(PermissionDenied):
        run_connection_test(viewer, _values(api_key=SECRET))
    with pytest.raises(PermissionDenied):
        save_assistant_settings(viewer, _values(api_key=SECRET))
    assert AssistantSettings.objects.count() == 0


def test_user_without_view_gets_404_and_non_staff_gets_404(actor: User) -> None:
    nobody = _user("assistant_settings_nobody", perms=())
    outsider = _user("assistant_settings_outsider", perms=("change_assistantsettings",), staff=False)

    with pytest.raises(Http404):
        load_assistant_settings(nobody)
    with pytest.raises(Http404):
        save_assistant_settings(nobody, _values(api_key=SECRET))
    with pytest.raises(Http404):
        run_connection_test(outsider, _values(api_key=SECRET))


def test_proxy_address_is_saved_trimmed_and_checked(actor: User, settings: Any) -> None:
    settings.AI_PROXY_URL = ""
    proxy = _values(provider="proxy", model="hc-default", api_key="mac_key_value_123456")

    missing = save_assistant_settings(actor, {**proxy, "proxy_url": ""})
    assert not missing["ok"]
    assert "proxy_url" in missing["field_errors"]

    for bad in ("ai.example.mn", "ftp://ai.example.mn", "https://ai.example.mn/x?y=1", "https://u:p@ai.example.mn"):
        assert "proxy_url" in save_assistant_settings(actor, {**proxy, "proxy_url": bad})["field_errors"], bad

    ok = save_assistant_settings(actor, {**proxy, "proxy_url": " https://ai.example.mn/ "})
    assert ok["ok"]
    assert AssistantSettings.objects.get(pk=1).proxy_url == "https://ai.example.mn"
    assert load_assistant_settings(actor)["fields"][1]["name"] == "proxy_url"
    assert load_assistant_settings(actor)["fields"][1]["value"] == "https://ai.example.mn"


def test_proxy_address_may_stay_empty_when_the_env_has_one(actor: User, settings: Any) -> None:
    settings.AI_PROXY_URL = "https://env.test"
    proxy = _values(provider="proxy", model="hc-default", api_key="mac_key_value_123456", proxy_url="")
    assert save_assistant_settings(actor, proxy)["ok"]
    assert load_assistant_settings(actor)["fields"][1]["value"] == ""


# --- the form's rules as the service applies them: timeout bounds, model name, and the first save's env key ---


@pytest.mark.parametrize("timeout", ["2", "61", "abc", "-1"])
def test_timeout_outside_the_bounds_or_not_a_number_is_refused(actor: User, timeout: str) -> None:
    result = save_assistant_settings(actor, _values(api_key=SECRET, timeout=timeout))

    assert result["ok"] is False
    assert "timeout" in result["field_errors"]
    assert AssistantSettings.objects.count() == 0


@pytest.mark.parametrize("timeout", ["3", "60"])
def test_timeout_at_the_bounds_is_accepted(actor: User, timeout: str) -> None:
    result = save_assistant_settings(actor, _values(api_key=SECRET, timeout=timeout))

    assert result["ok"] is True
    assert AssistantSettings.objects.get(pk=1).timeout == int(timeout)


def test_model_name_of_61_characters_is_refused(actor: User) -> None:
    result = save_assistant_settings(actor, _values(api_key=SECRET, model="a" * 61))

    assert result["ok"] is False
    assert "model" in result["field_errors"]
    assert AssistantSettings.objects.count() == 0


def test_model_name_with_a_space_or_non_latin_letter_is_refused(actor: User) -> None:
    for model in ("claude haiku", "клод-модель"):
        result = save_assistant_settings(actor, _values(api_key=SECRET, model=model))
        assert result["ok"] is False
        assert result["field_errors"]["model"] == [MODEL_MESSAGE]
    assert AssistantSettings.objects.count() == 0


def test_typed_model_name_not_in_the_list_is_accepted(actor: User) -> None:
    result = save_assistant_settings(actor, _values(api_key=SECRET, model="my-new-model-2/preview"))

    assert result["ok"] is True
    assert AssistantSettings.objects.get(pk=1).model == "my-new-model-2/preview"


def test_first_save_with_empty_key_box_keeps_the_env_key(actor: User, settings: Any) -> None:
    settings.ASSISTANT_API_KEY = ENV_KEY

    result = save_assistant_settings(actor, _values(api_key=""))

    assert result["ok"] is True
    assert AssistantSettings.objects.get(pk=1).api_key == ENV_KEY
