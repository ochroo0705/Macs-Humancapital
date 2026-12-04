"""The assistant pages of the admin panel under /api/v1/admin-assistant: the settings (GET, POST, the connection test)
and the correction form (GET examples/form, POST examples/save). The rules come from adminpanel.assistant_settings and
adminpanel.help_example; these tests pin the rights (401, 403 "forbidden" for a non-staff user, 404 for a user who may
not view), the no-store header, and that the API key never appears in any answer."""

import json
from typing import Any

import pytest
from accounts.models import User
from assistant.models import AssistantSettings, HelpExample
from django.contrib.auth.models import Group, Permission
from django.test import Client

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
ASSISTANT = "/api/v1/admin-assistant"
SECRET = "SECRET-TEST-KEY-7731"  # noqa: S105
NOT_LOGGED_IN = {"field_errors": {}, "form_errors": ["Нэвтрэх шаардлагатай."], "code": "not_authenticated"}
FORBIDDEN = {"field_errors": {}, "form_errors": ["Хандах эрх байхгүй."], "code": "forbidden"}
NOT_FOUND = {"field_errors": {}, "form_errors": ["Хуудас олдсонгүй"]}


def _user(name: str, group: str | None = None, staff: bool = True, superuser: bool = False) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_staff=staff, is_superuser=superuser)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _post(client: Client, path: str, body: dict[str, Any]) -> Any:
    return client.post(path, data=json.dumps(body), content_type="application/json")


@pytest.fixture
def superuser() -> User:
    return _user("assistant_api_super", superuser=True)


@pytest.fixture
def stored_key() -> AssistantSettings:
    return AssistantSettings.objects.create(pk=1, provider="", api_key=SECRET, model="", timeout=30)


def test_settings_requires_login_401() -> None:
    response = Client().get(f"{ASSISTANT}/settings")
    assert response.status_code == 401
    assert response.json() == NOT_LOGGED_IN


def test_non_staff_403_on_every_route() -> None:
    outsider = _user("assistant_api_outsider", superuser=True, staff=False)
    client = _client(outsider)
    assert client.get(f"{ASSISTANT}/settings").json() == FORBIDDEN
    assert _post(client, f"{ASSISTANT}/settings", {"values": {}}).json() == FORBIDDEN
    assert _post(client, f"{ASSISTANT}/settings/test", {"values": {}}).json() == FORBIDDEN
    assert client.get(f"{ASSISTANT}/examples/form").json() == FORBIDDEN
    assert _post(client, f"{ASSISTANT}/examples/save", {"pk": None, "values": {}}).json() == FORBIDDEN


def test_settings_hidden_from_plain_staff_404() -> None:
    plain_staff = _user("assistant_api_plain")
    response = _client(plain_staff).get(f"{ASSISTANT}/settings")
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_settings_response_has_no_key_and_no_store(superuser: User, stored_key: AssistantSettings) -> None:
    response = _client(superuser).get(f"{ASSISTANT}/settings")
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    assert response.json()["has_key"] is True
    assert SECRET not in response.content.decode()


def test_settings_save_and_test_never_echo_key(superuser: User, stored_key: AssistantSettings) -> None:
    client = _client(superuser)
    values = {"provider": "", "api_key": "", "model": "", "timeout": "30"}
    response = _post(client, f"{ASSISTANT}/settings", {"values": values})
    assert response.status_code == 200
    assert SECRET not in response.content.decode()
    response = _post(client, f"{ASSISTANT}/settings/test", {"values": values})
    assert response.status_code == 200
    assert SECRET not in response.content.decode()
    assert response["Cache-Control"] == "no-store"


def test_examples_form_and_save_round_trip(superuser: User) -> None:
    client = _client(superuser)
    response = client.get(f"{ASSISTANT}/examples/form")
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    assert response.json()["is_new"] is True
    values = {"question": "Тест асуулт", "entry": "", "expected": "", "kind": "example", "active": True, "source": ""}
    response = _post(client, f"{ASSISTANT}/examples/save", {"pk": None, "values": values})
    assert response.status_code == 200
    assert {"ok", "id", "form_errors", "field_errors", "warning"} <= set(response.json())


def test_examples_form_edit_of_unknown_row_404(superuser: User) -> None:
    response = _client(superuser).get(f"{ASSISTANT}/examples/form", {"pk": 999999})
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_examples_form_with_bad_source_is_ignored(superuser: User) -> None:
    row = HelpExample.objects.create(question="Тест", entry="", kind="example", active=True)
    response = _client(superuser).get(f"{ASSISTANT}/examples/form", {"pk": row.pk, "source": "abc"})
    assert response.status_code == 200


def test_view_only_user_save_and_test_403_and_nothing_written(stored_key: AssistantSettings) -> None:
    viewer = _user("assistant_api_viewer")
    viewer.user_permissions.add(
        Permission.objects.get(content_type__app_label="assistant", codename="view_assistantsettings")
    )
    viewer = User.objects.get(pk=viewer.pk)  # fresh permission cache
    client = _client(viewer)
    before = AssistantSettings.objects.get(pk=1).model
    values = {"provider": "", "api_key": "", "model": "changed-model", "timeout": "30"}
    response = _post(client, f"{ASSISTANT}/settings", {"values": values})
    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    response = _post(client, f"{ASSISTANT}/settings/test", {"values": values})
    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    assert AssistantSettings.objects.get(pk=1).model == before
