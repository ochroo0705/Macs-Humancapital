import secrets
from datetime import date

import pytest
from accounts import modules
from accounts.models import User
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import Client
from employees.models import CompanySettings, EmployeeExt
from leave.tests.conftest import make_employee

from api.meta import API_VERSION

pytestmark = pytest.mark.django_db

PASSWORD = secrets.token_urlsafe(16)
SLOT_PERM = "employees.manage_position_slots"
AUDIT_PERM = "accounts.view_audit"


def _perm(app_label: str, codename: str) -> Permission:
    return Permission.objects.get(content_type__app_label=app_label, codename=codename)


@pytest.fixture(autouse=True)
def _fresh_module_cache() -> object:
    modules.clear_cache()
    yield
    modules.clear_cache()


@pytest.fixture
def user(db: None) -> User:
    user = User.objects.create_user("meta-user", password=PASSWORD, last_name="Бат", first_name="Эрдэнэ")
    user.user_permissions.add(_perm("accounts", "view_audit"), _perm("employees", "manage_position_slots"))
    return user


def test_meta_anonymous(client: Client) -> None:
    response = client.get("/api/v1/meta")

    assert response.status_code == 200
    body = response.json()
    assert body["user"] is None
    assert body["api_version"] == 1
    assert "csrf" in body
    assert body["backend_version"] == "dev"


def test_meta_reports_api_version(client: Client, user: User) -> None:
    anonymous = client.get("/api/v1/meta").json()
    assert anonymous["api_version"] == API_VERSION

    client.force_login(user)
    signed_in = client.get("/api/v1/meta").json()
    assert signed_in["api_version"] == API_VERSION


def test_meta_signed_in(client: Client, user: User) -> None:
    client.force_login(user)

    body = client.get("/api/v1/meta").json()

    assert body["user"]["username"] == "meta-user"
    assert body["user"]["first_name"] == "Эрдэнэ"
    assert body["user"]["full_name"] == "Бат Эрдэнэ"
    assert body["user"]["must_change_password"] is False
    assert AUDIT_PERM in body["user"]["perms"]
    assert body["user"]["perms"] == sorted(body["user"]["perms"])


def test_meta_module_off(client: Client, user: User) -> None:
    client.force_login(user)
    modules.set_state({"slots": False})

    body = client.get("/api/v1/meta").json()

    assert body["modules"]["slots"] is False
    assert body["modules"]["recruitment"] is True
    assert SLOT_PERM not in body["user"]["perms"]
    assert AUDIT_PERM in body["user"]["perms"]


def test_welcome_enabled_matches_setting(client: Client) -> None:
    body = client.get("/api/v1/meta").json()

    assert body["welcome_enabled"] == settings.PUBLIC_WELCOME


def test_meta_no_company_row(client: Client) -> None:
    assert not CompanySettings.objects.filter(pk=1).exists()

    body = client.get("/api/v1/meta").json()

    assert body["company"] == {"name": "", "logo_url": None}
    assert not CompanySettings.objects.filter(pk=1).exists()


def test_meta_reachable_when_forced(client: Client, user: User) -> None:
    user.must_change_password = True
    user.save(update_fields=["must_change_password"])
    client.force_login(user)

    response = client.get("/api/v1/meta")

    assert response.status_code == 200
    assert response.json()["user"]["must_change_password"] is True


def test_meta_own_record_flag(client: Client, user: User) -> None:
    client.force_login(user)
    assert client.get("/api/v1/meta").json()["user"]["own_record"] is False

    employee = make_employee(user, hired=date(2024, 3, 1), register_no="УБ99112299")
    EmployeeExt.objects.update_or_create(employee=employee, defaults={"user": user})

    assert client.get("/api/v1/meta").json()["user"]["own_record"] is True


def test_meta_landing_for_hr(client: Client) -> None:
    hr = User.objects.create_user("meta-hr", password=PASSWORD)
    hr.user_permissions.add(_perm("macs", "view_employees"))
    client.force_login(hr)

    assert client.get("/api/v1/meta").json()["user"]["landing"] == "/employees/today/"


def test_meta_landing_for_staff_with_own_record(client: Client) -> None:
    staff = User.objects.create_user("meta-staff", password=PASSWORD)
    employee = make_employee(staff, hired=date(2024, 3, 1), register_no="УБ99112298")
    EmployeeExt.objects.update_or_create(employee=employee, defaults={"user": staff})
    client.force_login(staff)

    assert client.get("/api/v1/meta").json()["user"]["landing"] == "/me/"


def test_assistant_enabled_only_for_a_signed_in_user_when_on(
    client: Client, user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    from assistant import providers

    monkeypatch.setattr(providers, "is_enabled", lambda: True)
    assert client.get("/api/v1/meta").json()["assistant_enabled"] is False  # anonymous
    client.force_login(user)
    assert client.get("/api/v1/meta").json()["assistant_enabled"] is True
    monkeypatch.setattr(providers, "is_enabled", lambda: False)
    assert client.get("/api/v1/meta").json()["assistant_enabled"] is False


def test_workspace_enabled_only_for_a_signed_in_user_passing_the_gate(
    client: Client, user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    from assistant import ws_views

    monkeypatch.setattr(ws_views, "can_use_workspace", lambda u: True)
    assert client.get("/api/v1/meta").json()["workspace_enabled"] is False  # anonymous
    client.force_login(user)
    assert client.get("/api/v1/meta").json()["workspace_enabled"] is True
    monkeypatch.setattr(ws_views, "can_use_workspace", lambda u: False)
    assert client.get("/api/v1/meta").json()["workspace_enabled"] is False
