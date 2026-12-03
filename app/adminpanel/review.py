"""The review lists of the admin panel: the assistant's questions and corrections, the verified-query queue, saved
tables and the MCP tokens and call log. review_list is the one service; it mirrors adminpanel.service.list_page. Rights
come from each model's ModelAdmin (adminpanel.rights). Cells are text built from rows already loaded: no query per row.

A row's `flags` are machine-readable marks the page can style: "name" (a question names an employee), "salary" (the
answer used salary data), "inactive" (a correction switched off) and "revoked" (a token revoked)."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypedDict

from accounts.models import User
from assistant import learning
from assistant.entries import ENTRY_BY_KEY
from assistant.models import HelpExample, HelpQuestion, VerifiedQuery, VerifiedStatus
from assistant.review import (
    NAME_FLAG_TEXT,
    ActionResult,
    activate_examples,
    approve_rows,
    deactivate_examples,
    entry_title_text,
    export_examples,
    reject_rows,
    short_text,
)
from django.contrib.admin.models import CHANGE, LogEntry
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import models, transaction
from django.db.models import Exists, Model, OuterRef, Q, QuerySet
from django.http import Http404
from django.utils.text import capfirst
from hr_mcp.models import McpToken
from hr_mcp.tokens import revoke

from adminpanel.fields import Kind, _kind_of_model_field
from adminpanel.registry import ACTIONS, REVIEW, ReviewSpec
from adminpanel.rights import NOT_FOUND_MESSAGE, can
from adminpanel.service import LIST_PAGE_SIZE, _cell_text

# A row action takes at most this many ids (explicit ids only, no "all matching" branch).
MAX_ROW_ACTION_IDS = 200
_TOO_MANY_IDS = "Нэг удаад дээд тал нь 200 мөр сонгоно уу."
_NO_IDS = "Нэг ч мөр сонгоогүй байна."

# Labels for foreign keys that have no verbose name in their model (Django would show them in English).
_LABELS = {
    "created_by": "Үүсгэсэн хүн",
    "proposed_by": "Санал болгосон хүн",
    "reviewed_by": "Шалгасан хүн",
}
# Columns with no model field behind them: label and kind, the cell is built in _computed_cell.
_COMPUTED: dict[str, tuple[str, Kind]] = {
    "name_flag": ("Анхааруулга", "text"),
    "corrected": ("Засварласан", "checkbox"),
    "usage": ("Хэрэглээ", "text"),
    "entry_title": ("Зөв хариулт", "text"),
    "source": ("Эх асуулт", "text"),
}
BOOL_CHOICES = (("true", "Тийм"), ("false", "Үгүй"))
STATE_CHOICES = (("active", "Идэвхтэй"), ("revoked", "Цуцалсан"))


class ColumnMeta(TypedDict):
    name: str
    label: str
    kind: Kind


class FilterChoice(TypedDict):
    value: str
    label: str


class FilterMeta(TypedDict):
    name: str
    label: str
    choices: list[FilterChoice]


class ActionMeta(TypedDict):
    name: str
    label: str
    confirm: str


class RowOut(TypedDict):
    id: int
    cells: list[str]
    flags: list[str]


class ReviewListOut(TypedDict):
    slug: str
    label: str
    columns: list[ColumnMeta]
    filters: list[FilterMeta]
    rows: list[RowOut]
    page: int
    pages: int
    total: int
    q: str
    filter_values: dict[str, str]
    actions: list[ActionMeta]
    can_add: bool


def review_list(
    user: User, slug: str, q: str = "", filter_values: dict[str, str] | None = None, page: int = 1
) -> ReviewListOut:
    """One page of a review list, 50 rows at a time. `q` is a case-insensitive contains over the spec's search fields
    (OR-ed). A filter is applied only when its name is in the spec; an unknown value gives zero rows, never an error.
    An out-of-range page is clamped to the last page. Only the actions the user holds the right for are listed."""
    spec = _spec_for(user, slug)
    values = filter_values or {}
    text = _clean(q)
    queryset = _base_queryset(spec)
    applied: dict[str, str] = {}
    for name in spec.filters:
        value = _clean(values.get(name, ""))
        if value:
            applied[name] = value
            queryset = _apply_filter(spec, queryset, name, value)
    if text and spec.search:
        condition = Q()
        for name in spec.search:
            condition |= Q(**{f"{name}__icontains": text})
        queryset = queryset.filter(condition)
    ordering = spec.ordering or spec.model._meta.ordering or ("-pk",)
    queryset = queryset.order_by(*ordering, "pk")
    paginator = Paginator(queryset, LIST_PAGE_SIZE)
    # A page below 1 is the first page (get_page would send 0 or a negative number to the last page).
    page_obj = paginator.get_page(max(page, 1))
    names = learning.employee_names() if spec.model is HelpQuestion else set()
    used = learning.used_example_ids() if "usage" in spec.columns else set()
    columns = _columns(spec)
    return ReviewListOut(
        slug=spec.slug,
        label=spec.label,
        columns=[ColumnMeta(name=name, label=label, kind=kind) for name, label, kind, _cell in columns],
        filters=[_filter_meta(spec, name) for name in spec.filters],
        rows=[
            RowOut(
                id=row.pk,
                cells=[cell(row, names, used) for _name, _label, _kind, cell in columns],
                flags=_flags(spec, row, names),
            )
            for row in page_obj.object_list
        ],
        page=page_obj.number,
        pages=paginator.num_pages,
        total=paginator.count,
        q=text,
        filter_values=applied,
        actions=[
            ActionMeta(name=action.name, label=action.label, confirm=action.confirm)
            for action in (ACTIONS[name] for name in spec.actions)
            if can(user, spec.model, action.permission)
        ],
        can_add=bool(spec.can_add_slug and can(user, REVIEW[spec.can_add_slug].model, "add")),
    )


def _clean(text: str) -> str:
    """Text as a query may take it: NUL characters are dropped (PostgreSQL refuses them with a DataError, a 500),
    then the ends are trimmed."""
    return text.replace("\x00", "").strip()


def _spec_for(user: User, slug: str) -> ReviewSpec:
    """The review spec for `slug` when the user may view its model; otherwise a 404 (the screen is hidden)."""
    spec = REVIEW.get(slug)
    if spec is None or not can(user, spec.model, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    return spec


def _base_queryset(spec: ReviewSpec) -> QuerySet[Any]:
    """The rows before filters: foreign keys selected in the same query, and `corrected` annotated once for a page."""
    queryset = spec.model.objects.all()
    fk_names = [
        name
        for name in spec.columns
        if name not in _COMPUTED and isinstance(spec.model._meta.get_field(name), models.ForeignKey)
    ]
    if fk_names:
        queryset = queryset.select_related(*fk_names)
    if "corrected" in spec.columns and spec.model is HelpQuestion:
        queryset = queryset.annotate(corrected=Exists(HelpExample.objects.filter(source=OuterRef("pk"), active=True)))
    return queryset


def _apply_filter(spec: ReviewSpec, queryset: QuerySet[Any], name: str, value: str) -> QuerySet[Any]:
    """Narrow the rows by one filter. A value that matches no choice gives an empty queryset."""
    if name == "state":
        if value == "active":
            return queryset.filter(revoked_at__isnull=True)
        if value == "revoked":
            return queryset.filter(revoked_at__isnull=False)
        return queryset.none()
    field = spec.model._meta.get_field(name)
    if isinstance(field, models.BooleanField):
        if value == "true":
            return queryset.filter(**{name: True})
        if value == "false":
            return queryset.filter(**{name: False})
        return queryset.none()
    return queryset.filter(**{name: value})


def _filter_meta(spec: ReviewSpec, name: str) -> FilterMeta:
    """The filter's label and its choices: a state, a boolean and a choice field have fixed choices; any other field
    lists the values its rows hold (one query per such filter)."""
    if name == "state":
        return FilterMeta(name=name, label="Төлөв", choices=_choices(STATE_CHOICES))
    field = spec.model._meta.get_field(name)
    label = capfirst(str(field.verbose_name))
    if isinstance(field, models.BooleanField):
        return FilterMeta(name=name, label=label, choices=_choices(BOOL_CHOICES))
    if field.choices:
        return FilterMeta(name=name, label=label, choices=_choices(field.flatchoices))
    values = spec.model.objects.exclude(**{name: ""}).order_by(name).values_list(name, flat=True).distinct()
    choices = [
        FilterChoice(value=str(value), label=_entry_label(str(value)) if name == "entry" else str(value))
        for value in values
    ]
    return FilterMeta(name=name, label=label, choices=choices)


def _choices(pairs: Any) -> list[FilterChoice]:
    return [FilterChoice(value=str(value), label=str(label)) for value, label in pairs]


def _entry_label(key: str) -> str:
    """The help entry's title for its key; a key no entry has any more is shown as it is."""
    entry = ENTRY_BY_KEY.get(key)
    return entry.title if entry else key


def _columns(spec: ReviewSpec) -> list[tuple[str, str, Kind, Any]]:
    """Name, label, kind and cell builder for each column, worked out once per call (not once per cell)."""
    out: list[tuple[str, str, Kind, Any]] = []
    for name in spec.columns:
        if name in _COMPUTED:
            label, kind = _COMPUTED[name]
            out.append((name, label, kind, _computed_cell(name)))
            continue
        field = spec.model._meta.get_field(name)
        label = _LABELS.get(name) or capfirst(str(field.verbose_name))
        if isinstance(field, models.ForeignKey):
            out.append((name, label, "text", _related_cell(name)))
        elif name == "not_applied":
            out.append((name, label, "text", _short_cell(name)))
        else:
            kind = _kind_of_model_field(field)
            labels = dict(field.flatchoices)
            out.append((name, label, kind, _value_cell(name, kind, labels)))
    return out


def _value_cell(name: str, kind: Kind, labels: dict[Any, Any]) -> Any:
    def cell(row: Any, names: set[str], used: set[int]) -> str:
        return _cell_text(kind, labels, getattr(row, name))

    return cell


def _related_cell(name: str) -> Any:
    def cell(row: Any, names: set[str], used: set[int]) -> str:
        related = getattr(row, name)
        return "" if related is None else str(related)

    return cell


def _short_cell(name: str) -> Any:
    """The parts the answer could not use, cut for the list (see `assistant.review.short_text`)."""

    def cell(row: Any, names: set[str], used: set[int]) -> str:
        return short_text(getattr(row, name) or "")

    return cell


def _computed_cell(name: str) -> Any:
    if name == "name_flag":

        def name_flag(row: Any, names: set[str], used: set[int]) -> str:
            return NAME_FLAG_TEXT if learning.name_hits(row.question, names) else ""

        return name_flag
    if name == "corrected":

        def corrected(row: Any, names: set[str], used: set[int]) -> str:
            return _cell_text("checkbox", {}, bool(getattr(row, "corrected", False)))

        return corrected
    if name == "usage":

        def usage(row: Any, names: set[str], used: set[int]) -> str:
            return learning.usage_label(row, used)

        return usage
    if name == "entry_title":

        def entry_title(row: Any, names: set[str], used: set[int]) -> str:
            return entry_title_text(row)

        return entry_title

    def source(row: Any, names: set[str], used: set[int]) -> str:
        return f"Асуулт #{row.source_id}" if row.source_id else "—"

    return source


def _flags(spec: ReviewSpec, row: Any, names: set[str]) -> list[str]:
    flags: list[str] = []
    if spec.model is HelpQuestion:
        if learning.name_hits(row.question, names):
            flags.append("name")
        if row.salary_flag:
            flags.append("salary")
    elif spec.model is HelpExample and not row.active:
        flags.append("inactive")
    elif spec.slug == "mcp-tokens" and row.revoked_at is not None:
        flags.append("revoked")
    return flags


@dataclass(frozen=True)
class _Write:
    """One row action that changes rows. `pending` selects the rows it may change, `changed` the rows that look changed
    once it has run; the difference is what gets a LogEntry. `run` is the request-free core (assistant.review)."""

    model: type[Model]
    pending: Q
    changed: Q
    run: Callable[[User, list[int]], ActionResult]


def _revoke_tokens(_reviewer: User, ids: list[int]) -> ActionResult:
    """Revoke each token in `ids` that is not revoked yet, one save per token. A second call revokes nothing."""
    done = 0
    for token in McpToken.objects.filter(pk__in=ids, revoked_at__isnull=True):
        revoke(token)
        done += 1
    return {"done": done, "skipped": 0, "refused": []}


_WRITES: dict[str, _Write] = {
    "approve": _Write(
        VerifiedQuery,
        Q(status=VerifiedStatus.PROPOSED),
        Q(status=VerifiedStatus.APPROVED),
        lambda reviewer, ids: approve_rows(reviewer, ids),
    ),
    "reject": _Write(
        VerifiedQuery,
        Q(status=VerifiedStatus.PROPOSED),
        Q(status=VerifiedStatus.REJECTED),
        lambda reviewer, ids: reject_rows(reviewer, ids),
    ),
    "activate": _Write(HelpExample, Q(active=False), Q(active=True), lambda _reviewer, ids: activate_examples(ids)),
    "deactivate": _Write(HelpExample, Q(active=True), Q(active=False), lambda _reviewer, ids: deactivate_examples(ids)),
    "revoke": _Write(McpToken, Q(revoked_at__isnull=True), Q(revoked_at__isnull=False), _revoke_tokens),
}


def run_action(user: User, slug: str, action: str, ids: list[int]) -> ActionResult:
    """Run one row action on the rows in `ids` and answer {done, skipped, refused}. Export is not a row write: it is
    `export_action`, so it is a 404 here.

    Rights: the list must be visible (404 otherwise), the action must be one the list names (404), and the user must
    hold the right the Django action declares (PermissionDenied, nothing written). Each row changed gets one Django
    admin LogEntry for the acting user. Explicit ids only: none or more than 200 is a ValidationError."""
    spec = _spec_for(user, slug)
    if action not in spec.actions or action == "export":
        raise Http404(NOT_FOUND_MESSAGE)
    definition = ACTIONS[action]
    if not can(user, spec.model, definition.permission):
        raise PermissionDenied
    _check_ids(ids)
    write = _WRITES[action]
    # The row saves and their LogEntry rows commit or roll back together, as Django's change view does.
    with transaction.atomic():
        pending = list(write.model.objects.filter(pk__in=ids).filter(write.pending).values_list("pk", flat=True))
        result = write.run(user, ids)
        if pending:
            for row in write.model.objects.filter(pk__in=pending).filter(write.changed).order_by("pk"):
                LogEntry.objects.log_actions(user.pk, [row], CHANGE, f"Үйлдэл: {definition.label}", single_object=True)
    return result


def export_action(user: User, slug: str, ids: list[int]) -> tuple[str, bytes]:
    """The rows in `ids` as the file the list exports (the JSON of the corrections, see assistant.review). Needs only
    the view right; a list that names no export action is a 404."""
    spec = _spec_for(user, slug)
    if "export" not in spec.actions:
        raise Http404(NOT_FOUND_MESSAGE)
    if not can(user, spec.model, ACTIONS["export"].permission):
        raise PermissionDenied
    _check_ids(ids)
    return export_examples(ids)


def _check_ids(ids: list[int]) -> None:
    """Explicit ids only: at least one, at most MAX_ROW_ACTION_IDS. Anything else is refused before any row is read."""
    if not ids:
        raise ValidationError(_NO_IDS)
    if len(ids) > MAX_ROW_ACTION_IDS:
        raise ValidationError(_TOO_MANY_IDS)
