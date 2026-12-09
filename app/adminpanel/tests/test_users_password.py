"""Users service: the temporary password reset and the delete (adminpanel.users). The temporary password is returned
once, in PasswordResetOut only; no log table (AdminAction, SystemLogEntry, ActivityEntry) may hold its text."""

import datetime

import pytest
from accounts import roles
from accounts.models import SystemLogEntry, User
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied
from django.http import Http404
from employees.models import ActivityEntry, ensure_ext
from leave.tests.conftest import make_employee

from adminpanel.models import DELETION, AdminAction
from adminpanel.users import delete_user, reset_password

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105


def make_user(
    username: str,
    *,
    superuser: bool = False,
    staff: bool = True,
    group: str | None = None,
    perms: tuple[Permission, ...] = (),
) -> User:
    user = User.objects.create_user(username, password=PASSWORD, is_superuser=superuser, is_staff=staff)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    for perm in perms:
        user.user_permissions.add(perm)
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _editor(username: str, *codenames: str) -> User:
    """A staff user (no superuser) holding the given default User permissions."""
    perms = tuple(Permission.objects.get(content_type__app_label="accounts", codename=code) for code in codenames)
    return make_user(username, perms=perms)


@pytest.fixture
def superuser() -> User:
    return make_user("pw_super", superuser=True)


def _all_log_text() -> str:
    """Every text a log row of the call could carry: the AdminAction change messages, the SystemLogEntry rows and the
    ActivityEntry rows. The temporary password must be in none of them."""
    parts = [str(row.change_message) for row in AdminAction.objects.all()]
    for row in SystemLogEntry.objects.all():
        parts.extend([row.message, row.target_label, row.target_type, row.action, str(row.changes)])
    for row in ActivityEntry.objects.all():
        parts.extend([row.message, str(row.changes), row.change_text])
    return "\n".join(parts)


def test_reset_returns_new_password_and_sets_must_change(superuser: User) -> None:
    target = make_user("pw_target")
    old_hash = target.password

    out = reset_password(superuser, target.pk)

    assert out["ok"] is True
    assert out["username"] == "pw_target"
    temp = out["temp_password"]
    assert temp
    target = User.objects.get(pk=target.pk)
    assert target.password != old_hash
    assert target.must_change_password is True
    assert target.check_password(temp) is True


def test_reset_logs_audit_and_activity_without_password(superuser: User) -> None:
    from accounts.audit import Category

    target = make_user("pw_linked")
    employee = make_employee(superuser, hired=datetime.date(2024, 3, 1))
    ext = ensure_ext(employee)
    ext.user = target
    ext.save(update_fields=["user"])

    temp = reset_password(superuser, target.pk)["temp_password"]

    entry = AdminAction.objects.get(object_id=str(target.pk), user_id=superuser.pk)
    assert entry.change_message == "Түр нууц үг үүсгэсэн"
    audit = SystemLogEntry.objects.get(action="password_reset")
    assert audit.actor == superuser
    assert audit.category == Category.ACCESS
    assert audit.target_type == "user"
    assert audit.target_label == "pw_linked"
    assert ActivityEntry.objects.filter(employee=employee, message="Нууц үг шинэчилсэн").exists()
    assert temp not in _all_log_text()


def test_reset_own_password_is_allowed() -> None:
    me = make_user("pw_self", superuser=True)
    make_user("pw_other_super", superuser=True)

    out = reset_password(me, me.pk)

    assert User.objects.get(pk=me.pk).check_password(out["temp_password"]) is True


def test_reset_unknown_pk_404(superuser: User) -> None:
    with pytest.raises(Http404):
        reset_password(superuser, 999_999)


def test_reset_forbidden_for_view_only_user() -> None:
    viewer = _editor("pw_viewer", "view_user")
    target = make_user("pw_victim")
    before = User.objects.get(pk=target.pk).password

    with pytest.raises(PermissionDenied):
        reset_password(viewer, target.pk)

    assert User.objects.get(pk=target.pk).password == before
    assert not SystemLogEntry.objects.filter(action="password_reset").exists()


def test_reset_hr_user_404() -> None:
    hr = make_user("pw_hr", group=roles.HR)
    target = make_user("pw_target_hr")
    with pytest.raises(Http404):
        reset_password(hr, target.pk)


def test_delete_last_admin_refused() -> None:
    deleter = _editor("pw_deleter", "delete_user", "view_user")
    solo = make_user("pw_solo_admin", superuser=True)

    with pytest.raises(PermissionDenied):
        delete_user(deleter, solo.pk)

    assert User.objects.filter(pk=solo.pk).exists()
    assert not AdminAction.objects.filter(object_id=str(solo.pk), action_flag=DELETION).exists()


def test_delete_self_refused() -> None:
    me = make_user("pw_del_self", superuser=True)
    make_user("pw_del_other_super", superuser=True)

    with pytest.raises(PermissionDenied):
        delete_user(me, me.pk)

    assert User.objects.filter(pk=me.pk).exists()


def test_delete_ordinary_user_logs_deletion(superuser: User) -> None:
    target = make_user("pw_gone")
    pk = target.pk

    delete_user(superuser, pk)

    assert not User.objects.filter(pk=pk).exists()
    entry = AdminAction.objects.get(object_id=str(pk), action_flag=DELETION)
    assert entry.user_id == superuser.pk
    assert entry.object_repr == "pw_gone"


def test_delete_hr_user_404() -> None:
    hr = make_user("pw_hr_caller", group=roles.HR)
    target = make_user("pw_plain_target")
    with pytest.raises(Http404):
        delete_user(hr, target.pk)
    assert User.objects.filter(pk=target.pk).exists()


def test_non_superuser_cannot_reset_superuser() -> None:
    make_user("keep_super_pw", superuser=True)
    target = make_user("super_pw_target", superuser=True)
    editor = _editor("editor_pw_a", "view_user", "change_user", "delete_user")
    before = User.objects.get(pk=target.pk).password
    with pytest.raises(PermissionDenied):
        reset_password(editor, target.pk)
    assert User.objects.get(pk=target.pk).password == before


def test_non_superuser_cannot_delete_superuser() -> None:
    make_user("keep_super_del", superuser=True)
    target = make_user("super_del_target", superuser=True)
    editor = _editor("editor_pw_b", "view_user", "change_user", "delete_user")
    with pytest.raises(PermissionDenied):
        delete_user(editor, target.pk)
    assert User.objects.filter(pk=target.pk).exists()


def test_non_superuser_can_still_reset_ordinary_user() -> None:
    target = make_user("ordinary_pw")
    editor = _editor("editor_pw_c", "view_user", "change_user")
    out = reset_password(editor, target.pk)
    assert out["ok"] is True


def test_admin_reset_audit_row_names_the_target_user(superuser: User) -> None:
    from django.contrib.contenttypes.models import ContentType

    from adminpanel.models import CHANGE

    target = make_user("pw_audit_target")

    reset_password(superuser, target.pk)

    row = AdminAction.objects.get(object_id=str(target.pk), user_id=superuser.pk)
    assert row.content_type_id == ContentType.objects.get_for_model(User).pk
    assert row.object_repr == str(target)[:200]
    assert row.action_flag == CHANGE
    assert row.change_message == "Түр нууц үг үүсгэсэн"
    assert SystemLogEntry.objects.get(action="password_reset").target_label == "pw_audit_target"
