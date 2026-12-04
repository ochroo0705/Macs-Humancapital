"""Request-free service for the role editor of the admin panel: role groups and their permissions. Every call takes a
User and plain values, never an HttpRequest. Rights come from adminpanel.rights (the Group ModelAdmin). Built-in
roles (accounts.roles.ROLE_LABELS) can be edited for permissions but not renamed or deleted."""

import json
from typing import TypedDict

from accounts import roles
from accounts.admin_rules import card_rank, permission_group, permission_help, permission_label, permission_queryset
from accounts.models import User
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, ProtectedError
from django.http import Http404

from adminpanel.rights import ESCALATION_MESSAGE, NOT_FOUND_MESSAGE, Action, can
from adminpanel.service import SaveResult

NAME_MAX_LENGTH = 150
BUILTIN_RENAME_MESSAGE = "Үндсэн эрхийн бүлгийн нэрийг өөрчилж болохгүй."
NAME_REQUIRED_MESSAGE = "Нэрийг оруулна уу."
NAME_TOO_LONG_MESSAGE = "Нэр 150 тэмдэгтээс урт байж болохгүй."
NAME_TAKEN_MESSAGE = "Ийм нэртэй эрхийн бүлэг аль хэдийн бий."
PERMISSION_INVALID_MESSAGE = "Зөвшөөрөгдөөгүй эрх сонгогдсон байна."
BUILTIN_DELETE_MESSAGE = "Үндсэн эрхийн бүлгийг устгах боломжгүй."
HAS_USERS_DELETE_MESSAGE = "Хэрэглэгчтэй эрхийн бүлгийг устгах боломжгүй."
CHECKLIST_OWNER_DELETE_MESSAGE = (
    "Энэ эрхийн бүлэг жагсаалтын загварын даалгаварт хариуцагчаар сонгогдсон тул устгах боломжгүй."
)


class PermItem(TypedDict):
    id: int
    label: str
    help: str  # one line on what the permission allows; "" when none is written


class PermCard(TypedDict):
    label: str
    items: list[PermItem]


class RoleRow(TypedDict):
    id: int
    name: str
    label: str
    permission_count: int
    user_count: int
    builtin: bool


class RoleListOut(TypedDict):
    rows: list[RoleRow]
    can_add: bool


class RoleFormOut(TypedDict):
    id: int | None
    name: str
    label: str
    permission_ids: list[int]
    cards: list[PermCard]
    builtin: bool
    user_count: int
    can_change: bool
    can_delete: bool
    is_new: bool


def _is_builtin(name: str) -> bool:
    return name in roles.ROLE_LABELS


def _label(name: str) -> str:
    return roles.ROLE_LABELS.get(name, name)


def _check(user: User, action: Action, obj: Group | None = None) -> None:
    """A role the user may not view is a 404 (the screen is hidden); a view the user may not do `action` on is a 403."""
    if not can(user, Group, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    if not can(user, Group, action, obj):
        raise PermissionDenied


def _row_or_404(pk: int) -> Group:
    row = Group.objects.filter(pk=pk).first()
    if row is None:
        raise Http404(NOT_FOUND_MESSAGE)
    return row


def permission_cards() -> list[PermCard]:
    """The business permissions grouped into one card per module, cards in card_rank order. One query for the
    permissions (the content types are already joined); no query per permission."""
    cards: dict[str, tuple[int, PermCard]] = {}
    for permission in permission_queryset():
        title = str(permission_group(permission))
        if title not in cards:
            cards[title] = (card_rank(permission), PermCard(label=title, items=[]))
        item = PermItem(id=permission.pk, label=str(permission_label(permission)), help=permission_help(permission))
        cards[title][1]["items"].append(item)
    return [card for _rank, card in sorted(cards.values(), key=lambda entry: entry[0])]


def _visible_ids() -> set[int]:
    """The ids the role editor can show and tick: permission_queryset(), one query."""
    return set(permission_queryset().values_list("pk", flat=True))


def list_roles(user: User) -> RoleListOut:
    """Every role group with its permission and user counts, from one annotated query."""
    _check(user, "view")
    groups = Group.objects.annotate(
        permission_count=Count("permissions", distinct=True),
        user_count=Count("user", distinct=True),
    ).order_by("name")
    return RoleListOut(
        rows=[
            RoleRow(
                id=group.pk,
                name=group.name,
                label=_label(group.name),
                permission_count=group.permission_count,
                user_count=group.user_count,
                builtin=_is_builtin(group.name),
            )
            for group in groups
        ],
        can_add=can(user, Group, "add"),
    )


def load_role(user: User, pk: int | None) -> RoleFormOut:
    """The form for one role, or the add form when pk is None (needs the add right)."""
    if pk is None:
        _check(user, "add")
        return RoleFormOut(
            id=None,
            name="",
            label="",
            permission_ids=[],
            cards=permission_cards(),
            builtin=False,
            user_count=0,
            can_change=can(user, Group, "change"),
            can_delete=False,
            is_new=True,
        )
    _check(user, "view")
    row = _row_or_404(pk)
    user_count = row.user_set.count()
    builtin = _is_builtin(row.name)
    return RoleFormOut(
        id=row.pk,
        name=row.name,
        label=_label(row.name),
        permission_ids=sorted(_visible_ids() & set(row.permissions.values_list("pk", flat=True))),
        cards=permission_cards(),
        builtin=builtin,
        user_count=user_count,
        can_change=can(user, Group, "change", row),
        can_delete=can(user, Group, "delete", row) and not builtin and user_count == 0,
        is_new=False,
    )


def _name_errors(name: str, row: Group | None) -> list[str]:
    if not name:
        return [NAME_REQUIRED_MESSAGE]
    if len(name) > NAME_MAX_LENGTH:
        return [NAME_TOO_LONG_MESSAGE]
    if row is not None and _is_builtin(row.name) and name != row.name:
        return [BUILTIN_RENAME_MESSAGE]
    taken = Group.objects.filter(name__iexact=name)
    if row is not None:
        taken = taken.exclude(pk=row.pk)
    if taken.exists():
        return [NAME_TAKEN_MESSAGE]
    return []


def save_role(user: User, pk: int | None, name: str, permission_ids: list[int]) -> SaveResult:
    """Save one role. pk None adds a role (needs the add right), a pk edits one (needs the change right). The name is
    trimmed, required, at most 150 characters and unique without case. The permissions are set to exactly the given
    ids, which must all be in permission_queryset(). A refused save answers ok False and writes nothing. A saved
    change writes one Django admin LogEntry for the saving user."""
    row = None if pk is None else _row_or_404(pk)
    _check(user, "add" if row is None else "change", row)

    clean_name = name.strip()
    field_errors: dict[str, list[str]] = {}
    name_errors = _name_errors(clean_name, row)
    if name_errors:
        field_errors["name"] = name_errors

    wanted = set(permission_ids)
    allowed = set(permission_queryset().filter(pk__in=wanted).values_list("pk", flat=True))
    if wanted - allowed:
        field_errors["permission_ids"] = [PERMISSION_INVALID_MESSAGE]
    elif not user.is_superuser and _changes_beyond_actor(user, row, allowed):
        field_errors["permission_ids"] = [ESCALATION_MESSAGE]

    if field_errors:
        return SaveResult(ok=False, id=None, form_errors=[], field_errors=field_errors)

    with transaction.atomic():
        if row is None:
            group = Group.objects.create(name=clean_name)
            message = json.dumps([{"added": {}}], ensure_ascii=False)
            flag = ADDITION
        else:
            group = row
            changed = ["permissions"]
            if clean_name != group.name:
                changed.insert(0, "name")
                group.name = clean_name
                group.save(update_fields=["name"])
            message = json.dumps([{"changed": {"fields": changed}}], ensure_ascii=False)
            flag = CHANGE
        # Permissions the picker cannot show (hidden default perms and internal apps) are kept: only the ticked
        # business permissions change. Keeping them is the controller's ruling (progress.md, 2026-12-02).
        hidden_kept = set(group.permissions.values_list("pk", flat=True)) - _visible_ids() if row is not None else set()
        group.permissions.set(hidden_kept | allowed)
        LogEntry.objects.log_actions(user.pk, [group], flag, message, single_object=True)
    return SaveResult(ok=True, id=group.pk, form_errors=[], field_errors={})


def _changes_beyond_actor(user: User, row: Group | None, wanted: set[int]) -> bool:
    """True when a non-superuser would add or remove a permission they do not hold themself. An id that stays as it is
    is not a change, so a role keeps the permissions its actor cannot see."""
    current = set() if row is None else set(row.permissions.values_list("pk", flat=True)) & _visible_ids()
    changed = current ^ wanted
    if not changed:
        return False
    held = user.get_all_permissions()
    for perm in Permission.objects.filter(pk__in=changed).select_related("content_type"):
        if f"{perm.content_type.app_label}.{perm.codename}" not in held:
            return True
    return False


def delete_role(user: User, pk: int) -> None:
    """Delete one role. Built-in roles, roles that still have users and roles that another row still protects (PROTECT,
    e.g. a checklist template task's owner) are refused (PermissionDenied). The log line is written before the delete,
    in the same transaction, so a failed delete leaves no line behind."""
    row = _row_or_404(pk)
    _check(user, "delete", row)
    if _is_builtin(row.name):
        raise PermissionDenied(BUILTIN_DELETE_MESSAGE)
    if row.user_set.exists():
        raise PermissionDenied(HAS_USERS_DELETE_MESSAGE)
    try:
        with transaction.atomic():
            LogEntry.objects.log_actions(user.pk, [row], DELETION, "", single_object=True)
            row.delete()
    except ProtectedError as error:
        # A PROTECT reference (today: a checklist template task's owner). The atomic block rolled the log line back.
        raise PermissionDenied(CHECKLIST_OWNER_DELETE_MESSAGE) from error
