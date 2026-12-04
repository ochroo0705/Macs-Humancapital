"""Request-free services for the reference lists of the admin panel: departments and positions. Both are production list
tables with an HR extension row that holds the `active` flag. This file holds the list half (list_reference), the save
half (save_reference) and the delete half (delete_reference). Every call takes a User and plain values, never an
HttpRequest. Rights come from adminpanel.rights (the model's ReferenceAdmin: ordinary model permissions)."""

from typing import Any, Literal, TypedDict

from accounts.models import User
from django import forms
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.admin.utils import construct_change_message
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied
from django.db import transaction
from django.db.models import Model, Q
from django.forms import modelform_factory
from django.http import Http404
from employees.models import Department, DepartmentExt, Position, PositionExt
from employees.services import macs_writes
from employees.services.macs_writes import ListEntryInUse
from lists.usage import referenced_pks
from macs.dialect import search_match

from adminpanel.rights import NOT_FOUND_MESSAGE, can
from adminpanel.service import SaveResult

Kind = Literal["departments", "positions"]

# The kind -> (production model, its HR extension model, the extension's link field to the model).
_KINDS: dict[str, tuple[type[Model], type[Model], str]] = {
    "departments": (Department, DepartmentExt, "department"),
    "positions": (Position, PositionExt, "position"),
}


class RefRow(TypedDict):
    id: int
    name: str
    active: bool
    used: bool


class RefList(TypedDict):
    rows: list[RefRow]
    can_add: bool
    can_change: bool
    can_delete: bool


class DeleteResult(TypedDict):
    ok: bool
    form_errors: list[str]


class _ReferenceForm(forms.ModelForm):  # type: ignore[type-arg]
    """The name, and the HR `active` flag that lives on the extension row (as ReferenceAdmin's form)."""

    active = forms.BooleanField(label="Идэвхтэй", required=False, initial=True)


def _entry_kind(kind: str) -> tuple[type[Model], type[Model], str]:
    """The model, extension model and link for `kind`; an unknown kind is a 404 (the screen does not exist)."""
    entry = _KINDS.get(kind)
    if entry is None:
        raise Http404(NOT_FOUND_MESSAGE)
    return entry


def _check(user: User, model: type[Model], action: Literal["view", "add", "change"], obj: Model | None = None) -> None:
    """A model the user may not view is a 404 (the screen is hidden); a view the user may not do `action` on is a
    403."""
    if not can(user, model, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    if action != "view" and not can(user, model, action, obj):
        raise PermissionDenied


def _may_delete(user: User, model: type[Model]) -> bool:
    """The model's delete right. ReferenceAdmin.has_delete_permission answers False without a row, and with a row also
    asks whether the row is in use; the in-use answer is given by macs_writes.delete_list_entry (ListEntryInUse), so
    only the model right is read here. The Django permission is the same one ModelAdmin checks first."""
    if not can(user, model, "view"):
        return False
    return user.has_perm(f"{model._meta.app_label}.delete_{model._meta.model_name}")


def _row_or_404(model: type[Model], pk: int) -> Any:
    row = model.objects.filter(pk=pk).first()
    if row is None:
        raise Http404(NOT_FOUND_MESSAGE)
    return row


def _is_active(entry: Any) -> bool:
    """The HR flag of one row. A row with no extension row is not active, as ReferenceAdmin.is_active shows it."""
    ext = getattr(entry, "ext", None)
    return bool(ext and ext.active)


def list_reference(user: User, kind: Kind, q: str = "", active: str = "") -> RefList:
    """Every entry of `kind`, ordered by name. `q` is a case-insensitive contains over the name; `active` filters as the
    Django list filter ("1" or "0"; "" for all). `used` says whether some other table points at the entry; it is read
    with one catalogue read and one query for the whole list, not one per row."""
    model, ext_model, _link = _entry_kind(kind)
    _check(user, model, "view")
    queryset = model.objects.select_related("ext").order_by("name")
    text = q.strip()
    if text:
        queryset = queryset.filter(search_match(text, "name", icase=True))
    if active == "1":
        queryset = queryset.filter(ext__active=True)
    elif active == "0":
        queryset = queryset.filter(Q(ext__active=False) | Q(ext__isnull=True))
    entries = list(queryset)
    used = referenced_pks(model, [entry.pk for entry in entries], exclude_tables=[ext_model._meta.db_table])
    return RefList(
        rows=[
            RefRow(id=entry.pk, name=entry.name or "", active=_is_active(entry), used=entry.pk in used)
            for entry in entries
        ],
        can_add=can(user, model, "add"),
        can_change=can(user, model, "change"),
        can_delete=_may_delete(user, model),
    )


def _save_production(kind: str, name: str, obj: Any) -> Any:
    if kind == "departments":
        return macs_writes.save_department(name, department=obj)
    return macs_writes.save_position(name, position=obj)


def save_reference(user: User, kind: Kind, pk: int | None, name: str, active: bool) -> SaveResult:
    """Save one entry. pk None adds one (needs the add right); a pk renames it and sets its flag (needs the view and the
    change right, else 404 or 403). A refused form answers ok False and writes nothing. Inside one transaction the
    production row is saved through macs_writes and its extension row takes `active`, as ReferenceAdmin.save_model.
    One Django admin LogEntry is written for the saving user."""
    model, ext_model, link = _entry_kind(kind)
    is_add = pk is None
    if is_add:
        _check(user, model, "add")
        row: Any = None
    else:
        _check(user, model, "view")
        row = _row_or_404(model, pk)
        _check(user, model, "change", row)

    form_class = modelform_factory(model, form=_ReferenceForm, fields=["name"])
    form = form_class(
        data={"name": name, "active": "on" if active else ""},
        instance=model() if row is None else row,
        initial=None if row is None else {"active": _is_active(row)},
    )
    if not form.is_valid():
        return SaveResult(
            ok=False,
            id=None,
            form_errors=[str(message) for message in form.non_field_errors()],
            field_errors={
                field: [str(message) for message in messages]
                for field, messages in form.errors.items()
                if field != NON_FIELD_ERRORS
            },
        )

    with transaction.atomic():
        saved = _save_production(kind, form.cleaned_data["name"], row)
        ext_model.objects.update_or_create(**{link: saved}, defaults={"active": form.cleaned_data["active"]})
        LogEntry.objects.log_actions(
            user.pk,
            [saved],
            ADDITION if is_add else CHANGE,
            construct_change_message(form, None, is_add),
            single_object=True,
        )
    return SaveResult(ok=True, id=saved.pk, form_errors=[], field_errors={})


def _delete_production(kind: str, obj: Any) -> None:
    if kind == "departments":
        macs_writes.delete_department(obj)
    else:
        macs_writes.delete_position(obj)


def delete_reference(user: User, kind: Kind, pk: int) -> DeleteResult:
    """Delete one entry with its extension row. Needs the view and the model's delete right (404 or 403). An entry a
    row still points at is refused as ok False with ListEntryInUse's own message, and the row stays. The log line is
    written before the delete, in the same transaction, so a refused delete leaves no log line behind."""
    model, _ext_model, _link = _entry_kind(kind)
    if not can(user, model, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    if not _may_delete(user, model):
        raise PermissionDenied
    row = _row_or_404(model, pk)
    try:
        with transaction.atomic():
            LogEntry.objects.log_actions(user.pk, [row], DELETION, "", single_object=True)
            _delete_production(kind, row)
    except ListEntryInUse as error:
        return DeleteResult(ok=False, form_errors=[str(error)])
    return DeleteResult(ok=True, form_errors=[])
