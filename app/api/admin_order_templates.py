"""The order template editor's API under /api/v1/admin-order-templates: the list of the six order types, the editor
page of one template, its save, reset and upload, the PDF preview of the unsaved document and the .docx download, as
the React admin screens read and post them. The rules come from adminpanel.order_templates; this module reads the
request and presents the answer.

GET /admin-order-templates (the list) and GET /admin-order-templates/{pk} (the editor page) answer Cache-Control:
no-store. POST /{pk}/save takes JSON {updated_at, doc, show_letterhead}; POST /{pk}/reset takes no body; POST
/{pk}/upload is multipart (`file`, `show_letterhead` as "true" or "false"); POST /{pk}/preview takes JSON
{doc, employee_id, show_letterhead} and answers a PDF; GET /{pk}/download?which=current|starter is the .docx.

A refused save, reset or upload (a stale copy, a document the editor refuses, a file the rules refuse) answers 200 with
ok false and writes nothing; `stale` is true only for the stale copy. A refused preview answers 400 with the problems.
A malformed body answers 400 with the existing messages of the Django editor. Every route needs a signed-in user (401
otherwise). A non-staff user is 403 "forbidden" on every route; a template the user may not view is 404; a user who may
view but not change it is 403 "forbidden" on save, reset and upload. The rights are checked by the services, never here.
"""

import json
from typing import Any, Literal

from accounts.audit import record_export
from adminpanel.order_templates import (
    EditorPage,
    TemplateList,
    list_order_templates,
    load_editor,
    preview_template,
    require_change,
    reset_template,
    save_template_doc,
    template_download,
    upload_template,
)
from django.http import FileResponse, HttpRequest, HttpResponse, JsonResponse
from employees.order_template_editor_views import (
    BAD_EMPLOYEE_MESSAGE,
    BAD_LETTERHEAD_MESSAGE,
    BAD_REQUEST_MESSAGE,
    BAD_UPDATED_AT_MESSAGE,
)
from employees.services import order_docs
from employees.services.order_template_admin import (
    MAX_TEMPLATE_BYTES,
    STALE_MESSAGE,
    TemplateRefused,
    upload_problems,
)
from ninja import File, Form, Router, Schema
from ninja.files import UploadedFile
from ninja.security import django_auth

from api.popups import service_errors, staff_user

admin_order_templates_router = Router(tags=["admin-order-templates"])

_SWITCH_VALUES = {"true": True, "false": False}


class OrderTemplateRowOut(Schema):
    id: int
    order_type: int
    label: str
    source: str  # «Өөрийн файл» or «Анхдагч (стандарт)»
    needed: bool
    letterhead: bool
    updated_at: str


class OrderTemplateListOut(Schema):
    rows: list[OrderTemplateRowOut]
    can_change: bool


class OrderTemplateEditorPageOut(Schema):
    id: int
    label: str
    doc: dict[str, Any] | None  # None: the editor cannot show the stored file (read-only)
    fields: list[dict[str, Any]]
    panel_groups: list[dict[str, Any]]
    other_fields: list[dict[str, Any]]
    updated_at: str
    can_change: bool
    show_letterhead: bool
    uses_starter: bool
    letterhead: dict[str, Any]
    employee_choices: list[dict[str, Any]]


class OrderTemplateSaveOut(Schema):
    ok: bool
    updated_at: str | None  # the new stamp on success, None when refused
    errors: list[str]
    stale: bool  # true only when the copy on screen is out of date


def _json_object(request: HttpRequest) -> dict[str, Any] | None:
    """The request body as a JSON object, or None when it is not one."""
    try:
        body = json.loads(request.body or b"null")
    except (ValueError, UnicodeDecodeError, RecursionError):
        body = None
    return body if isinstance(body, dict) else None


def _refused_json(message: str) -> JsonResponse:
    """A malformed body: 400 with the editor's own message, in the shape the Django editor answers with."""
    return JsonResponse({"ok": False, "errors": [message]}, status=400)


def _save_answer(refused: TemplateRefused) -> dict[str, Any]:
    """A refused save, reset or upload as the page reads it: 200 with ok false; stale only for the stale copy."""
    return {
        "ok": False,
        "updated_at": None,
        "errors": refused.messages,
        "stale": refused.status == 409 and STALE_MESSAGE in refused.messages,
    }


def _saved(updated_at: str) -> dict[str, Any]:
    return {"ok": True, "updated_at": updated_at, "errors": [], "stale": False}


@admin_order_templates_router.get("", response=OrderTemplateListOut, auth=django_auth)
def templates_list(request: HttpRequest, response: HttpResponse) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        listing: TemplateList = list_order_templates(user)
    response["Cache-Control"] = "no-store"
    return dict(listing)


@admin_order_templates_router.get("/{pk}", response=OrderTemplateEditorPageOut, auth=django_auth)
def template_page(request: HttpRequest, pk: int, response: HttpResponse) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        page: EditorPage = load_editor(user, pk)
    response["Cache-Control"] = "no-store"
    return dict(page)


@admin_order_templates_router.post("/{pk}/save", response=OrderTemplateSaveOut, auth=django_auth)
def template_save(request: HttpRequest, pk: int) -> Any:
    user = staff_user(request)
    body = _json_object(request)
    if body is None:
        return _refused_json(BAD_REQUEST_MESSAGE)
    updated_at = body.get("updated_at")
    if not isinstance(updated_at, str):
        return _refused_json(BAD_UPDATED_AT_MESSAGE)
    show_letterhead = body.get("show_letterhead")
    if not isinstance(show_letterhead, bool):
        return _refused_json(BAD_LETTERHEAD_MESSAGE)
    with service_errors():
        try:
            new_updated_at = save_template_doc(user, pk, updated_at, body.get("doc"), show_letterhead)
        except TemplateRefused as refused:
            return _save_answer(refused)
    return _saved(new_updated_at)


@admin_order_templates_router.post("/{pk}/reset", response=OrderTemplateSaveOut, auth=django_auth)
def template_reset(request: HttpRequest, pk: int) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        new_updated_at = reset_template(user, pk)
    return _saved(new_updated_at)


@admin_order_templates_router.post("/{pk}/upload", response=OrderTemplateSaveOut, auth=django_auth)
def template_upload(
    request: HttpRequest,
    pk: int,
    file: File[UploadedFile | None] = None,
    show_letterhead: Form[str] = "",
) -> Any:
    user = staff_user(request)
    # The rights come first: a user who may not change this template gets 404/403 and the file is never read.
    with service_errors():
        require_change(user, pk)
    switch = _SWITCH_VALUES.get(show_letterhead)
    if switch is None:
        return _refused_json(BAD_LETTERHEAD_MESSAGE)
    filename = (file.name or "") if file is not None else ""
    if file is not None and file.size is not None and file.size > MAX_TEMPLATE_BYTES:
        # Refused from the declared size, with the service's own rules (name first, then size); nothing is read.
        problems = upload_problems(filename, file.size, lambda: b"")
        return _save_answer(TemplateRefused(400, problems))
    # At most one byte past the limit is read, so a size that lies cannot make the server read a large file; the
    # service refuses anything over the limit.
    data = file.read(MAX_TEMPLATE_BYTES + 1) if file is not None else b""
    with service_errors():
        try:
            new_updated_at = upload_template(user, pk, data, filename, switch)
        except TemplateRefused as refused:
            return _save_answer(refused)
    return _saved(new_updated_at)


@admin_order_templates_router.post("/{pk}/preview", auth=django_auth)
def template_preview(request: HttpRequest, pk: int) -> HttpResponse:
    user = staff_user(request)
    body = _json_object(request)
    if body is None:
        return _refused_json(BAD_REQUEST_MESSAGE)
    show_letterhead = body.get("show_letterhead")
    if not isinstance(show_letterhead, bool):
        return _refused_json(BAD_LETTERHEAD_MESSAGE)
    employee_id = body.get("employee_id")
    if employee_id is not None and (not isinstance(employee_id, int) or isinstance(employee_id, bool)):
        return _refused_json(BAD_EMPLOYEE_MESSAGE)
    with service_errors():
        try:
            pdf = preview_template(user, pk, body.get("doc"), employee_id, show_letterhead)
        except TemplateRefused as refused:
            return JsonResponse({"ok": False, "errors": refused.messages}, status=refused.status)
    return HttpResponse(pdf, content_type="application/pdf")


@admin_order_templates_router.get("/{pk}/download", auth=django_auth)
def template_download_file(request: HttpRequest, pk: int, which: str = "current") -> HttpResponse:
    user = staff_user(request)
    source: Literal["current", "starter"] = "starter" if which == "starter" else "current"
    with service_errors():
        handle, name, label = template_download(user, pk, source)
    record_export(request, "order_template_download", f"Тушаалын загвар: {label}")
    return FileResponse(handle, as_attachment=True, filename=name, content_type=order_docs.DOCX_TYPE)
