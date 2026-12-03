"""GET /api/v1/admin-users, GET /api/v1/admin-users/form, and the writes (POST add, POST edit, POST password reset, POST
delete) of the users editor. The rules come from adminpanel.users; these tests pin the shapes, the rights (403
"forbidden", 404 for a user the signed-in user may not see), the refused saves (200, ok false), and the no-store header
of every answer that carries or shows a form. The temporary password is checked to appear only in the body of the add
and reset answers."""

from typing import Any

import pytest
from accounts import roles
from accounts.models import User
from django.contrib.auth.models import Group, Permission
from django.test import Client

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
USERS = "/api/v1/admin-users"
NOT_LOGGED_IN = {"field_errors": {}, "form_errors": ["Нэвтрэх шаардлагатай."], "code": "not_authenticated"}
FORBIDDEN = {"field_errors": {}, "form_errors": ["Хандах эрх байхгүй."], "code": "forbidden"}
NOT_FOUND = {"field_errors": {}, "form_errors": ["Хуудас олдсонгүй"]}
SELF_MESSAGE = "Өөрийн эрхийг өөрчилж болохгүй."
ESCALATION_MESSAGE = "Зөвхөн супер админ энэ эрхийг өөрчилж эсвэл олгож чадна."
SCOPE = {
    "limited": False,
    "branch_ids": [],
    "department_ids": [],
    "include_sub_departments": True,
    "own_team": False,
}


def _user(name: str, group: str | None = None, staff: bool = True, superuser: bool = False) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_staff=staff, is_superuser=superuser)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _editor(name: str, *codenames: str) -> User:
    """A staff user (not a superuser) holding the given default User permissions."""
    user = _user(name)
    for code in codenames:
        user.user_permissions.add(Permission.objects.get(content_type__app_label="accounts", codename=code))
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _post(client: Client, path: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(path, body or {}, content_type="application/json")


def _body(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "username": "api_new_hire",
        "first_name": "Бат",
        "last_name": "Дорж",
        "email": "",
        "is_active": True,
        "is_staff": False,
        "is_superuser": False,
        "group_ids": [],
        "permission_ids": [],
        "scope": dict(SCOPE),
    }
    base.update(overrides)
    return base


@pytest.fixture
def admin() -> User:
    return _user("admin_users_api_admin", superuser=True)


@pytest.fixture
def hr() -> User:
    return _user("admin_users_api_hr", roles.HR)


def test_anonymous_is_401() -> None:
    response = Client().get(USERS)
    assert response.status_code == 401
    assert response.json() == NOT_LOGGED_IN


def test_non_staff_is_403_on_every_route() -> None:
    outsider = _client(_user("admin_users_api_outsider", superuser=True, staff=False))
    target = _user("admin_users_api_outsider_target")
    checks = [
        outsider.get(USERS),
        outsider.get(f"{USERS}/form"),
        _post(outsider, USERS, _body()),
        _post(outsider, f"{USERS}/{target.pk}", _body(username=target.username)),
        _post(outsider, f"{USERS}/{target.pk}/password"),
        _post(outsider, f"{USERS}/{target.pk}/delete"),
    ]
    for response in checks:
        assert response.status_code == 403
        assert response.json() == FORBIDDEN


def test_hr_without_user_rights_gets_404_on_list_and_form(hr: User) -> None:
    client = _client(hr)
    listed = client.get(USERS)
    assert listed.status_code == 404
    assert listed.json() == NOT_FOUND
    form = client.get(f"{USERS}/form")
    assert form.status_code == 404
    assert form.json() == NOT_FOUND


def test_users_list_shape(admin: User) -> None:
    _user("admin_users_api_listed", roles.HR)
    client = _client(admin)
    body = client.get(USERS).json()

    assert set(body) == {"rows", "page", "pages", "total", "q", "can_add"}
    assert body["can_add"] is True
    assert body["page"] == 1
    row = next(item for item in body["rows"] if item["username"] == "admin_users_api_listed")
    assert set(row) == {"id", "username", "name", "roles", "is_active", "last_login"}
    assert roles.ROLE_LABELS[roles.HR] in row["roles"]  # the Employee role is given by default as well

    searched = client.get(USERS, {"q": "  listed  "}).json()
    assert searched["q"] == "listed"
    assert [item["username"] for item in searched["rows"]] == ["admin_users_api_listed"]


def test_add_user_returns_password_once_and_no_store_header(admin: User) -> None:
    client = _client(admin)
    added = _post(client, USERS, _body())
    assert added.status_code == 200
    assert added["Cache-Control"] == "no-store"
    body = added.json()
    assert body["ok"] is True
    assert body["id"] is not None
    assert body["form_errors"] == []
    assert body["field_errors"] == {}
    assert isinstance(body["temp_password"], str)
    assert body["temp_password"]

    created = User.objects.get(pk=body["id"])
    assert created.check_password(body["temp_password"])

    again = client.get(f"{USERS}/form", {"pk": str(body["id"])})
    assert again.status_code == 200
    assert "temp_password" not in again.json()
    assert body["temp_password"] not in again.content.decode("utf-8")


def test_form_get_has_no_temp_password_and_no_store(admin: User) -> None:
    target = _user("admin_users_api_form_target")
    client = _client(admin)

    add_form = client.get(f"{USERS}/form")
    assert add_form.status_code == 200
    assert add_form["Cache-Control"] == "no-store"
    assert add_form.json()["is_new"] is True
    assert "temp_password" not in add_form.json()

    edit_form = client.get(f"{USERS}/form", {"pk": str(target.pk)})
    assert edit_form.status_code == 200
    assert edit_form["Cache-Control"] == "no-store"
    body = edit_form.json()
    assert body["is_new"] is False
    assert body["id"] == target.pk
    assert "temp_password" not in body
    assert set(body["scope"]) == {"limited", "branch_ids", "department_ids", "include_sub_departments", "own_team"}


def test_save_invalid_username_ok_false_status_200(admin: User) -> None:
    response = _post(_client(admin), USERS, _body(username="bad name!"))
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["id"] is None
    assert "username" in body["field_errors"]
    assert body["temp_password"] is None
    assert not User.objects.filter(username="bad name!").exists()


def test_edit_unknown_pk_404(admin: User) -> None:
    response = _post(_client(admin), f"{USERS}/999999", _body())
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_reset_password_route(admin: User) -> None:
    target = _user("admin_users_api_reset_target")
    response = _post(_client(admin), f"{USERS}/{target.pk}/password")
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    body = response.json()
    assert body["ok"] is True
    assert body["username"] == target.username
    temp_password = body["temp_password"]
    assert temp_password

    # The password is in the body only: no header and no URL carries it.
    assert all(temp_password not in value for value in response.headers.values())
    assert temp_password not in response.request["PATH_INFO"]
    assert User.objects.get(pk=target.pk).check_password(temp_password)


def test_delete_last_admin_403() -> None:
    solo = _user("admin_users_api_solo_admin", superuser=True)
    deleter = _editor("admin_users_api_deleter", "delete_user", "view_user")
    response = _post(_client(deleter), f"{USERS}/{solo.pk}/delete")
    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    assert User.objects.filter(pk=solo.pk).exists()


def test_self_edit_flag_refused_is_ok_false_with_form_error() -> None:
    me = _user("admin_users_api_self", superuser=True)
    _user("admin_users_api_second_admin", superuser=True)  # two admins: me is not the last one
    response = _post(_client(me), f"{USERS}/{me.pk}", _body(username=me.username, is_staff=False, is_superuser=True))
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["id"] is None
    assert body["form_errors"] == [SELF_MESSAGE]
    assert User.objects.get(pk=me.pk).is_staff is True


def test_non_superuser_escalation_is_ok_false_with_field_error() -> None:
    editor = _editor("admin_users_api_plain_editor", "change_user", "view_user")
    target = _user("admin_users_api_escalation_target")
    response = _post(_client(editor), f"{USERS}/{target.pk}", _body(username=target.username, is_superuser=True))
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["field_errors"]["is_superuser"] == [ESCALATION_MESSAGE]
    assert User.objects.get(pk=target.pk).is_superuser is False
