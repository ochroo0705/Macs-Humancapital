"""The order template service of the admin panel: the list of the six order types, the editor page, the save, the reset,
the upload, the preview and the download. Request-free: every call takes a User and plain values, never an HttpRequest.

The document rules live in employees.services.order_template_admin (Task 1 of the step 7f plan); this module adds the
rights. Rights come from the order template rule in adminpanel/rules.py
(through adminpanel.rights): a template the user may not view is a
404 (the screen is hidden); a view the user may not change is a PermissionDenied (403) on save, reset and upload.
The preview and the download need only the view right.
"""

from typing import IO, Any, Literal, TypedDict

from accounts.models import User
from django.core.exceptions import PermissionDenied
from django.http import Http404
from employees.models import CompanySettings, OrderTemplate, OrderType
from employees.services import order_docs
from employees.services import order_template_admin as svc

from adminpanel.rights import NOT_FOUND_MESSAGE, can

SOURCE_OWN = "Өөрийн файл"
SOURCE_STARTER = "Анхдагч (стандарт)"


class TemplateRow(TypedDict):
    id: int
    order_type: int
    label: str
    source: str
    needed: bool
    letterhead: bool
    updated_at: str


class TemplateList(TypedDict):
    rows: list[TemplateRow]
    can_change: bool


class EditorPage(TypedDict):
    id: int
    label: str
    doc: dict[str, Any] | None
    fields: list[dict[str, Any]]
    panel_groups: list[dict[str, Any]]
    other_fields: list[dict[str, Any]]
    updated_at: str
    can_change: bool
    show_letterhead: bool
    uses_starter: bool
    letterhead: dict[str, Any]
    employee_choices: list[dict[str, Any]]


def _check_view(user: User, row: OrderTemplate | None = None) -> None:
    if not can(user, OrderTemplate, "view", row):
        raise Http404(NOT_FOUND_MESSAGE)


def _check_change(user: User, row: OrderTemplate) -> None:
    _check_view(user, row)
    if not can(user, OrderTemplate, "change", row):
        raise PermissionDenied


def _row_or_404(pk: int) -> OrderTemplate:
    row = OrderTemplate.objects.filter(pk=pk).first()
    if row is None:
        raise Http404(NOT_FOUND_MESSAGE)
    return row


def _letterhead_on(row: OrderTemplate) -> bool:
    """The rule of OrderTemplate.letterhead_on, applied to the row already in hand (no query per row). No file means the
    bundled starter, which always has the letterhead; an uploaded file has the stored switch."""
    return True if not row.file else bool(row.show_letterhead)


def list_order_templates(user: User) -> TemplateList:
    """One row per order type, from one query. The six rows are created the first time they are missing."""
    _check_view(user)
    rows = list(OrderTemplate.objects.order_by("order_type"))
    if len(rows) < len(OrderType.values):
        OrderTemplate.ensure_all()
        rows = list(OrderTemplate.objects.order_by("order_type"))
    company = CompanySettings.get()
    return TemplateList(
        rows=[
            TemplateRow(
                id=row.pk,
                order_type=row.order_type,
                label=str(row),
                source=SOURCE_OWN if row.file else SOURCE_STARTER,
                needed=company.requires_order(row.order_type),
                letterhead=_letterhead_on(row),
                updated_at=row.updated_at.isoformat(),
            )
            for row in rows
        ],
        can_change=can(user, OrderTemplate, "change"),
    )


def load_editor(user: User, pk: int) -> EditorPage:
    """The editor page for one template: the document (None when the editor cannot show the file), the field help,
    the preview picker and the letterhead lines."""
    row = _row_or_404(pk)
    _check_view(user, row)
    grouped = svc.fields_for(row.order_type)
    groups, others = svc.panel_groups(grouped)
    return EditorPage(
        id=row.pk,
        label=str(row),
        doc=svc.editor_doc(row),
        fields=[{**item, "group": group["group"]} for group in grouped for item in group["items"]],
        panel_groups=groups,
        other_fields=others,
        updated_at=row.updated_at.isoformat(),
        can_change=can(user, OrderTemplate, "change", row),
        show_letterhead=row.show_letterhead,
        uses_starter=not row.file,
        letterhead=svc.letterhead_of(CompanySettings.get()),
        employee_choices=svc.employee_choices(user),
    )


def save_template_doc(user: User, pk: int, updated_at: str, doc: object, show_letterhead: bool) -> str:
    """Saves the editor's document; returns the new `updated_at`. Raises TemplateRefused on a stale or refused save."""
    _check_change(user, _row_or_404(pk))
    return svc.save_document(user, pk, updated_at, doc, show_letterhead)


def reset_template(user: User, pk: int) -> str:
    """Puts the bundled starter back; returns the new `updated_at`."""
    _check_change(user, _row_or_404(pk))
    return svc.reset_to_starter(user, pk)


def require_change(user: User, pk: int) -> None:
    """The rights to change one template, checked without reading anything: 404 when the user may not view it, 403
    when the user may view it but not change it. The API calls this before it reads an upload."""
    _check_change(user, _row_or_404(pk))


def upload_template(user: User, pk: int, data: bytes, filename: str, show_letterhead: bool) -> str:
    """Stores an uploaded Word file as the template; returns the new `updated_at`. Raises svc.TemplateRefused(400)
    with the problems when the file is refused."""
    require_change(user, pk)
    return svc.store_upload(user, pk, data, filename, show_letterhead)


def preview_template(user: User, pk: int, doc: object | None, employee_id: int | None, show_letterhead: bool) -> bytes:
    """The PDF of the unsaved document (or the stored template when `doc` is None), drawn for one employee."""
    _check_view(user, _row_or_404(pk))
    return svc.preview(user, pk, doc, employee_id, show_letterhead)


def template_download(user: User, pk: int, which: Literal["current", "starter"]) -> tuple[IO[bytes], str, str]:
    """The .docx to download, its file name and the order type's label (for the audit line). "current" is the stored
    file (the starter when there is none); "starter" is always the bundled starter. Needs only the view right."""
    row = _row_or_404(pk)
    _check_view(user, row)
    order_type = OrderType(row.order_type)
    name = order_docs.TEMPLATE_FILES[order_type]
    if row.file and which != "starter":
        handle: IO[bytes] = row.file.open("rb")
    else:
        handle = order_docs.starter_path(row.order_type).open("rb")
    return handle, name, order_type.label
