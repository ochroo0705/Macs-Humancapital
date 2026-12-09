"""Roles service for the admin panel: list, load, save and delete of role groups. Rights come from the Group
ModelAdmin (adminpanel.rights). Built-in roles (accounts.roles.ROLE_LABELS) can be edited for permissions only."""

import pytest
from accounts import roles
from accounts.models import SystemLogEntry, User
from checklists.models import ChecklistKind, ChecklistTemplate, ChecklistTemplateTask
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.http import Http404
from django.test.utils import CaptureQueriesContext
from django.utils.translation import gettext

from adminpanel.models import ADDITION, CHANGE, DELETION, AdminAction
from adminpanel.rights import ESCALATION_MESSAGE
from adminpanel.roles import (
    CHECKLIST_OWNER_DELETE_MESSAGE,
    delete_role,
    list_roles,
    load_role,
    permission_cards,
    save_role,
)

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105


def _user(name: str, group: str | None = None, superuser: bool = False, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=staff)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture
def superuser() -> User:
    return _user("roles_super", superuser=True)


def _perm(app_label: str, codename: str) -> Permission:
    return Permission.objects.get(content_type__app_label=app_label, codename=codename)


def test_permission_cards_order_and_labels(superuser: User) -> None:
    cards = permission_cards()
    assert cards[0]["label"] == gettext("Switches")
    switch_labels = [item["label"] for item in cards[0]["items"]]
    assert switch_labels  # the switches card is not empty
    all_items = [item for card in cards for item in card["items"]]
    codenames = {Permission.objects.get(pk=item["id"]).codename for item in all_items}
    assert "view_salary" in codenames  # a custom switch shows
    assert not any(code.startswith("add_") for code in codenames)  # Django's default add_* do not
    assert len(cards) == len({card["label"] for card in cards})  # one card per module


def test_list_counts(superuser: User) -> None:
    group = Group.objects.create(name="Тест эрх подсчет")
    group.permissions.set([_perm("macs", "view_salary"), _perm("leave", "view_leave"), _perm("leave", "record_leave")])
    for index in range(2):
        member = _user(f"roles_member_{index}")
        member.groups.add(group)
    out = list_roles(superuser)
    row = next(r for r in out["rows"] if r["id"] == group.pk)
    assert row["user_count"] == 2
    assert row["permission_count"] == 3
    assert row["builtin"] is False
    hr = next(r for r in out["rows"] if r["name"] == roles.HR)
    assert hr["builtin"] is True
    assert hr["label"] == roles.ROLE_LABELS[roles.HR]
    assert out["can_add"] is True


def test_save_new_role_sets_exact_permissions(superuser: User) -> None:
    ids = [_perm("leave", "view_leave").pk, _perm("leave", "record_leave").pk]
    result = save_role(superuser, None, "  Шинэ эрх  ", ids)
    assert result["ok"] is True
    group = Group.objects.get(name="Шинэ эрх")
    assert set(group.permissions.values_list("pk", flat=True)) == set(ids)
    entry = AdminAction.objects.get(object_id=str(group.pk), user_id=superuser.pk)
    assert entry.action_flag == ADDITION


def test_duplicate_name_case_insensitive_refused(superuser: User) -> None:
    Group.objects.create(name="Давхардах")
    result = save_role(superuser, None, "давхардах", [])
    assert result["ok"] is False
    assert "name" in result["field_errors"]
    assert Group.objects.filter(name__iexact="давхардах").count() == 1


def test_builtin_role_rename_refused_but_permissions_saved_when_name_unchanged(superuser: User) -> None:
    hr = Group.objects.get_or_create(name=roles.HR)[0]
    renamed = save_role(superuser, hr.pk, "Өөр нэр", [])
    assert renamed["ok"] is False
    assert renamed["field_errors"]["name"] == ["Үндсэн эрхийн бүлгийн нэрийг өөрчилж болохгүй."]
    ids = [_perm("leave", "view_leave").pk]
    saved = save_role(superuser, hr.pk, roles.HR, ids)
    assert saved["ok"] is True
    assert set(hr.permissions.values_list("pk", flat=True)) == set(ids)


def test_unknown_permission_id_refused(superuser: User) -> None:
    session_perm = Permission.objects.get(content_type__app_label="sessions", codename="view_session")
    result = save_role(superuser, None, "Зөвшөөрөгдөөгүй", [session_perm.pk])
    assert result["ok"] is False
    assert "permission_ids" in result["field_errors"]
    assert not Group.objects.filter(name="Зөвшөөрөгдөөгүй").exists()


def test_delete_refused_with_users_and_for_builtin(superuser: User) -> None:
    group = Group.objects.create(name="Хэрэглэгчтэй эрх")
    member = _user("roles_member_delete")
    member.groups.add(group)
    with pytest.raises(PermissionDenied):
        delete_role(superuser, group.pk)
    hr = Group.objects.get_or_create(name=roles.HR)[0]
    with pytest.raises(PermissionDenied):
        delete_role(superuser, hr.pk)
    assert Group.objects.filter(pk=group.pk).exists()
    assert Group.objects.filter(pk=hr.pk).exists()


def test_delete_refused_when_role_owns_a_checklist_task(superuser: User) -> None:
    group = Group.objects.create(name="Даалгаврын эрх")
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Загвар")
    ChecklistTemplateTask.objects.create(template=template, title="Даалгавар", group=group)
    with pytest.raises(PermissionDenied) as refused:
        delete_role(superuser, group.pk)
    assert str(refused.value.args[0]) == CHECKLIST_OWNER_DELETE_MESSAGE
    assert Group.objects.filter(pk=group.pk).exists()
    assert not AdminAction.objects.filter(object_id=str(group.pk), action_flag=DELETION).exists()


def test_delete_unused_custom_role_ok_and_logged(superuser: User) -> None:
    group = Group.objects.create(name="Устгах эрх")
    group_pk = group.pk
    delete_role(superuser, group_pk)
    assert not Group.objects.filter(pk=group_pk).exists()
    assert AdminAction.objects.filter(object_id=str(group_pk), action_flag=DELETION, user_id=superuser.pk).exists()


def test_hr_user_cannot_see_roles_404() -> None:
    hr_user = _user("roles_hr_viewer", roles.HR)
    with pytest.raises(Http404):
        list_roles(hr_user)


def test_save_writes_system_log_line(superuser: User) -> None:
    group = Group.objects.create(name="Системийн бүртгэл эрх")
    ids = [_perm("leave", "view_leave").pk]
    scoped = SystemLogEntry.objects.filter(category="access", action="permissions_changed", target_label=group.name)
    before = scoped.count()
    result = save_role(superuser, group.pk, group.name, ids)
    assert result["ok"] is True
    assert scoped.count() > before
    assert AdminAction.objects.filter(object_id=str(group.pk), action_flag=CHANGE, user_id=superuser.pk).exists()


def test_list_query_count_fixed(superuser: User) -> None:
    for index in range(20):
        group = Group.objects.create(name=f"Тоо тоолох {index}")
        group.permissions.set([_perm("leave", "view_leave").pk])
    with CaptureQueriesContext(connection) as queries:
        out = list_roles(superuser)
    assert len(out["rows"]) >= 20
    assert len(queries.captured_queries) <= 5


def test_load_role_has_cards_and_ids(superuser: User) -> None:
    group = Group.objects.create(name="Ачаалах эрх")
    leave_view = _perm("leave", "view_leave")
    group.permissions.set([leave_view])
    out = load_role(superuser, group.pk)
    assert out["permission_ids"] == [leave_view.pk]
    assert out["is_new"] is False
    assert out["can_delete"] is True
    assert out["cards"] == permission_cards()
    new = load_role(superuser, None)
    assert new["is_new"] is True
    assert new["id"] is None


def test_save_keeps_hidden_permissions(superuser: User) -> None:
    session_perm = _perm("sessions", "view_session")  # hidden: internal app
    add_group_perm = _perm("auth", "add_group")  # hidden: Django's default add_* perm
    view_leave = _perm("leave", "view_leave")
    record_leave = _perm("leave", "record_leave")
    group = Group.objects.create(name="Нуун эрх хадгалах")
    group.permissions.set([session_perm, add_group_perm, view_leave])
    result = save_role(superuser, group.pk, group.name, [record_leave.pk])
    assert result["ok"] is True
    kept = set(group.permissions.values_list("pk", flat=True))
    assert kept == {session_perm.pk, add_group_perm.pk, record_leave.pk}  # card perm follows the ticks


def test_load_role_hides_hidden_permission_ids(superuser: User) -> None:
    view_leave = _perm("leave", "view_leave")
    group = Group.objects.create(name="Нуун эрх харуулах")
    group.permissions.set([_perm("sessions", "view_session"), view_leave])
    out = load_role(superuser, group.pk)
    assert out["permission_ids"] == [view_leave.pk]


def _role_editor(name: str, *extra: Permission) -> User:
    """A staff user who is not a superuser: may view and change role groups, and holds the given extra permissions."""
    user = User.objects.create_user(name, password=PASSWORD, is_staff=True)
    for perm in (_perm("auth", "view_group"), _perm("auth", "change_group"), *extra):
        user.user_permissions.add(perm)
    return User.objects.get(pk=user.pk)


def test_non_superuser_cannot_add_permission_it_lacks() -> None:
    editor = _role_editor("role_editor_a")
    group = Group.objects.create(name="Шинэ роль А")
    out = save_role(editor, group.pk, group.name, [_perm("macs", "view_salary").pk])
    assert out["ok"] is False
    assert out["field_errors"]["permission_ids"] == [ESCALATION_MESSAGE]
    assert not group.permissions.exists()


def test_non_superuser_cannot_remove_permission_it_lacks() -> None:
    perm = _perm("macs", "view_salary")
    group = Group.objects.create(name="Шинэ роль В")
    group.permissions.add(perm)
    editor = _role_editor("role_editor_b")
    out = save_role(editor, group.pk, group.name, [])
    assert out["ok"] is False
    assert out["field_errors"]["permission_ids"] == [ESCALATION_MESSAGE]
    assert group.permissions.filter(pk=perm.pk).exists()


def test_non_superuser_can_add_permission_it_holds() -> None:
    held = _perm("macs", "view_salary")
    editor = _role_editor("role_editor_c", held)
    group = Group.objects.create(name="Шинэ роль С")
    out = save_role(editor, group.pk, group.name, [held.pk])
    assert out["ok"] is True
    assert list(group.permissions.values_list("pk", flat=True)) == [held.pk]


def test_superuser_can_add_any_permission(superuser: User) -> None:
    perm = _perm("macs", "view_salary")
    group = Group.objects.create(name="Шинэ роль Д")
    out = save_role(superuser, group.pk, group.name, [perm.pk])
    assert out["ok"] is True
    assert group.permissions.filter(pk=perm.pk).exists()
