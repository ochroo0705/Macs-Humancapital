"""GET /api/v1/admin-reference/{kind}, and the writes (POST add, POST edit, POST delete) of the reference lists
(departments, positions). The rules come from adminpanel.reference; these tests pin the shapes, the rights (403
"forbidden" for a non-staff user, 404 for a model the user may not view, 403 for a view-only user on a write), the
unknown kind (404) and the refused saves (200, ok false, nothing written)."""

from typing import Any

import pytest
from accounts.models import User
from django.contrib.auth.models import Permission
from django.test import Client
from employees.models import Department, DepartmentExt, Position, PositionExt
from employees.services import macs_writes
from macs.models import Employee

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
REFERENCE = "/api/v1/admin-reference"
NOT_LOGGED_IN = {"field_errors": {}, "form_errors": ["Нэвтрэх шаардлагатай."], "code": "not_authenticated"}
FORBIDDEN = {"field_errors": {}, "form_errors": ["Хандах эрх байхгүй."], "code": "forbidden"}
NOT_FOUND = {"field_errors": {}, "form_errors": ["Хуудас олдсонгүй"]}
MODEL = {"departments": Department, "positions": Position}
EXT = {"departments": DepartmentExt, "positions": PositionExt}


def _user(name: str, codenames: list[str] | None = None, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_staff=staff)
    for codename in codenames or []:
        user.user_permissions.add(Permission.objects.get(content_type__app_label="macs", codename=codename))
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _all_rights(kind: str) -> list[str]:
    name = MODEL[kind]._meta.model_name
    return [f"{verb}_{name}" for verb in ("view", "add", "change", "delete")]


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _post(client: Client, path: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(path, body or {}, content_type="application/json")


def _entry(kind: str, name: str) -> Any:
    if kind == "departments":
        return macs_writes.save_department(name)
    return macs_writes.save_position(name)


@pytest.fixture
def manager() -> User:
    return _user("admin_reference_api_manager", _all_rights("departments") + _all_rights("positions"))


def test_anonymous_is_401() -> None:
    response = Client().get(f"{REFERENCE}/departments")
    assert response.status_code == 401
    assert response.json() == NOT_LOGGED_IN


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_non_staff_403_forbidden(kind: str) -> None:
    row = _entry(kind, "Гадна")
    outsider = _client(_user("admin_reference_api_outsider", _all_rights(kind), staff=False))
    checks = [
        outsider.get(f"{REFERENCE}/{kind}"),
        _post(outsider, f"{REFERENCE}/{kind}", {"name": "Шинэ", "active": True}),
        _post(outsider, f"{REFERENCE}/{kind}/{row.pk}", {"name": "Шинэ", "active": True}),
        _post(outsider, f"{REFERENCE}/{kind}/{row.pk}/delete"),
    ]
    for response in checks:
        assert response.status_code == 403
        assert response.json() == FORBIDDEN
    assert MODEL[kind].objects.filter(pk=row.pk).exists()


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_no_model_right_gets_404(kind: str) -> None:
    """A staff user without any right on the model cannot see the list: 404, the screen is hidden."""
    nobody = _client(_user("admin_reference_api_nobody"))
    listed = nobody.get(f"{REFERENCE}/{kind}")
    assert listed.status_code == 404
    assert listed.json() == NOT_FOUND
    added = _post(nobody, f"{REFERENCE}/{kind}", {"name": "Шинэ", "active": True})
    assert added.status_code == 404
    assert added.json() == NOT_FOUND


def test_bad_kind_404(manager: User) -> None:
    client = _client(manager)
    listed = client.get(f"{REFERENCE}/rooms")
    assert listed.status_code == 404
    assert listed.json() == NOT_FOUND
    added = _post(client, f"{REFERENCE}/rooms", {"name": "Шинэ", "active": True})
    assert added.status_code == 404
    assert added.json() == NOT_FOUND


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_get_list_shape_and_rights(kind: str, manager: User) -> None:
    row = _entry(kind, "Жагсаалтын мөр")
    EXT[kind].objects.filter(pk=row.pk).update(active=True)
    body = _client(manager).get(f"{REFERENCE}/{kind}", {"q": "жагсаалт"}).json()
    assert set(body) == {"rows", "can_add", "can_change", "can_delete"}
    assert body["can_add"] is True
    assert body["can_change"] is True
    assert body["can_delete"] is True
    assert body["rows"] == [{"id": row.pk, "name": "Жагсаалтын мөр", "active": True, "used": False}]


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_post_add_returns_ok_and_id(kind: str, manager: User) -> None:
    response = _post(_client(manager), f"{REFERENCE}/{kind}", {"name": "Шинэ мөр", "active": True})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert isinstance(body["id"], int)
    assert body["form_errors"] == []
    assert body["field_errors"] == {}
    assert MODEL[kind].objects.get(pk=body["id"]).name == "Шинэ мөр"
    assert EXT[kind].objects.get(**{MODEL[kind]._meta.model_name: body["id"]}).active is True


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_post_refused_200_ok_false_writes_nothing(kind: str, manager: User) -> None:
    row = _entry(kind, "Анхны нэр")
    response = _post(_client(manager), f"{REFERENCE}/{kind}/{row.pk}", {"name": "", "active": False})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["id"] is None
    assert "name" in body["field_errors"]
    row.refresh_from_db()
    assert row.name == "Анхны нэр"


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_post_edit_wrong_pk_404(kind: str, manager: User) -> None:
    response = _post(_client(manager), f"{REFERENCE}/{kind}/999999", {"name": "Тест", "active": True})
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_view_only_post_403(kind: str) -> None:
    row = _entry(kind, "Харах зөвшөөрөл")
    viewer = _client(_user("admin_reference_api_viewer", [f"view_{MODEL[kind]._meta.model_name}"]))
    listed = viewer.get(f"{REFERENCE}/{kind}")
    assert listed.status_code == 200
    body = listed.json()
    assert body["can_add"] is False
    assert body["can_change"] is False
    assert body["can_delete"] is False
    added = _post(viewer, f"{REFERENCE}/{kind}", {"name": "Шинэ", "active": True})
    assert added.status_code == 403
    assert added.json() == FORBIDDEN
    edited = _post(viewer, f"{REFERENCE}/{kind}/{row.pk}", {"name": "Өөр", "active": True})
    assert edited.status_code == 403
    assert edited.json() == FORBIDDEN
    deleted = _post(viewer, f"{REFERENCE}/{kind}/{row.pk}/delete")
    assert deleted.status_code == 403
    assert deleted.json() == FORBIDDEN
    assert MODEL[kind].objects.filter(pk=row.pk).exists()


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_delete_ok_and_in_use_refusal(kind: str, manager: User) -> None:
    client = _client(manager)
    free = _entry(kind, "Ашиглаагүй")
    deleted = _post(client, f"{REFERENCE}/{kind}/{free.pk}/delete")
    assert deleted.status_code == 200
    assert deleted.json() == {"ok": True, "form_errors": []}
    assert not MODEL[kind].objects.filter(pk=free.pk).exists()

    used = _entry(kind, "Ашиглагдсан")
    Employee.objects.create(given_name="Холбоос", **{MODEL[kind]._meta.model_name: used})
    refused = _post(client, f"{REFERENCE}/{kind}/{used.pk}/delete")
    assert refused.status_code == 200
    body = refused.json()
    assert body["ok"] is False
    assert len(body["form_errors"]) == 1
    assert MODEL[kind].objects.filter(pk=used.pk).exists()
