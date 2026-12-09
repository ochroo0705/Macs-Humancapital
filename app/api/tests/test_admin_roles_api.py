"""GET /api/v1/admin-roles, GET /api/v1/admin-roles/form, and the writes (POST add, POST edit, POST delete) of the role
editor. The rules come from adminpanel.roles; these tests pin the shapes, the rights (403 "forbidden", 404 for a role
group the user may not see) and the refused saves (200, ok false). The no-store header of the form is checked here."""

from typing import Any

import pytest
from accounts import roles
from accounts.models import User
from checklists.models import ChecklistKind, ChecklistTemplate, ChecklistTemplateTask
from django.contrib.auth.models import Group, Permission
from django.test import Client

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
ROLES = "/api/v1/admin-roles"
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


def _post(client: Client, path: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(path, body or {}, content_type="application/json")


@pytest.fixture
def admin() -> User:
    # The role groups' own admin (Django's GroupAdmin) is open to superusers; the Admin role holds no group rights.
    return _user("admin_roles_api_admin", superuser=True)


@pytest.fixture
def hr() -> User:
    return _user("admin_roles_api_hr", roles.HR)


def _builtin_pk(name: str) -> int:
    return Group.objects.get_or_create(name=name)[0].pk


def test_anonymous_is_401() -> None:
    response = Client().get(ROLES)
    assert response.status_code == 401
    assert response.json() == NOT_LOGGED_IN


def test_non_staff_is_403_on_every_route() -> None:
    outsider = _client(_user("admin_roles_api_outsider", roles.ADMIN, staff=False))
    group_pk = _builtin_pk(roles.HR)
    checks = [
        outsider.get(ROLES),
        outsider.get(f"{ROLES}/form"),
        _post(outsider, ROLES, {"name": "Шинэ", "permission_ids": []}),
        _post(outsider, f"{ROLES}/{group_pk}", {"name": roles.HR, "permission_ids": []}),
        _post(outsider, f"{ROLES}/{group_pk}/delete"),
    ]
    for response in checks:
        assert response.status_code == 403
        assert response.json() == FORBIDDEN


def test_hr_without_group_rights_gets_404_on_list_and_form(hr: User) -> None:
    client = _client(hr)
    listed = client.get(ROLES)
    assert listed.status_code == 404
    assert listed.json() == NOT_FOUND
    form = client.get(f"{ROLES}/form")
    assert form.status_code == 404
    assert form.json() == NOT_FOUND


def test_roles_list_shape_and_cards(admin: User) -> None:
    member = _user("admin_roles_api_member", "Тест эрх")
    body = _client(admin).get(ROLES).json()

    assert set(body) == {"rows", "can_add"}
    assert body["can_add"] is True
    row = next(item for item in body["rows"] if item["name"] == "Тест эрх")
    assert set(row) == {"id", "name", "label", "permission_count", "user_count", "builtin"}
    assert row["user_count"] == 1
    assert row["builtin"] is False
    assert member.groups.filter(name="Тест эрх").exists()

    builtin = next(item for item in body["rows"] if item["name"] == roles.ADMIN)
    assert builtin["builtin"] is True
    assert builtin["label"] == roles.ROLE_LABELS[roles.ADMIN]

    form = _client(admin).get(f"{ROLES}/form").json()
    assert form["is_new"] is True
    assert form["id"] is None
    assert form["cards"]
    assert set(form["cards"][0]) == {"label", "items"}
    assert set(form["cards"][0]["items"][0]) == {"id", "label", "help"}


def test_form_has_no_store_header(admin: User) -> None:
    client = _client(admin)
    add_form = client.get(f"{ROLES}/form")
    assert add_form.status_code == 200
    assert add_form["Cache-Control"] == "no-store"

    edit_form = client.get(f"{ROLES}/form", {"pk": str(_builtin_pk(roles.HR))})
    assert edit_form.status_code == 200
    assert edit_form["Cache-Control"] == "no-store"
    assert edit_form.json()["is_new"] is False


def test_role_add_then_edit_saves(admin: User) -> None:
    client = _client(admin)
    cards = client.get(f"{ROLES}/form").json()["cards"]
    first_permission = cards[0]["items"][0]["id"]

    added = _post(client, ROLES, {"name": "  Шинэ эрх  ", "permission_ids": [first_permission]})
    assert added.status_code == 200
    added_body = added.json()
    assert added_body["ok"] is True
    assert added_body["form_errors"] == []
    assert added_body["field_errors"] == {}
    pk = added_body["id"]
    assert Group.objects.get(pk=pk).name == "Шинэ эрх"
    assert list(Group.objects.get(pk=pk).permissions.values_list("pk", flat=True)) == [first_permission]

    edited = _post(client, f"{ROLES}/{pk}", {"name": "Шинэ эрх", "permission_ids": []})
    assert edited.status_code == 200
    assert edited.json() == {"ok": True, "id": pk, "form_errors": [], "field_errors": {}}
    assert Group.objects.get(pk=pk).permissions.count() == 0


def test_role_save_and_delete_blocked_when_users(admin: User) -> None:
    group = Group.objects.create(name="Устгах эрх")
    holder = _user("admin_roles_api_holder")
    holder.groups.add(group)
    client = _client(admin)

    saved = _post(client, f"{ROLES}/{group.pk}", {"name": "Устгах эрх 2", "permission_ids": []})
    assert saved.status_code == 200
    assert saved.json()["ok"] is True

    blocked = _post(client, f"{ROLES}/{group.pk}/delete")
    assert blocked.status_code == 403
    assert blocked.json() == FORBIDDEN
    assert Group.objects.filter(pk=group.pk).exists()

    holder.groups.remove(group)
    deleted = _post(client, f"{ROLES}/{group.pk}/delete")
    assert deleted.status_code == 200
    assert deleted.json() == {"ok": True}
    assert not Group.objects.filter(pk=group.pk).exists()


def test_role_delete_blocked_when_checklist_task_owns_it(admin: User) -> None:
    group = Group.objects.create(name="Жагсаалтын эрх")
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="API загвар")
    ChecklistTemplateTask.objects.create(template=template, title="API даалгавар", group=group)
    client = _client(admin)

    blocked = _post(client, f"{ROLES}/{group.pk}/delete")
    assert blocked.status_code == 403
    assert blocked.json() == FORBIDDEN
    assert Group.objects.filter(pk=group.pk).exists()


def test_role_builtin_rename_ok_false(admin: User) -> None:
    pk = _builtin_pk(roles.HR)
    response = _post(_client(admin), f"{ROLES}/{pk}", {"name": "Өөр нэр", "permission_ids": []})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["id"] is None
    assert "name" in body["field_errors"]
    assert Group.objects.get(pk=pk).name == roles.HR


def test_edit_unknown_pk_404(admin: User) -> None:
    response = _post(_client(admin), f"{ROLES}/999999", {"name": "Тест", "permission_ids": []})
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_view_only_user_post_is_403() -> None:
    viewer = _user("admin_roles_api_viewer")
    viewer.user_permissions.add(Permission.objects.get(codename="view_group"))
    viewer = User.objects.get(pk=viewer.pk)
    pk = _builtin_pk(roles.HR)
    response = _post(_client(viewer), f"{ROLES}/{pk}", {"name": roles.HR, "permission_ids": []})
    assert response.status_code == 403
    assert response.json() == FORBIDDEN
