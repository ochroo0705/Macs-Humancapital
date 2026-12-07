"""The order template rules behind the admin editor and its API: the page payload, the locked save, the reset, the
preview and the upload checks. Request-free: callers pass a `User` and plain values, never an `HttpRequest`.

Rights (view or change) are checked by the caller; this module only does the work. Refusals are raised as
`TemplateRefused` (with the HTTP status the Django view and the API answer with); a missing row or an employee the
user may not see is `Http404`. A save ends in `OrderTemplate.save()`, so the audit receiver logs it as an admin save.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any, cast
from zipfile import BadZipFile

from accounts.models import User
from django.core.files.base import ContentFile
from django.db import connection, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from lxml.etree import XMLSyntaxError

from employees import access
from employees.listing import still_working
from employees.models import CompanySettings, Employee, OrderTemplate, OrderType
from employees.services import order_docs
from employees.services.order_template_editor import doc_to_docx, docx_to_doc, validate_doc

EMPLOYEE_CHOICE_LIMIT = 500  # the preview picker lists at most this many people; the default (first) covers the rest
MAX_TEMPLATE_BYTES = 5 * 1024 * 1024
STALE_MESSAGE = "Өөр хүн өөрчилсөн байна. Хуудсаа дахин нээнэ үү."
NO_CHANGE_MESSAGE = "Энэ загварыг засах эрх байхгүй байна."
PREVIEW_FAILED_MESSAGE = "Загварыг бөглөж чадсангүй. Талбаруудаа шалгана уу."
NOT_EDITABLE_MESSAGE = "Энэ загварыг энд засах боломжгүй. Word файл оруулах эсвэл стандарт загварт буцаана уу."
NOT_DOCX_MESSAGE = "Зөвхөн Word (.docx) файл оруулна уу."
TOO_BIG_MESSAGE = "Файл 5 MB-аас хэтрэхгүй байх ёстой."
BAD_REQUEST_MESSAGE = "Хүсэлтийн өгөгдөл буруу байна."
BAD_UPDATED_AT_MESSAGE = "«updated_at» талбар дутуу эсвэл буруу байна."
BAD_LETTERHEAD_MESSAGE = "«Бланк дээр гаргах» сонголт үнэн эсвэл худал байх ёстой."
BAD_EMPLOYEE_MESSAGE = "«employee_id» талбар буруу байна."


class TemplateRefused(Exception):
    """A save, upload or preview that is refused. `status` is the HTTP status the caller answers with (400 or 409)."""

    def __init__(self, status: int, messages: list[str]) -> None:
        super().__init__(" ".join(messages))
        self.status = status
        self.messages = messages


def editor_doc(row: OrderTemplate) -> dict[str, Any] | None:
    """The document as the editor shows it: the stored file, or the bundled starter when there is none.
    None means the page is read-only (the file cannot be shown in the editor, or cannot be read)."""
    if row.file:
        try:
            with row.file.open("rb") as handle:
                data = handle.read()
        except OSError:
            return None
    else:
        data = order_docs.starter_path(row.order_type).read_bytes()
    return docx_to_doc(data, row.order_type)


def fields_for(order_type: int) -> list[dict[str, Any]]:
    """Every field of the help list, grouped as on the order pages. `for_this_type` marks the ones that fill for
    this order type; the others are still offered, flagged, so an existing template can use them."""
    wanted = set(order_docs.placeholders_for(order_type))
    groups: dict[str, list[dict[str, Any]]] = {}
    for group, name, meaning in order_docs.PLACEHOLDER_HELP:
        item = {
            "name": name,
            "label": order_docs.PLACEHOLDER_LABELS.get(name, name),  # the short chip text
            "meaning": meaning,
            "for_this_type": name in wanted,
        }
        groups.setdefault(group, []).append(item)
    return [{"group": group, "items": items} for group, items in groups.items()]


def panel_groups(fields: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The side panel: the fields that fill for this order type, grouped as on the order pages; and every other
    field, flat, under «Бусад төрлийн талбар»."""
    groups: list[dict[str, Any]] = []
    others: list[dict[str, Any]] = []
    for group in fields:
        wanted = [item for item in group["items"] if item["for_this_type"]]
        others.extend(item for item in group["items"] if not item["for_this_type"])
        if wanted:
            groups.append({"group": group["group"], "items": wanted})
    return groups, others


def employee_choices(user: User) -> list[dict[str, Any]]:
    """The people the preview can be drawn for, from the user's own data scope: working today, by name."""
    visible = access.visible_employees(user)
    rows = still_working(visible, timezone.localdate()).order_by("family_name", "given_name", "pk")
    return [
        {"pk": e.pk, "label": " ".join(part for part in (e.code, e.family_name, e.given_name) if part)}
        for e in rows[:EMPLOYEE_CHOICE_LIMIT]
    ]


def letterhead_of(company: CompanySettings) -> dict[str, Any]:
    """The letterhead presets and lines the locked mock on the editor page is drawn from (company-level only)."""
    return {
        "logo_place": company.letterhead_logo_place,
        "text_align": company.letterhead_text_align,
        "logo_size": company.letterhead_logo_size,
        "rule": company.letterhead_rule,
        "lines": company.letterhead_text(),
    }


def upload_problems(filename: str, size: int, read: Callable[[], bytes]) -> list[str]:
    """Why an uploaded file cannot be the template (Mongolian messages); an empty list means it can. The first
    failing rule answers: the name (.docx), then the size (at most 5 MB), then the content (`check_template`).
    `read` is only called when the first two rules pass."""
    if not (filename or "").lower().endswith(".docx"):
        return [NOT_DOCX_MESSAGE]
    if size > MAX_TEMPLATE_BYTES:
        return [TOO_BIG_MESSAGE]
    return order_docs.check_template(read())


def save_document(user: User, pk: int, updated_at: str, doc: object, show_letterhead: bool) -> str:
    """Saves the editor's document as the template's .docx and returns the new `updated_at` (ISO text).

    The stale check, the editability check and the write run in one transaction, on a row locked where the backend
    supports it, so two saves cannot both pass the check. Raises `TemplateRefused` (409 stale or not editable,
    400 with the `validate_doc` problems); nothing is written then.
    """
    with transaction.atomic():
        locked = _locked_row(pk)
        if updated_at != locked.updated_at.isoformat():
            raise TemplateRefused(409, [STALE_MESSAGE])
        if editor_doc(locked) is None:  # a file the editor cannot represent is never overwritten from here
            raise TemplateRefused(409, [NOT_EDITABLE_MESSAGE])
        problems = validate_doc(doc, locked.order_type)
        if problems:
            raise TemplateRefused(400, problems)

        data = doc_to_docx(cast(dict[str, Any], doc), locked.order_type)
        locked.file.save(order_docs.TEMPLATE_FILES[OrderType(locked.order_type)], ContentFile(data), save=False)
        locked.show_letterhead = show_letterhead
        locked.updated_by = user
        locked.save()  # the audit receiver runs inside this save: a failed log write rolls it back
        locked.refresh_from_db(fields=["updated_at"])
        return locked.updated_at.isoformat()


def reset_to_starter(user: User, pk: int) -> str:
    """Puts the bundled starter back: the file is cleared and the letterhead is switched on, as for a new template.
    Works on every row, including one the editor cannot show: it is the way out of such a file."""
    row = get_object_or_404(OrderTemplate, pk=pk)
    row.file = ""
    row.show_letterhead = True
    row.updated_by = user
    with transaction.atomic():
        row.save()
    row.refresh_from_db(fields=["updated_at"])
    return row.updated_at.isoformat()


def preview(user: User, pk: int, doc: object | None, employee_id: int | None, show_letterhead: bool) -> bytes:
    """The PDF of the editor's unsaved document (or the stored template when `doc` is None), drawn for one employee
    by the same renderer as a print. `employee_id` None means the first employee the user may see who works here
    today. Saves nothing (no order, number, event or audit row)."""
    row = get_object_or_404(OrderTemplate, pk=pk)
    if doc is not None:  # a read-only page sends no document: the stored template is previewed instead
        problems = validate_doc(doc, row.order_type)
        if problems:
            raise TemplateRefused(400, problems)
    employee = _preview_employee(user, employee_id)
    if employee is None:  # outside the user's data scope, or no such employee: the same answer as the order pages
        raise Http404
    try:
        content = (
            doc_to_docx(cast(dict[str, Any], doc), row.order_type) if doc is not None else _stored_docx(row.order_type)
        )
        return order_docs.preview_pdf(row.order_type, employee, content, user, show_letterhead=show_letterhead)
    except (order_docs.OrderDocError, BadZipFile, XMLSyntaxError, OSError):  # a corrupt stored file is a 400, not a 500
        raise TemplateRefused(400, [PREVIEW_FAILED_MESSAGE]) from None


def store_upload(user: User, pk: int, data: bytes, filename: str, show_letterhead: bool) -> str:
    """Stores an uploaded Word file as the template and returns the new `updated_at`. The rules are those of the
    admin form (`upload_problems`); a refused file raises `TemplateRefused(400)` and writes nothing."""
    row = get_object_or_404(OrderTemplate, pk=pk)
    problems = upload_problems(filename, len(data), lambda: data)
    if problems:
        raise TemplateRefused(400, problems)
    with transaction.atomic():
        row.file.save(filename, ContentFile(data), save=False)
        row.show_letterhead = show_letterhead
        row.updated_by = user
        row.save()
    row.refresh_from_db(fields=["updated_at"])
    return row.updated_at.isoformat()


def _locked_row(pk: int) -> OrderTemplate:
    """The row, locked until the surrounding transaction ends where the database supports row locks."""
    queryset = OrderTemplate.objects.filter(pk=pk)
    if connection.features.has_select_for_update:
        queryset = queryset.select_for_update()
    row = queryset.first()
    if row is None:
        raise Http404
    return row


def _preview_employee(user: User, employee_id: int | None) -> Employee | None:
    """The employee a preview is drawn for: the one asked for (only if the user may see them), else the first
    employee the user may see who works here today. None when there is none."""
    visible = access.visible_employees(user)
    if employee_id is None:
        return still_working(visible, timezone.localdate()).order_by("pk").first()
    return visible.filter(pk=employee_id).first()


def _stored_docx(order_type: int) -> bytes:
    """The .docx the template of this type holds now: the uploaded file, else the bundled starter (the same source
    the orders are printed from)."""
    source = order_docs.template_source(order_type)
    return source.read_bytes() if isinstance(source, Path) else source.getvalue()
