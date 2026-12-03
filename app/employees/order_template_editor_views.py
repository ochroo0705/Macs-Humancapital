"""The in-page order template editor: its page, and the save, reset and preview calls behind it.

`OrderTemplateAdmin` wires these views under its own URLs and passes itself in, so the admin's `has_view_permission`
and `has_change_permission` decide who gets in. The rules (the page payload, the locked save, the reset, the preview
and the upload checks) live in `employees.services.order_template_admin`; these views only parse the request and
answer with the JSON or HTTP shape the editor page expects.
"""

import json
from typing import Any

from django.http import Http404, HttpRequest, HttpResponse, HttpResponseNotAllowed, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from employees.models import CompanySettings, OrderTemplate
from employees.services import order_template_admin as admin_svc
from employees.services.order_template_admin import TemplateRefused

TEMPLATE = "employees/order_template_editor.html"
NO_CHANGE_MESSAGE = admin_svc.NO_CHANGE_MESSAGE
BAD_REQUEST_MESSAGE = "Хүсэлтийн өгөгдөл буруу байна."
BAD_UPDATED_AT_MESSAGE = "«updated_at» талбар дутуу эсвэл буруу байна."
BAD_LETTERHEAD_MESSAGE = "«Бланк дээр гаргах» сонголт үнэн эсвэл худал байх ёстой."
BAD_EMPLOYEE_MESSAGE = "«employee_id» талбар буруу байна."


def edit_page(model_admin: Any, request: HttpRequest, pk: int) -> HttpResponse:
    """The editor page. A user with view permission only sees it read-only (`can_change` is false)."""
    if not model_admin.has_view_permission(request):
        return HttpResponse(status=404)
    row = get_object_or_404(OrderTemplate, pk=pk)
    doc = admin_svc.editor_doc(row)
    fields = admin_svc.fields_for(row.order_type)
    urls = {
        "save_url": reverse("admin:employees_ordertemplate_save", args=[row.pk]),
        "reset_url": reverse("admin:employees_ordertemplate_reset", args=[row.pk]),
    }
    payload = {
        "doc": doc,
        "fields": fields,
        "updated_at": row.updated_at.isoformat(),
        "can_change": model_admin.has_change_permission(request, row),
        "show_letterhead": row.show_letterhead,
        **urls,
    }
    panel_groups, other_fields = admin_svc.panel_groups(fields)
    context = {
        **model_admin.admin_site.each_context(request),
        "opts": OrderTemplate._meta,
        "title": f"Загвар засах: {row}",
        "row": row,
        "order_type_label": str(row),
        "back_url": reverse("admin:employees_ordertemplate_changelist"),
        "uses_starter": not row.file,
        "payload": payload,
        **payload,
        "preview_url": reverse("admin:employees_ordertemplate_preview", args=[row.pk]),
        "download_url": reverse("admin:employees_ordertemplate_download", args=[row.pk]) + "?which=current",
        "letterhead_url": reverse("admin:employees_companysettings_changelist"),
        "letterhead": admin_svc.letterhead_of(CompanySettings.get()),
        "panel_groups": panel_groups,
        "other_fields": other_fields,
        "employee_choices": admin_svc.employee_choices(request.user),  # type: ignore[arg-type]
    }
    return render(request, TEMPLATE, context)


def save_view(model_admin: Any, request: HttpRequest, pk: int) -> HttpResponse:
    """Saves the editor's document as the template's .docx. Body: {updated_at, doc, show_letterhead}."""
    row = get_object_or_404(OrderTemplate, pk=pk)
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    if not model_admin.has_change_permission(request, row):
        return JsonResponse({"ok": False, "errors": [NO_CHANGE_MESSAGE]}, status=403)
    body = _json_object(request)
    if body is None:
        return _errors(400, BAD_REQUEST_MESSAGE)
    updated_at = body.get("updated_at")
    if not isinstance(updated_at, str):
        return _errors(400, BAD_UPDATED_AT_MESSAGE)
    show_letterhead = body.get("show_letterhead")
    if not isinstance(show_letterhead, bool):
        return _errors(400, BAD_LETTERHEAD_MESSAGE)

    try:
        new_updated_at = admin_svc.save_document(
            request.user,  # type: ignore[arg-type]  # admin_view only lets signed-in staff through
            pk,
            updated_at,
            body.get("doc"),
            show_letterhead,
        )
    except TemplateRefused as refused:
        return JsonResponse({"ok": False, "errors": refused.messages}, status=refused.status)
    return JsonResponse({"ok": True, "updated_at": new_updated_at})


def preview_view(model_admin: Any, request: HttpRequest, pk: int) -> HttpResponse:
    """The PDF preview of the editor's unsaved document, drawn for one employee by the same renderer as a print.
    Body: {doc, employee_id, show_letterhead}. `employee_id` null means the first employee the user may see who works
    here today. Needs only view permission; saves nothing (no order, number, event or audit row)."""
    if not model_admin.has_view_permission(request):
        return HttpResponse(status=404)
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    get_object_or_404(OrderTemplate, pk=pk)
    body = _json_object(request)
    if body is None:
        return _errors(400, BAD_REQUEST_MESSAGE)
    show_letterhead = body.get("show_letterhead")
    if not isinstance(show_letterhead, bool):
        return _errors(400, BAD_LETTERHEAD_MESSAGE)
    employee_id = body.get("employee_id")
    if employee_id is not None and (not isinstance(employee_id, int) or isinstance(employee_id, bool)):
        return _errors(400, BAD_EMPLOYEE_MESSAGE)

    try:
        pdf = admin_svc.preview(
            request.user,  # type: ignore[arg-type]  # admin_view only lets signed-in staff through
            pk,
            body.get("doc"),
            employee_id,
            show_letterhead,
        )
    except TemplateRefused as refused:
        return JsonResponse({"ok": False, "errors": refused.messages}, status=refused.status)
    except Http404:  # outside the user's data scope, or no such employee: the same answer as the order pages
        return HttpResponse(status=404)
    return HttpResponse(pdf, content_type="application/pdf")


def reset_view(model_admin: Any, request: HttpRequest, pk: int) -> HttpResponse:
    """Puts the bundled starter back. Works on every row, including one the editor cannot show."""
    row = get_object_or_404(OrderTemplate, pk=pk)
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    if not model_admin.has_change_permission(request, row):
        return JsonResponse({"ok": False, "errors": [NO_CHANGE_MESSAGE]}, status=403)
    new_updated_at = admin_svc.reset_to_starter(request.user, pk)  # type: ignore[arg-type]
    return JsonResponse({"ok": True, "updated_at": new_updated_at})


def _json_object(request: HttpRequest) -> dict[str, Any] | None:
    """The request body as a JSON object, or None when it is not one."""
    try:
        body = json.loads(request.body or b"null")
    except (ValueError, UnicodeDecodeError, RecursionError):
        body = None
    return body if isinstance(body, dict) else None


def _errors(status: int, message: str) -> JsonResponse:
    return JsonResponse({"ok": False, "errors": [message]}, status=status)
