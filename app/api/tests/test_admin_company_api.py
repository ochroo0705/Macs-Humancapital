"""GET /api/v1/admin-company and POST /api/v1/admin-company, the company settings page of the admin panel. The rules
come from adminpanel.company; these tests pin the shapes, the rights (401, 403 "forbidden", 404 for a user who may not
view the settings, 403 for a view-only user's save), the refused saves (200, ok false, nothing written), the logo as a
multipart file (never echoed) and the no-store header of the form."""

import io
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from accounts import audit_context, roles
from accounts.models import SystemLogEntry, User
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Group, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from employees.models import CompanySettings
from PIL import Image

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
COMPANY = "/api/v1/admin-company"
NOT_LOGGED_IN = {"field_errors": {}, "form_errors": ["Нэвтрэх шаардлагатай."], "code": "not_authenticated"}
FORBIDDEN = {"field_errors": {}, "form_errors": ["Хандах эрх байхгүй."], "code": "forbidden"}
NOT_FOUND = {"field_errors": {}, "form_errors": ["Хуудас олдсонгүй"]}
LOGO_TOO_BIG = "Лого файлын хэмжээ 3 МБ-аас хэтэрсэн байна."


@pytest.fixture(autouse=True)
def _private_files(settings: Any, tmp_path: Path) -> Iterator[None]:
    settings.ORDER_FILES_ROOT = tmp_path
    yield
    audit_context.clear_context()


def _user(name: str, group: str | None = None, staff: bool = True, superuser: bool = False) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_staff=staff, is_superuser=superuser)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def superuser() -> User:
    return _user("company_api_super", superuser=True)


@pytest.fixture
def hr() -> User:
    return _user("company_api_hr", roles.HR)


def _values(**changes: Any) -> dict[str, Any]:
    """A complete, valid set of values for every field the page sends (the logo travels apart)."""
    values: dict[str, Any] = {
        "name": "Тест ХХК",
        "director_name": "Бат",
        "letterhead_lines": "",
        "letterhead_logo_place": "left",
        "letterhead_text_align": "left",
        "letterhead_logo_size": "medium",
        "letterhead_rule": True,
        "letterhead_every_page": False,
        "soon_days": "30",
        "selfform_base_url": "",
        "selfform_notice": "",
        "selfform_retention_days": "30",
        "selfform_default_hours": "72",
        "self_edit_approval_fields": [],
        "enforce_position_slots": True,
        "governed_sql_enabled": True,
        "report_corrections": True,
        "module_slots": True,
        "module_recruitment": True,
    }
    values.update({flag: True for flag in CompanySettings.ORDER_FLAGS.values()})
    values.update(changes)
    return values


KNOWN_MODULES = '{"module_slots": false}'


def _existing_row() -> dict[str, Any]:
    """A stored row with known values (name, soon_days, the modules text); returns its DB state for later checks."""
    CompanySettings.objects.create(pk=1, name="Анх ХХК", soon_days=30, modules=KNOWN_MODULES)
    return _snapshot()


def _snapshot() -> dict[str, Any]:
    return CompanySettings.objects.values().get(pk=1)


def _audit_counts() -> tuple[int, int]:
    return LogEntry.objects.count(), SystemLogEntry.objects.count()


def _image(fmt: str = "PNG", size: tuple[int, int] = (4, 4)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, fmt)
    return buffer.getvalue()


def _post(client: Client, values: Any, logo: bytes | None = None, **extra: Any) -> Any:
    """The multipart POST the React page sends: values_json as text, the logo as a file part when there is one."""
    data: dict[str, Any] = {"values_json": values if isinstance(values, str) else json.dumps(values), **extra}
    if logo is not None:
        data["logo"] = SimpleUploadedFile("logo.png", logo, content_type="application/octet-stream")
    return client.post(COMPANY, data)


def test_get_requires_login_401() -> None:
    response = Client().get(COMPANY)
    assert response.status_code == 401
    assert response.json() == NOT_LOGGED_IN


def test_non_staff_403_code_forbidden() -> None:
    before = _existing_row()
    outsider = _user("company_api_outsider", roles.ADMIN, staff=False)
    client = _client(outsider)
    response = client.get(COMPANY)
    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    audit_before = _audit_counts()
    response = _post(client, _values(name="Өөр нэр", soon_days="45"))
    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    assert _snapshot() == before  # every field and the modules text, not only the count
    assert _audit_counts() == audit_before


def test_get_returns_sections_and_no_store(superuser: User) -> None:
    response = _client(superuser).get(COMPANY)
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    body = response.json()
    assert body["is_new"] is True
    assert body["can_change"] is True
    assert body["has_logo"] is False
    assert len(body["sections"]) > 0
    assert len(body["modules"]) > 0
    assert CompanySettings.objects.count() == 0  # a GET never creates the row


def test_post_saves_and_returns_ok(superuser: User) -> None:
    response = _post(_client(superuser), _values(name="Шинэ ХХК", soon_days="45"))
    assert response.status_code == 200
    assert response.json() == {"ok": True, "form_errors": [], "field_errors": {}}
    row = CompanySettings.objects.get()
    assert row.pk == 1
    assert row.soon_days == 45


def test_post_refused_returns_200_ok_false_and_writes_nothing(superuser: User) -> None:
    response = _post(_client(superuser), _values(soon_days="0"))
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert "soon_days" in body["field_errors"]
    assert CompanySettings.objects.count() == 0


def test_refused_save_on_existing_row_changes_nothing(superuser: User) -> None:
    before = _existing_row()
    client = _client(superuser)  # sign in first: the login writes its own audit line
    audit_before = _audit_counts()
    response = _post(client, _values(name="Өөр нэр", soon_days="0", module_slots=False))
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert "soon_days" in body["field_errors"]
    assert _snapshot() == before  # the row, its modules text: unchanged
    assert _audit_counts() == audit_before  # no LogEntry and no SystemLogEntry for a refused save


def test_post_bad_values_json_422(superuser: User) -> None:
    client = _client(superuser)
    for bad in ("not json", "[1, 2]", json.dumps({"name": 5})):
        response = _post(client, bad)
        assert response.status_code == 422, bad
        assert response.json()["code"] == "bad_request"
    assert CompanySettings.objects.count() == 0


def test_post_with_logo_multipart(superuser: User) -> None:
    client = _client(superuser)
    response = _post(client, _values(), logo=_image("PNG"))
    assert response.status_code == 200
    assert response.json()["ok"] is True
    body = _client(superuser).get(COMPANY).json()
    assert body["has_logo"] is True
    assert body["logo_name"] != ""
    text = json.dumps(body)
    assert '"url":' not in text  # no key named url (the help texts may contain the word)
    assert "/private/" not in text


def test_post_logo_clear_form_field(superuser: User) -> None:
    client = _client(superuser)
    assert _post(client, _values(), logo=_image("PNG")).json()["ok"] is True
    response = _post(client, _values(), logo_clear="true")
    assert response.json()["ok"] is True
    assert client.get(COMPANY).json()["has_logo"] is False


def test_logo_over_3mb_refused_with_field_error(superuser: User) -> None:
    """Refused before the file is read: the answer is a field error on letterhead_logo, nothing is written."""
    response = _post(_client(superuser), _values(), logo=b"x" * (3 * 1024 * 1024 + 1))
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["field_errors"] == {"letterhead_logo": [LOGO_TOO_BIG]}
    assert CompanySettings.objects.count() == 0


def test_view_only_user_post_403() -> None:
    before = _existing_row()
    viewer = _user("company_api_viewer")
    viewer.user_permissions.add(
        Permission.objects.get(content_type__app_label="employees", codename="view_companysettings")
    )
    viewer = User.objects.get(pk=viewer.pk)  # fresh permission cache
    client = _client(viewer)
    response = client.get(COMPANY)
    assert response.status_code == 200
    assert response.json()["can_change"] is False
    audit_before = _audit_counts()
    response = _post(client, _values(name="Өөр нэр", soon_days="45"))
    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    assert _snapshot() == before  # every field and the modules text, not only the count
    assert _audit_counts() == audit_before


def test_hr_user_get_404(hr: User) -> None:
    response = _client(hr).get(COMPANY)
    assert response.status_code == 404
    assert response.json() == NOT_FOUND
