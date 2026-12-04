"""Request-free services for the users screen of the admin panel (the users admin service): the list of users, and
later the form and the account actions. Every call takes a User and plain values, never an HttpRequest. Rights come
from adminpanel.rights (the User ModelAdmin)."""

import json
from typing import Any, TypedDict

from accounts import roles
from accounts.admin_rules import LAST_ADMIN_MESSAGE, is_last_admin, log_reset, permission_queryset
from accounts.audit import Category, record_safe
from accounts.display import login_display_name
from accounts.models import AccessScope, User
from accounts.passwords import set_temp_password
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.auth.models import Group
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.forms import modelform_factory
from django.http import Http404
from django.utils import timezone
from macs.models import Branch, Department

from adminpanel.rights import ESCALATION_MESSAGE, NOT_FOUND_MESSAGE, can
from adminpanel.roles import PERMISSION_INVALID_MESSAGE, PermCard, permission_cards
from adminpanel.service import ADD_TITLE, SaveResult

LIST_PAGE_SIZE = 50
SEARCH_FIELDS = (
    "username",
    "first_name",
    "last_name",
    "email",
    "employee_ext__employee__given_name",
    "employee_ext__employee__family_name",
)
FORM_FIELDS = ("username", "first_name", "last_name", "email")
GROUP_INVALID_MESSAGE = "Зөвшөөрөгдөөгүй бүлэг сонгогдсон байна."
SCOPE_INVALID_MESSAGE = "Сонгосон салбар эсвэл хэлтэс олдсонгүй. Жагсаалтаас дахин сонгоно уу."
LAST_ADMIN_NOTE = "Сүүлийн супер админ тул унтраах боломжгүй. Эхлээд өөр супер админ нэмнэ үү."
SELF_NOTE = "Өөрийн эрхийг өөрчилж болохгүй."
SELF_MESSAGE = "Өөрийн эрхийг өөрчилж болохгүй."


class UserRow(TypedDict):
    id: int
    username: str
    name: str
    roles: list[str]
    is_active: bool
    last_login: str


class UserListOut(TypedDict):
    rows: list[UserRow]
    page: int
    pages: int
    total: int
    q: str
    can_add: bool


def list_users(user: User, q: str = "", page: int = 1) -> UserListOut:
    """One page of the users, 50 at a time, ordered by username. `q` is a trimmed, case-insensitive contains over
    username, first name, last name and email (OR-ed). An out-of-range page is clamped to the last page. A user who may
    not view users gets a 404, so the screen is hidden from them. The groups are prefetched: no query per row."""
    if not can(user, User, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    text = q.strip()
    queryset = User.objects.select_related("employee_ext__employee")
    if text:
        condition = Q()
        for name in SEARCH_FIELDS:
            condition |= Q(**{f"{name}__icontains": text})
        queryset = queryset.filter(condition)
    queryset = queryset.prefetch_related("groups").order_by("username")
    paginator = Paginator(queryset, LIST_PAGE_SIZE)
    # A page below 1 is the first page (get_page would send 0 or a negative number to the last page).
    page_obj = paginator.get_page(max(page, 1))
    return UserListOut(
        rows=[_row(row) for row in page_obj.object_list],
        page=page_obj.number,
        pages=paginator.num_pages,
        total=paginator.count,
        q=text,
        can_add=can(user, User, "add"),
    )


def _row(row: User) -> UserRow:
    role_names = sorted(roles.ROLE_LABELS.get(group.name, group.name) for group in row.groups.all())
    return UserRow(
        id=row.pk,
        username=row.username,
        name=login_display_name(row),  # the linked employee's current name, not the copy kept on the account
        roles=role_names,
        is_active=row.is_active,
        last_login=timezone.localtime(row.last_login).isoformat() if row.last_login else "",
    )


class ScopeData(TypedDict):
    limited: bool
    branch_ids: list[int]
    department_ids: list[int]
    include_sub_departments: bool
    own_team: bool


class RoleOption(TypedDict):
    id: int
    name: str
    label: str
    permission_ids: list[int]


class NamedOption(TypedDict):
    id: int
    name: str


class UserFormOut(TypedDict):
    id: int | None
    title: str
    username: str
    first_name: str
    last_name: str
    email: str
    is_active: bool
    is_staff: bool
    is_superuser: bool
    group_ids: list[int]
    permission_ids: list[int]
    scope: ScopeData
    last_login: str
    date_joined: str
    roles: list[RoleOption]
    cards: list[PermCard]
    branches: list[NamedOption]
    departments: list[NamedOption]
    flags_locked: bool
    flags_note: str
    can_change: bool
    can_delete: bool
    can_set_superuser: bool
    is_new: bool


class UserIn(TypedDict):
    username: str
    first_name: str
    last_name: str
    email: str
    is_active: bool
    is_staff: bool
    is_superuser: bool
    group_ids: list[int]
    permission_ids: list[int]
    scope: ScopeData


class UserSaveResult(SaveResult):
    temp_password: str | None


def load_user(user: User, pk: int | None) -> UserFormOut:
    """The form for one user, or the add form when pk is None. A user who may not view users gets a 404. The add form
    needs the add right and starts with the Employee role preselected, as the save would store it. Only the direct
    permissions inside permission_queryset() are listed: the role-given ones and the hidden ones are not shown and
    never written back. A temporary password is never part of this answer."""
    _check_view(user)
    row = _row_or_404(pk)
    if row is None:
        if not can(user, User, "add"):
            raise PermissionDenied
        return UserFormOut(
            id=None,
            title=ADD_TITLE,
            username="",
            first_name="",
            last_name="",
            email="",
            is_active=True,
            is_staff=False,
            is_superuser=False,
            group_ids=list(Group.objects.filter(name=roles.EMPLOYEE).values_list("pk", flat=True)),
            permission_ids=[],
            scope=_default_scope(),
            last_login="",
            date_joined="",
            roles=_role_options(),
            cards=permission_cards(),
            branches=_branch_options(),
            departments=_department_options(),
            flags_locked=False,
            flags_note="",
            can_change=can(user, User, "change"),
            can_delete=False,
            can_set_superuser=user.is_superuser,
            is_new=True,
        )
    visible = _visible_permission_ids()
    lock = _locked_by(user, row)
    return UserFormOut(
        id=row.pk,
        title=str(row),
        username=row.username,
        first_name=row.first_name,
        last_name=row.last_name,
        email=row.email,
        is_active=row.is_active,
        is_staff=row.is_staff,
        is_superuser=row.is_superuser,
        group_ids=list(row.groups.values_list("pk", flat=True)),
        permission_ids=sorted(set(row.user_permissions.values_list("pk", flat=True)) & visible),
        scope=_scope_of(row),
        last_login=_iso(row.last_login),
        date_joined=_iso(row.date_joined),
        roles=_role_options(),
        cards=permission_cards(),
        branches=_branch_options(),
        departments=_department_options(),
        can_change=can(user, User, "change", row) and not _guarded_superuser(user, row),
        # A user may not delete themself (delete_user refuses it), so the form does not offer it.
        can_delete=can(user, User, "delete", row) and row.pk != user.pk and not _guarded_superuser(user, row),
        can_set_superuser=user.is_superuser,
        is_new=False,
        flags_locked=lock is not None,
        flags_note=LOCK_NOTES[lock] if lock is not None else "",
    )


def save_user(user: User, pk: int | None, data: UserIn) -> UserSaveResult:
    """Save one user: the name fields (validated by Django's own User form rules), the three switches, the roles, the
    direct permissions and the «Үзэх хүрээ» scope. pk None adds a user (needs the add right) and gives it a temporary
    password, returned once in temp_password; a pk edits one (needs the change right). A refused save answers ok False
    with form_errors and field_errors and writes nothing. Everything is one transaction, so a failing audit line rolls
    the whole save back. One LogEntry for the saving user records the change, without any password."""
    _check_view(user)
    row = _row_or_404(pk)
    if row is None:
        if not can(user, User, "add"):
            raise PermissionDenied
    elif not can(user, User, "change", row):
        raise PermissionDenied

    form_class = modelform_factory(User, fields=FORM_FIELDS)
    form = form_class(data={name: data[name] for name in FORM_FIELDS}, instance=row if row is not None else User())
    form_is_valid = form.is_valid()
    lock_errors = _lock_refusals(user, row, data)
    guarded = _guarded_superuser(user, row)
    escalation = _escalation_errors(user, row, data)
    references = _reference_errors(data)
    if not form_is_valid or lock_errors or escalation or references or guarded:
        field_errors = {
            name: [str(message) for message in messages]
            for name, messages in form.errors.items()
            if name != NON_FIELD_ERRORS
        }
        field_errors.update(escalation)
        field_errors.update(references)
        return UserSaveResult(
            ok=False,
            id=None,
            form_errors=(lock_errors or ([ESCALATION_MESSAGE] if guarded else []))
            + [str(message) for message in form.non_field_errors()],
            field_errors=field_errors,
            temp_password=None,
        )

    visible = _visible_permission_ids()
    with transaction.atomic():
        obj = form.save(commit=False)
        before = _snapshot(obj) if row is not None else None
        temp_password = None
        if row is None:
            temp_password = set_temp_password(obj, save=False)
        obj.is_active = data["is_active"]
        obj.is_staff = data["is_staff"]
        obj.is_superuser = data["is_superuser"]
        obj.save()
        obj.groups.set(data["group_ids"])
        # Direct permissions the picker cannot show are kept; the ticked business ones replace the rest. Role-given
        # permissions are never in this set, so they are never written here.
        kept = set(obj.user_permissions.values_list("pk", flat=True)) - visible
        obj.user_permissions.set(kept | set(data["permission_ids"]))
        _save_scope(obj, data["scope"])
        if before is None:
            message = json.dumps([{"added": {}}], ensure_ascii=False)
            flag = ADDITION
        else:
            message = json.dumps([{"changed": {"fields": _changed_fields(form, before, obj)}}], ensure_ascii=False)
            flag = CHANGE
        LogEntry.objects.log_actions(user.pk, [obj], flag, message, single_object=True)
    return UserSaveResult(ok=True, id=obj.pk, form_errors=[], field_errors={}, temp_password=temp_password)


class PasswordResetOut(TypedDict):
    ok: bool
    username: str
    temp_password: str


RESET_LOG_MESSAGE = "Түр нууц үг үүсгэсэн"
SELF_DELETE_MESSAGE = "Өөрийгөө устгах боломжгүй."


def reset_password(user: User, pk: int) -> PasswordResetOut:
    """Give one user a new temporary password, shown once in the answer. Needs the change right on that user (a user
    may reset their own). The user must change it at the next sign-in. One LogEntry for the saving user, one system
    log line and the employee's chatter line; none of them carries the password."""
    _check_view(user)
    row = _row_or_404(pk)
    if row is None:
        raise Http404(NOT_FOUND_MESSAGE)
    if not can(user, User, "change", row) or _guarded_superuser(user, row):
        raise PermissionDenied
    with transaction.atomic():
        temp_password = set_temp_password(row)
        LogEntry.objects.log_actions(user.pk, [row], CHANGE, RESET_LOG_MESSAGE, single_object=True)
        log_reset(row, user)
        record_safe(
            Category.ACCESS,
            "password_reset",
            actor=user,
            target_type="user",
            target_label=row.get_username(),
        )
    return PasswordResetOut(ok=True, username=row.username, temp_password=temp_password)


def delete_user(user: User, pk: int) -> None:
    """Delete one user. Needs the delete right on that user, which the User ModelAdmin already refuses for the last
    active super admin; a user may not delete themself. A LogEntry DELETION is written before the delete, in the same
    transaction, so a failed delete leaves no log line behind."""
    _check_view(user)
    row = _row_or_404(pk)
    if row is None:
        raise Http404(NOT_FOUND_MESSAGE)
    if not can(user, User, "delete", row) or _guarded_superuser(user, row):
        raise PermissionDenied
    if row.pk == user.pk:
        raise PermissionDenied(SELF_DELETE_MESSAGE)
    with transaction.atomic():
        LogEntry.objects.log_actions(user.pk, [row], DELETION, "", single_object=True)
        row.delete()


LOCK_NOTES = {"last": LAST_ADMIN_NOTE, "self": SELF_NOTE}
LOCK_MESSAGES = {"last": LAST_ADMIN_MESSAGE, "self": SELF_MESSAGE}


def _locked_by(user: User, row: User | None) -> str | None:
    """Why the three switches of an existing user are locked: "last" when it is the last active super admin (wins),
    "self" when it is the acting user, None otherwise. An add is never locked."""
    if row is None:
        return None
    if is_last_admin(row):
        return "last"
    if row.pk == user.pk:
        return "self"
    return None


def _lock_refusals(user: User, row: User | None, data: UserIn) -> list[str]:
    """A save that changes is_active, is_staff or is_superuser of a locked user is refused. A save that leaves the
    three switches as they are is not refused."""
    lock = _locked_by(user, row)
    if row is None or lock is None:
        return []
    changed = (row.is_active, row.is_staff, row.is_superuser) != (
        data["is_active"],
        data["is_staff"],
        data["is_superuser"],
    )
    return [LOCK_MESSAGES[lock]] if changed else []


def _escalation_errors(user: User, row: User | None, data: UserIn) -> dict[str, list[str]]:
    """A user who is not a superuser may not set or remove is_superuser, may not change the direct permissions (on an
    add: may not give is_superuser or any permission), and may not add or remove a role that holds a permission the
    user does not hold. A value that stays the same is not a change."""
    if user.is_superuser:
        return {}
    errors: dict[str, list[str]] = {}
    current_groups: set[int] = set()
    if row is None:
        if data["is_superuser"]:
            errors["is_superuser"] = [ESCALATION_MESSAGE]
        if data["permission_ids"]:
            errors["permission_ids"] = [ESCALATION_MESSAGE]
    else:
        current_groups = set(row.groups.values_list("pk", flat=True))
        if data["is_superuser"] != row.is_superuser:
            errors["is_superuser"] = [ESCALATION_MESSAGE]
        current = set(row.user_permissions.values_list("pk", flat=True)) & _visible_permission_ids()
        if set(data["permission_ids"]) != current:
            errors["permission_ids"] = [ESCALATION_MESSAGE]
    if _roles_beyond_actor(user, set(data["group_ids"]) ^ current_groups):
        errors["group_ids"] = [ESCALATION_MESSAGE]
    return errors


def _roles_beyond_actor(user: User, group_ids: set[int]) -> bool:
    """True when one of the roles (groups) named holds a permission the acting user does not hold themself."""
    if not group_ids:
        return False
    held = user.get_all_permissions()
    groups = Group.objects.filter(pk__in=group_ids).prefetch_related("permissions__content_type")
    for group in groups:
        needed = {f"{perm.content_type.app_label}.{perm.codename}" for perm in group.permissions.all()}
        if needed - held:
            return True
    return False


def _guarded_superuser(user: User, row: User | None) -> bool:
    """A user who is not a superuser may not change, reset the password of or delete a superuser (final review I1)."""
    return row is not None and row.is_superuser and not user.is_superuser


def _check_view(user: User) -> None:
    if not can(user, User, "view"):
        raise Http404(NOT_FOUND_MESSAGE)


def _row_or_404(pk: int | None) -> User | None:
    """The user a pk names, or None for an add. A pk that names no user is a 404."""
    if pk is None:
        return None
    row = User.objects.filter(pk=pk).first()
    if row is None:
        raise Http404(NOT_FOUND_MESSAGE)
    return row


def _visible_permission_ids() -> set[int]:
    """The ids the user form can show and tick: permission_queryset(), one query."""
    return set(permission_queryset().values_list("pk", flat=True))


def _reference_errors(data: UserIn) -> dict[str, list[str]]:
    """Group, permission, branch and department ids that do not exist (or are not in the picker) are refused."""
    errors: dict[str, list[str]] = {}
    group_ids = set(data["group_ids"])
    if group_ids - set(Group.objects.filter(pk__in=group_ids).values_list("pk", flat=True)):
        errors["group_ids"] = [GROUP_INVALID_MESSAGE]
    if set(data["permission_ids"]) - _visible_permission_ids():
        errors["permission_ids"] = [PERMISSION_INVALID_MESSAGE]
    branch_ids = set(data["scope"]["branch_ids"])
    department_ids = set(data["scope"]["department_ids"])
    branches_found = set(Branch.objects.filter(pk__in=branch_ids).values_list("pk", flat=True))
    departments_found = set(Department.objects.filter(pk__in=department_ids).values_list("pk", flat=True))
    if branch_ids - branches_found or department_ids - departments_found:
        errors["scope"] = [SCOPE_INVALID_MESSAGE]
    return errors


def _default_scope() -> ScopeData:
    return ScopeData(limited=False, branch_ids=[], department_ids=[], include_sub_departments=True, own_team=False)


def _scope_of(row: User) -> ScopeData:
    """The stored scope of a user, or the default with no row. Branch and department ids that no longer exist are
    left out, so the form can be saved as it is shown."""
    stored = AccessScope.objects.filter(user=row).first()
    if stored is None:
        return _default_scope()
    branch_ids = set(Branch.objects.values_list("pk", flat=True))
    department_ids = set(Department.objects.values_list("pk", flat=True))
    return ScopeData(
        limited=stored.limited,
        branch_ids=sorted(set(stored.branch_ids) & branch_ids),
        department_ids=sorted(set(stored.department_ids) & department_ids),
        include_sub_departments=stored.include_sub_departments,
        own_team=stored.own_team,
    )


def _save_scope(obj: User, scope: ScopeData) -> None:
    """Update or create the AccessScope row. A user with no row and limited False gets no row at all."""
    if not AccessScope.objects.filter(user=obj).exists() and not scope["limited"]:
        return
    AccessScope.objects.update_or_create(
        user=obj,
        defaults={
            "limited": scope["limited"],
            "branch_ids": sorted(set(scope["branch_ids"])),
            "department_ids": sorted(set(scope["department_ids"])),
            "include_sub_departments": scope["include_sub_departments"],
            "own_team": scope["own_team"],
        },
    )


def _snapshot(row: User) -> dict[str, Any]:
    """What an edit may change, as it is stored before the save (read inside the transaction)."""
    return {
        "is_active": row.is_active,
        "is_staff": row.is_staff,
        "is_superuser": row.is_superuser,
        "groups": set(row.groups.values_list("pk", flat=True)),
        "permissions": set(row.user_permissions.values_list("pk", flat=True)),
        "scope": _scope_of(row),
    }


def _changed_fields(form: Any, before: dict[str, Any], obj: User) -> list[str]:
    """Names of what an edit changed, for the log line. No values are written, so no secret can reach the log."""
    fields = list(form.changed_data)
    for name in ("is_active", "is_staff", "is_superuser"):
        if before[name] != getattr(obj, name):
            fields.append(name)
    if before["groups"] != set(obj.groups.values_list("pk", flat=True)):
        fields.append("groups")
    if before["permissions"] != set(obj.user_permissions.values_list("pk", flat=True)):
        fields.append("user_permissions")
    if before["scope"] != _scope_of(obj):
        fields.append("scope")
    return fields


def _role_options() -> list[RoleOption]:
    visible = _visible_permission_ids()
    return [
        RoleOption(
            id=group.pk,
            name=group.name,
            label=roles.ROLE_LABELS.get(group.name, group.name),
            permission_ids=sorted(visible & {permission.pk for permission in group.permissions.all()}),
        )
        for group in Group.objects.prefetch_related("permissions").order_by("name")
    ]


def _branch_options() -> list[NamedOption]:
    return [NamedOption(id=branch.pk, name=branch.name) for branch in Branch.objects.order_by("name")]


def _department_options() -> list[NamedOption]:
    return [NamedOption(id=dep.pk, name=dep.name or f"№{dep.pk}") for dep in Department.objects.order_by("name")]


def _iso(value: Any) -> str:
    return timezone.localtime(value).isoformat() if value else ""
