"""Request-free services for the admin panel. This file holds the form half (load_form, save_form, delete_row) and the
list half (list_page). Every call takes a User and plain values, never an HttpRequest. Rights come from
adminpanel.rights (the model's rule in adminpanel/rules.py)."""

import json
from typing import Any, TypedDict

from accounts.models import User
from django import forms
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Model, Q, QuerySet
from django.forms import modelform_factory
from django.http import Http404
from django.utils.text import capfirst
from employees.access import visible_employees

from adminpanel import audit
from adminpanel.fields import (
    FieldMeta,
    Kind,
    _kind_of_model_field,
    _value_text,
    fields_of,
    readonly_fields_of,
    related_text,
)
from adminpanel.models import ADDITION, CHANGE, DELETION
from adminpanel.registry import AdminSpec
from adminpanel.rights import NOT_FOUND_MESSAGE, can, spec_for

ADD_TITLE = "Шинээр нэмэх"
SINGLETON_PK = 1
LIST_PAGE_SIZE = 50
BOOL_TRUE = "Тийм"
BOOL_FALSE = "Үгүй"


class FormOut(TypedDict):
    id: int | None
    title: str
    fields: list[FieldMeta]
    can_change: bool
    can_delete: bool
    is_new: bool


class SaveResult(TypedDict):
    ok: bool
    id: int | None
    form_errors: list[str]
    field_errors: dict[str, list[str]]


def load_form(user: User, slug: str, pk: int | None) -> FormOut:
    """The form for one record, or the add form when pk is None. A singleton ignores pk and loads its one row; with no
    row yet it is the add form. A pk that names no row is a 404, and the add form needs the add right."""
    spec = spec_for(user, slug, "view")
    row = _existing(spec, user, pk)
    if row is None:
        spec_for(user, slug, "add")
        return FormOut(
            id=None,
            title=ADD_TITLE,
            fields=fields_of(_form_class(spec)(), spec, readonly=False),
            can_change=can(user, spec.model, "change"),
            can_delete=False,
            is_new=True,
        )
    can_change = can(user, spec.model, "change", row)
    if can_change:
        fields = fields_of(_form_class(spec)(instance=row), spec, readonly=False)
    else:
        fields = readonly_fields_of(spec, row)
    return FormOut(
        id=row.pk,
        title=str(row),
        fields=fields,
        can_change=can_change,
        can_delete=can(user, spec.model, "delete", row),
        is_new=False,
    )


def save_form(user: User, slug: str, pk: int | None, values: dict[str, str]) -> SaveResult:
    """Save one record. pk None is an add (needs the add right; a singleton that already has its row is refused), a
    pk is an edit (needs the change right). An invalid form answers ok False and writes nothing. Every saved change
    writes one audit row (AdminAction) for the saving user."""
    is_add = pk is None
    spec = spec_for(user, slug, "add" if is_add else "change")
    row = None if is_add else _existing(spec, user, pk)
    if row is not None and not can(user, spec.model, "change", row):
        raise PermissionDenied

    form_class = _form_class(spec)
    form = form_class(data=_bound_data(form_class, spec, values), instance=row if row is not None else spec.model())
    if not form.is_valid():
        return SaveResult(
            ok=False,
            id=None,
            form_errors=[str(message) for message in form.non_field_errors()],
            field_errors={
                name: [str(message) for message in messages]
                for name, messages in form.errors.items()
                if name != NON_FIELD_ERRORS
            },
        )

    with transaction.atomic():
        obj = form.save(commit=False)
        if is_add and spec.singleton:
            obj.pk = SINGLETON_PK
        obj.save(force_insert=is_add)
        form.save_m2m()
        audit.log_action(user, obj, ADDITION if is_add else CHANGE, audit.change_message(form, is_add))
    return SaveResult(ok=True, id=obj.pk, form_errors=[], field_errors={})


def delete_row(user: User, slug: str, pk: int) -> None:
    """Delete one record. Only the rights gate and the delete: no admin model in the panel allows deletion yet."""
    spec = spec_for(user, slug, "delete")
    row = spec.model.objects.filter(pk=pk).first()
    if row is None:
        raise Http404(NOT_FOUND_MESSAGE)
    if not can(user, spec.model, "delete", row):
        raise PermissionDenied
    # The log entry is written before the delete (Django sets the pk to None on delete) and in the same transaction,
    # so a failed delete leaves no log line behind.
    with transaction.atomic():
        audit.log_action(user, row, DELETION, "")
        row.delete()


def _form_class(spec: AdminSpec) -> type[forms.ModelForm]:  # type: ignore[type-arg]
    return modelform_factory(spec.model, fields=spec.fields)


def base_queryset(spec: AdminSpec, user: User) -> QuerySet[Any]:
    """The rows of `spec` that `user` may see, read the way the list and the form both read them: foreign keys selected
    with their rows (so no query per row and no lazy load), the spec's deferred fields left out, and only the rows whose
    employee is in the user's visible employees when the spec has a person scope."""
    queryset: QuerySet[Any] = spec.model.objects.all()
    related = [
        field.name
        for name in dict.fromkeys((*spec.columns, *spec.fields))
        if (field := spec.model._meta.get_field(name)).many_to_one
    ]
    if related:
        queryset = queryset.select_related(*related)
    if spec.defer:
        queryset = queryset.defer(*spec.defer)
    if spec.employee_scope:
        queryset = queryset.filter(**{f"{spec.employee_scope}__in": visible_employees(user)})
    return queryset


def _existing(spec: AdminSpec, user: User, pk: int | None) -> Model | None:
    """The row a pk names, or None for an add. A singleton has one row and ignores pk: its row is the one that exists,
    and a pk given for a singleton with no row is a stale pk (404). A row outside the user's person scope is a 404 too.
    """
    if spec.singleton:
        row = base_queryset(spec, user).order_by("pk").first()
        if row is None and pk is not None:
            raise Http404(NOT_FOUND_MESSAGE)
        return row
    if pk is None:
        return None
    row = base_queryset(spec, user).filter(pk=pk).first()
    if row is None:
        raise Http404(NOT_FOUND_MESSAGE)
    return row


def _bound_data(form_class: type[forms.ModelForm], spec: AdminSpec, values: dict[str, str]) -> dict[str, str]:  # type: ignore[type-arg]
    """The POST-style data for the form. Checkboxes arrive as "true"/"false" and become "on" or are left out, as a
    browser posts them. Names outside spec.fields are ignored."""
    data: dict[str, str] = {}
    for name in spec.fields:
        raw = values.get(name, "")
        if isinstance(form_class.base_fields[name], forms.BooleanField):
            if raw in ("true", "on"):
                data[name] = "on"
        else:
            data[name] = raw
    return data


class ColumnMeta(TypedDict):
    name: str
    label: str
    kind: Kind


class RowOut(TypedDict):
    id: int
    cells: list[str]


class ListOut(TypedDict):
    slug: str
    label: str
    columns: list[ColumnMeta]
    rows: list[RowOut]
    page: int
    pages: int
    total: int
    q: str
    can_add: bool
    can_change: bool
    searchable: bool


def list_page(user: User, slug: str, q: str = "", page: int = 1) -> ListOut:
    """One page of a model's list, 50 rows at a time. `q` is a case-insensitive contains over the spec's search fields
    (OR-ed); a model with no search fields ignores it. An out-of-range page is clamped to the last page, and a list
    with no rows is one empty page. Cells are built from the rows already loaded: no query per row."""
    spec = spec_for(user, slug, "view")
    text = q.strip()
    queryset = base_queryset(spec, user)
    if text and spec.search:
        condition = Q()
        for name in spec.search:
            condition |= Q(**{f"{name}__icontains": text})
        queryset = queryset.filter(condition)
    queryset = queryset.order_by(*(spec.ordering or ("-pk",)))
    paginator = Paginator(queryset, LIST_PAGE_SIZE)
    # A page below 1 is the first page (get_page would send 0 or a negative number to the last page).
    page_obj = paginator.get_page(max(page, 1))
    # Kind and choice labels are worked out once per column, not once per cell.
    columns = []
    for name in spec.columns:
        field = spec.model._meta.get_field(name)
        columns.append((field, _kind_of_model_field(field), dict(field.flatchoices)))
    return ListOut(
        slug=spec.slug,
        label=spec.label,
        columns=[
            ColumnMeta(name=field.name, label=capfirst(str(field.verbose_name)), kind=kind)
            for field, kind, _labels in columns
        ],
        rows=[
            RowOut(
                id=row.pk,
                cells=[_list_cell(row, field, kind, labels) for field, kind, labels in columns],
            )
            for row in page_obj.object_list
        ],
        page=page_obj.number,
        pages=paginator.num_pages,
        total=paginator.count,
        q=text,
        can_add=can(user, spec.model, "add"),
        can_change=can(user, spec.model, "change"),
        searchable=bool(spec.search),
    )


def _list_cell(row: Model, field: Any, kind: Kind, labels: dict[Any, Any]) -> str:
    """One list cell: a foreign key shows the related row's text (fields.related_text), any other column its value."""
    if field.many_to_one:
        return related_text(row, field)
    return _cell_text(kind, labels, getattr(row, field.attname))


def _cell_text(kind: Kind, labels: dict[Any, Any], raw: Any) -> str:
    """One list cell as text, from the column's kind and its choice labels (both worked out once per column): a choice
    shows its label, a boolean is Тийм/Үгүй, a date or datetime is ISO text, JSON is one compact line, and an empty
    value is an empty string."""
    if raw is None:
        return ""
    if kind == "choice":
        return str(labels.get(raw, raw))
    if kind == "checkbox":
        return BOOL_TRUE if raw else BOOL_FALSE
    if kind == "json":
        return json.dumps(raw, ensure_ascii=False)
    return _value_text(raw, kind)
