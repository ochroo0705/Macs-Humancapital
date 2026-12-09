"""Users form service for the admin panel: load_user and save_user. Rights come from the User ModelAdmin
(adminpanel.rights). A temporary password is returned once, by the add call only, and is never written to a log."""

import pytest
from accounts import audit_context, roles
from accounts import signals as account_signals
from accounts.admin_rules import LAST_ADMIN_MESSAGE, permission_queryset
from accounts.models import AccessScope, SystemLogEntry, User
from django.contrib.auth.models import Group, Permission
from django.http import Http404
from employees.models import ActivityEntry
from macs.models import Branch, Department

from adminpanel import audit
from adminpanel.models import AdminAction
from adminpanel.rights import ESCALATION_MESSAGE
from adminpanel.users import LAST_ADMIN_NOTE, SELF_MESSAGE, SELF_NOTE, ScopeData, UserIn, load_user, save_user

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


def _scope(**overrides: object) -> ScopeData:
    base = ScopeData(limited=False, branch_ids=[], department_ids=[], include_sub_departments=True, own_team=False)
    base.update(overrides)  # type: ignore[typeddict-item]
    return base


def _data(**overrides: object) -> UserIn:
    base = UserIn(
        username="new_hire",
        first_name="Бат",
        last_name="Дорж",
        email="",
        is_active=True,
        is_staff=False,
        is_superuser=False,
        group_ids=[],
        permission_ids=[],
        scope=_scope(),
    )
    base.update(overrides)  # type: ignore[typeddict-item]
    return base


def _visible_permission() -> Permission:
    return permission_queryset().first()


@pytest.fixture
def superuser() -> User:
    return make_user("form_super", superuser=True)


def test_load_new_form_defaults(superuser: User) -> None:
    Branch.objects.create(name="Цэцэрлэг")
    Branch.objects.create(name="Аймаг")
    out = load_user(superuser, None)
    employee = Group.objects.get(name=roles.EMPLOYEE)
    assert out["is_new"] is True
    assert out["id"] is None
    assert out["is_active"] is True
    assert out["is_staff"] is False
    assert out["is_superuser"] is False
    assert out["group_ids"] == [employee.pk]
    assert out["cards"]
    names = [branch["name"] for branch in out["branches"]]
    assert len(names) >= 2
    assert names == sorted(names)
    assert out["can_set_superuser"] is True
    assert "temp_password" not in out


def test_add_creates_user_with_temp_password_once(superuser: User) -> None:
    employee = Group.objects.get(name=roles.EMPLOYEE)
    out = save_user(superuser, None, _data(username="new_hire", group_ids=[employee.pk]))
    assert out["ok"] is True
    temp = out["temp_password"]
    assert temp is not None and len(temp) == 10
    assert any(c.islower() for c in temp)
    assert any(c.isupper() for c in temp)
    assert any(c.isdigit() for c in temp)

    created = User.objects.get(username="new_hire")
    assert created.must_change_password is True
    assert created.check_password(temp) is True
    assert "temp_password" not in load_user(superuser, created.pk)

    entry = AdminAction.objects.get(object_id=str(created.pk), user_id=superuser.pk)
    assert temp not in entry.change_message
    assert not SystemLogEntry.objects.filter(message__contains=temp).exists()
    assert not SystemLogEntry.objects.filter(target_label__contains=temp).exists()
    assert not ActivityEntry.objects.filter(message__contains=temp).exists()
    for log_row in SystemLogEntry.objects.all():
        assert temp not in str(log_row.changes)


def test_add_duplicate_username_field_error(superuser: User) -> None:
    make_user("taken_name")
    count = User.objects.count()
    out = save_user(superuser, None, _data(username="taken_name"))
    assert out["ok"] is False
    assert "username" in out["field_errors"]
    assert out["temp_password"] is None
    assert User.objects.count() == count


def test_edit_saves_names_roles_and_scope(superuser: User) -> None:
    target = make_user("edit_target")
    hr = Group.objects.get_or_create(name=roles.HR)[0]
    branch = Branch.objects.create(name="Төв")
    out = save_user(
        superuser,
        target.pk,
        _data(
            username="edit_target",
            first_name="Сараа",
            last_name="Болд",
            email="saraa@example.com",
            group_ids=[hr.pk],
            scope=_scope(limited=True, branch_ids=[branch.pk]),
        ),
    )
    assert out["ok"] is True
    assert out["temp_password"] is None
    target.refresh_from_db()
    assert target.first_name == "Сараа"
    assert target.last_name == "Болд"
    assert target.email == "saraa@example.com"
    assert set(target.groups.values_list("name", flat=True)) == {roles.HR}
    scope = AccessScope.objects.get(user=target)
    assert scope.limited is True
    assert scope.branch_ids == [branch.pk]


def test_direct_permission_kept_when_role_also_gives_it(superuser: User) -> None:
    perm = _visible_permission()
    role = Group.objects.create(name="Туршилтын бүлэг")
    role.permissions.add(perm)
    target = make_user("direct_both", perms=[perm])
    target.groups.add(role)
    out = save_user(
        superuser,
        target.pk,
        _data(username="direct_both", group_ids=[role.pk], permission_ids=[perm.pk]),
    )
    assert out["ok"] is True
    assert target.user_permissions.filter(pk=perm.pk).exists()


def test_role_given_permission_not_written_to_user_permissions(superuser: User) -> None:
    perm = _visible_permission()
    role = Group.objects.create(name="Туршилтын бүлэг")
    role.permissions.add(perm)
    target = make_user("role_only")
    target.groups.add(role)
    assert perm.pk not in load_user(superuser, target.pk)["permission_ids"]
    out = save_user(superuser, target.pk, _data(username="role_only", group_ids=[role.pk], permission_ids=[]))
    assert out["ok"] is True
    assert not target.user_permissions.filter(pk=perm.pk).exists()


def test_hidden_user_permission_kept_on_save(superuser: User) -> None:
    hidden = Permission.objects.get(content_type__app_label="accounts", codename="add_user")
    target = make_user("hidden_perm", perms=[hidden])
    out = save_user(superuser, target.pk, _data(username="hidden_perm", permission_ids=[]))
    assert out["ok"] is True
    assert target.user_permissions.filter(pk=hidden.pk).exists()


def test_load_form_hides_hidden_permission_ids(superuser: User) -> None:
    hidden = Permission.objects.get(content_type__app_label="accounts", codename="add_user")
    visible = _visible_permission()
    target = make_user("hidden_load", perms=[hidden, visible])
    out = load_user(superuser, target.pk)
    assert out["permission_ids"] == [visible.pk]


def test_unknown_group_and_permission_ids_refused(superuser: User) -> None:
    target = make_user("unknown_ids")
    groups_before = set(target.groups.values_list("pk", flat=True))
    out = save_user(
        superuser,
        target.pk,
        _data(username="unknown_ids", group_ids=[999999], permission_ids=[999999]),
    )
    assert out["ok"] is False
    assert "group_ids" in out["field_errors"]
    assert "permission_ids" in out["field_errors"]
    assert set(target.groups.values_list("pk", flat=True)) == groups_before


def test_deleted_branch_id_refused(superuser: User) -> None:
    branch = Branch.objects.create(name="Устсан")
    branch_id = branch.pk
    branch.delete()
    out = save_user(
        superuser,
        None,
        _data(username="scope_user", scope=_scope(limited=True, branch_ids=[branch_id])),
    )
    assert out["ok"] is False
    assert "scope" in out["field_errors"]
    assert not User.objects.filter(username="scope_user").exists()


def test_hr_user_cannot_load_or_save_404(superuser: User) -> None:
    hr = make_user("hr_form", group=roles.HR)
    target = make_user("hr_target")
    with pytest.raises(Http404):
        load_user(hr, None)
    with pytest.raises(Http404):
        load_user(hr, target.pk)
    with pytest.raises(Http404):
        save_user(hr, target.pk, _data(username="hr_target"))
    with pytest.raises(Http404):
        save_user(hr, None, _data(username="hr_new"))
    assert not User.objects.filter(username="hr_new").exists()


def test_save_rolls_back_when_audit_fails(superuser: User, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("audit down")

    monkeypatch.setattr("accounts.signals.record", broken)
    with pytest.raises(RuntimeError):
        save_user(superuser, None, _data(username="audit_fail"))
    assert not User.objects.filter(username="audit_fail").exists()


def test_limited_false_without_row_creates_no_scope_row(superuser: User) -> None:
    out = save_user(superuser, None, _data(username="no_scope", scope=_scope(limited=False)))
    assert out["ok"] is True
    created = User.objects.get(username="no_scope")
    assert not AccessScope.objects.filter(user=created).exists()
    target = make_user("no_scope_edit")
    out = save_user(superuser, target.pk, _data(username="no_scope_edit", scope=_scope(limited=False)))
    assert out["ok"] is True
    assert not AccessScope.objects.filter(user=target).exists()


def _state(user: User) -> tuple[object, ...]:
    """Everything one edit save can change for the user, read from the database."""
    scope = AccessScope.objects.filter(user=user).values_list("limited", "branch_ids", "department_ids").first()
    return (
        User.objects.get(pk=user.pk).first_name,
        set(user.groups.values_list("pk", flat=True)),
        set(user.user_permissions.values_list("pk", flat=True)),
        scope,
        AdminAction.objects.filter(object_id=str(user.pk)).count(),
    )


def _fail_audit_for(monkeypatch: pytest.MonkeyPatch, actions: set[str]) -> None:
    """Make the audit line raise only for the given action codes (the signals call record(category, action, ...))."""
    original = account_signals.record

    def maybe_broken(category: str, action: str, **kwargs: object) -> object:
        if action in actions:
            raise RuntimeError("audit down")
        return original(category, action, **kwargs)

    monkeypatch.setattr("accounts.signals.record", maybe_broken)


def _edit_with_changes(superuser: User, target: User) -> None:
    """An edit that changes the name, the roles, the direct permissions and the scope in one save."""
    hr = Group.objects.get_or_create(name=roles.HR)[0]
    perm_b = permission_queryset()[1]
    save_user(
        superuser,
        target.pk,
        _data(
            username=target.username,
            first_name="Өөрчлөгдсөн",
            group_ids=[hr.pk],
            permission_ids=[perm_b.pk],
            scope=_scope(limited=True, branch_ids=[]),
        ),
    )


@pytest.mark.parametrize("failing_action", ["groups_changed", "permissions_changed"])
def test_edit_rolls_back_when_membership_audit_fails(
    superuser: User, monkeypatch: pytest.MonkeyPatch, failing_action: str
) -> None:
    target = make_user("rollback_edit")
    perm_a = permission_queryset()[0]
    target.user_permissions.add(perm_a)
    branch = Branch.objects.create(name="Хадгалсан")
    AccessScope.objects.create(user=target, limited=True, branch_ids=[branch.pk])
    before = _state(target)
    _fail_audit_for(monkeypatch, {failing_action})
    with pytest.raises(RuntimeError):
        _edit_with_changes(superuser, target)
    assert _state(target) == before


def test_edit_rolls_back_when_log_entry_fails(superuser: User, monkeypatch: pytest.MonkeyPatch) -> None:
    target = make_user("rollback_log")
    perm_a = permission_queryset()[0]
    target.user_permissions.add(perm_a)
    branch = Branch.objects.create(name="Хадгалсан лог")
    AccessScope.objects.create(user=target, limited=True, branch_ids=[branch.pk])
    before = _state(target)

    def broken_log(*args: object, **kwargs: object) -> None:
        raise RuntimeError("log down")

    monkeypatch.setattr(audit, "log_action", broken_log)
    with pytest.raises(RuntimeError):
        _edit_with_changes(superuser, target)
    assert _state(target) == before


def test_stale_scope_ids_are_dropped_on_load_and_next_save_changes_nothing_visible(superuser: User) -> None:
    live = Branch.objects.create(name="Амьд салбар")
    gone = Branch.objects.create(name="Устсан салбар")
    live_dep = Department.objects.create(name="Амьд хэлтэс")
    gone_dep = Department.objects.create(name="Устсан хэлтэс")
    target = make_user("stale_scope")
    AccessScope.objects.create(
        user=target,
        limited=True,
        branch_ids=[live.pk, gone.pk],
        department_ids=[live_dep.pk, gone_dep.pk],
    )
    gone.delete()
    gone_dep.delete()

    loaded = load_user(superuser, target.pk)
    assert loaded["scope"]["branch_ids"] == [live.pk]
    assert loaded["scope"]["department_ids"] == [live_dep.pk]

    out = save_user(
        superuser,
        target.pk,
        _data(
            username="stale_scope",
            group_ids=loaded["group_ids"],
            permission_ids=loaded["permission_ids"],
            scope=loaded["scope"],
        ),
    )
    assert out["ok"] is True
    stored = AccessScope.objects.get(user=target)
    assert stored.branch_ids == [live.pk]
    assert stored.department_ids == [live_dep.pk]
    again = load_user(superuser, target.pk)
    assert again["scope"] == loaded["scope"]
    assert again["group_ids"] == loaded["group_ids"]


def _editor(username: str, *codenames: str, app_label: str = "accounts") -> User:
    """A staff user (no superuser) holding the given default model permissions."""
    perms = tuple(Permission.objects.get(content_type__app_label=app_label, codename=code) for code in codenames)
    return make_user(username, perms=perms)


def _audit_count() -> int:
    """Every AdminAction row; a refused save must add none."""
    return AdminAction.objects.count()


def test_last_admin_flags_locked_and_refused(superuser: User) -> None:
    # `superuser` is the only active staff superuser, so it is the last admin. The editor is another person.
    editor = _editor("flag_editor", "change_user", "view_user")
    out = load_user(editor, superuser.pk)
    assert out["flags_locked"] is True
    assert out["flags_note"] == LAST_ADMIN_NOTE

    before = User.objects.get(pk=superuser.pk)
    audit_before = _audit_count()
    refused = save_user(
        editor, superuser.pk, _data(username="form_super", is_active=False, is_superuser=True, is_staff=True)
    )
    assert refused["ok"] is False
    assert refused["form_errors"] == [LAST_ADMIN_MESSAGE]
    after = User.objects.get(pk=superuser.pk)
    assert (after.is_active, after.is_staff, after.is_superuser) == (
        before.is_active,
        before.is_staff,
        before.is_superuser,
    )
    assert _audit_count() == audit_before

    kept = save_user(
        editor,
        superuser.pk,
        _data(username="form_super", first_name="Сүүлийн", is_active=True, is_staff=True, is_superuser=True),
    )
    # A superuser target is refused for a non-superuser actor even with unchanged flags (final review I1).
    assert kept["ok"] is False
    assert kept["form_errors"] == [ESCALATION_MESSAGE]
    assert User.objects.get(pk=superuser.pk).first_name != "Сүүлийн"


def test_self_edit_cannot_change_own_flags(superuser: User) -> None:
    second = make_user("second_super", superuser=True)  # two superusers: neither is the last admin
    out = load_user(second, second.pk)
    assert out["flags_locked"] is True
    assert out["flags_note"] == SELF_NOTE

    audit_before = _audit_count()
    refused = save_user(
        second,
        second.pk,
        _data(username="second_super", is_staff=False, is_superuser=True, is_active=True),
    )
    assert refused["ok"] is False
    assert refused["form_errors"] == [SELF_MESSAGE]
    assert User.objects.get(pk=second.pk).is_staff is True
    assert _audit_count() == audit_before

    kept = save_user(
        second,
        second.pk,
        _data(username="second_super", first_name="Өөрөө", is_staff=True, is_superuser=True, is_active=True),
    )
    assert kept["ok"] is True

    other = make_user("other_staff")
    assert load_user(second, other.pk)["flags_locked"] is False
    out = save_user(second, other.pk, _data(username="other_staff", is_staff=False))
    assert out["ok"] is True
    assert User.objects.get(pk=other.pk).is_staff is False


def test_non_superuser_cannot_grant_superuser_or_permissions() -> None:
    editor = _editor("grant_editor", "change_user", "view_user")
    adder = _editor("grant_adder", "add_user", "view_user")
    target = make_user("plain_target")
    visible = _visible_permission()

    out = load_user(editor, target.pk)
    assert out["can_set_superuser"] is False

    refused = save_user(editor, target.pk, _data(username="plain_target", is_superuser=True))
    assert refused["ok"] is False
    assert "is_superuser" in refused["field_errors"]
    assert User.objects.get(pk=target.pk).is_superuser is False

    refused = save_user(editor, target.pk, _data(username="plain_target", permission_ids=[visible.pk]))
    assert refused["ok"] is False
    assert "permission_ids" in refused["field_errors"]
    assert not target.user_permissions.filter(pk=visible.pk).exists()

    count = User.objects.count()
    refused = save_user(adder, None, _data(username="grant_new", is_superuser=True))
    assert refused["ok"] is False
    assert "is_superuser" in refused["field_errors"]
    refused = save_user(adder, None, _data(username="grant_new", permission_ids=[visible.pk]))
    assert refused["ok"] is False
    assert "permission_ids" in refused["field_errors"]
    assert User.objects.count() == count

    # A plain edit that leaves the switches and the permissions as they are still saves.
    kept = save_user(editor, target.pk, _data(username="plain_target", first_name="Ердөө"))
    assert kept["ok"] is True


def test_non_superuser_cannot_demote_superuser(superuser: User) -> None:
    target = make_user("demote_target", superuser=True)  # not the last admin: `superuser` is active too
    editor = _editor("demote_editor", "change_user", "view_user")
    audit_before = _audit_count()
    refused = save_user(editor, target.pk, _data(username="demote_target", is_superuser=False, is_staff=True))
    assert refused["ok"] is False
    assert "is_superuser" in refused["field_errors"]
    assert User.objects.get(pk=target.pk).is_superuser is True
    assert _audit_count() == audit_before


def test_non_superuser_unchanged_switch_and_permissions_are_not_a_change(superuser: User) -> None:
    visible = _visible_permission()
    editor = _editor("keep_editor", "change_user", "view_user")
    kept_super = make_user("kept_super", superuser=True, perms=[visible])
    # A superuser target is refused for a non-superuser actor even when nothing changes (final review I1).
    out = save_user(
        editor,
        kept_super.pk,
        _data(username="kept_super", is_superuser=True, is_staff=True, permission_ids=[visible.pk]),
    )
    assert out["ok"] is False
    assert out["form_errors"] == [ESCALATION_MESSAGE]
    kept_plain = make_user("kept_plain", perms=[visible])
    out = save_user(
        editor,
        kept_plain.pk,
        _data(username="kept_plain", is_superuser=False, is_staff=True, permission_ids=[visible.pk]),
    )
    assert out["ok"] is True
    assert kept_plain.user_permissions.filter(pk=visible.pk).exists()


def test_non_superuser_cannot_add_role_beyond_own_permissions() -> None:
    admin = Group.objects.get_or_create(name=roles.ADMIN)[0]  # carries more than the editor holds
    employee = Group.objects.get_or_create(name=roles.EMPLOYEE)[0]
    employee.permissions.clear()  # Employee holds request_own_leave in the seed; the test needs a role with none
    editor = _editor("role_editor", "change_user", "view_user")
    target = make_user("role_target")

    groups_before = set(target.groups.values_list("pk", flat=True))
    audit_before = _audit_count()
    refused = save_user(editor, target.pk, _data(username="role_target", group_ids=[admin.pk]))
    assert refused["ok"] is False
    assert "group_ids" in refused["field_errors"]
    assert set(target.groups.values_list("pk", flat=True)) == groups_before
    assert _audit_count() == audit_before

    out = save_user(editor, target.pk, _data(username="role_target", group_ids=[employee.pk]))
    assert out["ok"] is True
    assert set(target.groups.values_list("pk", flat=True)) == {employee.pk}

    # Once the actor holds every permission of the role, the same role may be given.
    editor.user_permissions.add(*admin.permissions.all())
    editor = User.objects.get(pk=editor.pk)  # fresh permission cache
    out = save_user(editor, target.pk, _data(username="role_target", group_ids=[admin.pk]))
    assert out["ok"] is True
    assert set(target.groups.values_list("pk", flat=True)) == {admin.pk}


def test_load_own_row_cannot_be_deleted() -> None:
    # A second super admin, so the last-admin lock does not hide the self case: only the self rule is tested.
    make_user("first_super", superuser=True)
    actor = make_user("second_super", superuser=True)
    assert load_user(actor, actor.pk)["can_delete"] is False


def test_load_other_ordinary_user_can_be_deleted(superuser: User) -> None:
    other = make_user("ordinary_other")
    assert load_user(superuser, other.pk)["can_delete"] is True


def _user_editor(username: str) -> User:
    """A staff user who is not a superuser, holding the default view, change and delete rights on users."""
    perms = tuple(
        Permission.objects.get(content_type__app_label="accounts", codename=code)
        for code in ("view_user", "change_user", "delete_user")
    )
    return make_user(username, perms=perms)


def test_non_superuser_cannot_save_superuser_target() -> None:
    make_user("keep_super_a", superuser=True)
    target = make_user("super_target_a", superuser=True)
    editor = _user_editor("editor_a")
    before = _state(target)
    out = save_user(
        editor,
        target.pk,
        _data(username="super_target_a", first_name="Өөрчлөгдсөн", is_superuser=True),
    )
    assert out["ok"] is False
    assert out["form_errors"] == [ESCALATION_MESSAGE]
    assert _state(target) == before


def test_load_superuser_target_is_read_only_for_non_superuser() -> None:
    make_user("keep_super_b", superuser=True)
    target = make_user("super_target_b", superuser=True)
    out = load_user(_user_editor("editor_b"), target.pk)
    assert out["can_change"] is False
    assert out["can_delete"] is False


def test_non_superuser_can_still_edit_ordinary_user() -> None:
    target = make_user("ordinary_edit")
    editor = _user_editor("editor_c")
    loaded = load_user(editor, target.pk)
    out = save_user(
        editor,
        target.pk,
        _data(username="ordinary_edit", first_name="Энгийн", group_ids=loaded["group_ids"]),
    )
    assert out["ok"] is True


# --- the audit lines a save writes: the HR role, the active switch, the staff switch ---


def test_adding_the_hr_role_on_save_is_logged_with_actor_and_target(superuser: User) -> None:
    target = make_user("audit_hr_add")
    hr, _ = Group.objects.get_or_create(name=roles.HR)
    audit_context.set_context(superuser, None)  # the API layer sets the saving user; the signals read it from here
    try:
        result = save_user(superuser, target.pk, _data(username="audit_hr_add", group_ids=[hr.pk]))
    finally:
        audit_context.clear_context()

    assert result["ok"] is True
    entry = SystemLogEntry.objects.get(
        action="groups_changed", target_label="audit_hr_add", message=f"Нэмсэн: {roles.HR}"
    )
    assert entry.actor == superuser
    assert entry.actor_name == superuser.username
    assert entry.target_type == "user"


def test_switching_a_user_off_is_logged_with_old_and_new(superuser: User) -> None:
    target = make_user("audit_switch_off")

    result = save_user(superuser, target.pk, _data(username="audit_switch_off", is_active=False))

    assert result["ok"] is True
    entry = SystemLogEntry.objects.get(action="user_active_changed", target_label="audit_switch_off")
    assert entry.changes == [{"field": "Идэвхтэй", "old": "Тийм", "new": "Үгүй"}]
    row = AdminAction.objects.get(object_id=str(target.pk), user_id=superuser.pk)
    assert '"is_active"' in row.change_message


def test_staff_switch_is_logged_as_staff_changed_and_not_as_permissions(superuser: User) -> None:
    target = make_user("audit_staff_on", staff=False)

    result = save_user(superuser, target.pk, _data(username="audit_staff_on", is_staff=True))

    assert result["ok"] is True
    entry = SystemLogEntry.objects.get(action="staff_changed", target_label="audit_staff_on")
    assert entry.changes == [{"field": "Удирдлагын хэсэг", "old": "Үгүй", "new": "Тийм"}]
    assert not SystemLogEntry.objects.filter(action="permissions_changed", target_label="audit_staff_on").exists()
    row = AdminAction.objects.get(object_id=str(target.pk), user_id=superuser.pk)
    assert '"is_staff"' in row.change_message
    assert "user_permissions" not in row.change_message
