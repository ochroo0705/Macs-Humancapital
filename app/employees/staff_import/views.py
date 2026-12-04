"""The screens of the staff Excel import: upload, column map, preview, run and result. Plain forms and redirects, no
htmx. Every page needs the manage right; a draft's pages are open only to the user who uploaded it and to Admin.
The rules live in service.py; these views only read the request, call the service and render or redirect."""

from typing import Any
from urllib.parse import quote

from accounts.audit import record_export
from accounts.models import User
from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from employees import access
from employees.forms import StyledForm
from employees.staff_import import reader, service, template
from employees.staff_import.service import (  # noqa: F401  (re-exported: the tests import these from here)
    DEFAULT_KEYS,
    IN_PROGRESS,
    UNFINISHED,
    WORK_CONDITION_CHOICES,
    MapPage,
    WrongStep,
)

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
REJECTED_NAME = "алдаатай-мөрүүд.xlsx"
TEMPLATE_NAME = "ajiltan-zagvar.xlsx"
PREVIEW_ERRORS = {
    "count": "Ажилтны тоо таарахгүй байна. Импорт хийгдсэнгүй. Тоог дахин бичнэ үү.",
    "none": "Импорт хийх шинэ ажилтан алга.",
    "claimed": "Энэ файлыг аль хэдийн импортолж байна эсвэл импортолсон байна.",
    "file": "Файлыг уншиж чадсангүй. Файлыг дахин оруулна уу.",
    "busy": IN_PROGRESS,
}
STATUS_LOOK = {
    "new": ("Шинэ", "bg-emerald-100 text-emerald-800"),
    "duplicate": ("Давхардсан", "bg-amber-100 text-amber-900"),
    "error": ("Алдаатай", "bg-red-50 text-red-700 ring-1 ring-inset ring-red-200"),
}
STEP_URLS = {"map": "employees:import_map", "preview": "employees:import_preview", "result": "employees:import_result"}


class UploadForm(StyledForm):
    file = forms.FileField(
        label="Excel файл (.xlsx)",
        error_messages={"required": "Файлаа сонгоно уу."},
    )


def _user(request: HttpRequest) -> User:
    assert isinstance(request.user, User)
    return request.user


def _manager(request: HttpRequest) -> User:
    user = _user(request)
    if not access.can_manage(user):
        raise PermissionDenied
    return user


def _upload_page(request: HttpRequest, user: User, form: UploadForm, notice: str = "") -> HttpResponse:
    recent = service.recent_imports(user)
    return render(request, "employees/import_upload.html", {"form": form, "recent": recent, "notice": notice})


def _step_redirect(step: str, pk: Any) -> HttpResponse:
    """Where a draft that is not at the asked step goes."""
    return redirect(STEP_URLS[step], pk=pk)


@login_required
def import_upload(request: HttpRequest) -> HttpResponse:
    user = _manager(request)
    if request.method != "POST":
        return _upload_page(request, user, UploadForm())
    form = UploadForm(request.POST, request.FILES)
    if form.is_valid():
        upload = form.cleaned_data["file"]
        # Only as much as the service needs to refuse an oversize file; the rest is never read into memory.
        data = upload.read(reader.MAX_BYTES + 1)
        try:
            draft = service.upload(user, upload.name, upload.size, data)
        except service.UploadError as exc:
            form.add_error("file", str(exc))
        else:
            return redirect("employees:import_map", pk=draft.pk)
    return _upload_page(request, user, form)


def _render_map(
    request: HttpRequest,
    draft: Any,
    page: MapPage,
    *,
    errors: list[str] | None = None,
    missing: list[str] | None = None,
) -> HttpResponse:
    context: dict[str, Any] = {
        "draft": draft,
        "sheet": page.sheet,
        "sheet_names": page.sheet_names,
        "header_rows": page.header_rows,
        "header_range": service.HEADER_ROWS,
        "columns": page.columns,
        "fields": page.fields,
        "defaults": page.defaults,
        "date_formats": page.date_formats,
        "date_format": page.date_format,
        "work_condition_choices": page.work_condition_choices,
        "ignored": page.ignored,
        "errors": errors or [],
        "missing": missing or [],
        "allow_salary": page.allow_salary,
        "ai_pending": page.ai_pending,
        "ai_cols": ",".join(f"{column.index}:{column.key}" for column in page.columns if column.ai),
        **page.choices,
    }
    return render(request, "employees/import_map.html", context)


@login_required
def import_map(request: HttpRequest, pk: Any) -> HttpResponse:
    user = _user(request)
    draft = service.draft_of(user, pk)
    try:
        if request.method == "POST":
            if request.POST.get("action") == "reread":
                return _reread(request, user, draft)
            return _save_map(request, user, draft)
        if request.GET.get("ai") == "1":  # asked by the page after it showed: the AI's guesses, as JSON
            return JsonResponse({"suggestions": service.ai_guesses(user, draft)})
        page = service.map_page(user, draft)
    except WrongStep as exc:
        return _step_redirect(exc.step, draft.pk)
    except reader.ImportFileError as exc:
        return _upload_page(request, user, UploadForm(), notice=str(exc))
    return _render_map(request, draft, page)


def _reread(request: HttpRequest, user: User, draft: Any) -> HttpResponse:
    sheet = request.POST.get("sheet", "")
    header_text = request.POST.get("header_rows", "")
    header_rows = int(header_text) if header_text.isdecimal() else 0  # 0 is refused by the service
    line = service.reread(draft, sheet, header_rows)
    if line:
        return _render_map(request, draft, service.saved_map_page(user, draft), errors=[line])
    return redirect("employees:import_map", pk=draft.pk)


def _save_map(request: HttpRequest, user: User, draft: Any) -> HttpResponse:
    columns = {key.removeprefix("col_"): value for key, value in request.POST.items() if key.startswith("col_")}
    defaults = {key: request.POST.get(f"default_{key}", "") for key in DEFAULT_KEYS}
    result = service.save_map(
        user,
        draft,
        columns,
        defaults,
        request.POST.get("date_format", ""),
        ai_cols=request.POST.get("ai_cols", ""),
    )
    if result.page is None:  # saved
        return redirect("employees:import_preview", pk=draft.pk)
    return _render_map(request, draft, result.page, errors=result.errors, missing=result.missing)


@login_required
def import_preview(request: HttpRequest, pk: Any) -> HttpResponse:
    user = _user(request)
    draft = service.draft_of(user, pk)
    try:
        page = service.preview_page(user, draft)
    except WrongStep as exc:
        return _step_redirect(exc.step, draft.pk)
    except reader.ImportFileError as exc:
        return _upload_page(request, user, UploadForm(), notice=str(exc))
    if page.busy:
        context = {"draft": draft, "unfinished": page.busy, "unfinished_link": page.link}
        return render(request, "employees/import_preview.html", context)
    rows = []
    for row in page.rows:
        label, look = STATUS_LOOK[row.status]
        rows.append(
            {
                "number": row.number,
                "name": row.name,
                "identity": row.identity,
                "department": row.department,
                "position": row.position,
                "label": label,
                "look": look,
                "note": row.note,
            }
        )
    context = {
        "draft": draft,
        "preview": page,
        "rows": rows,
        "total_rows": page.total_rows,
        "confirm_above": page.confirm_above,
        "needs_confirm": page.needs_confirm,
        "error": PREVIEW_ERRORS.get(request.GET.get("err", ""), ""),
        "ignored": page.ignored,
        "allow_salary": access.can_manage_salary(user),
        "list_sheets": page.lists,
    }
    return render(request, "employees/import_preview.html", context)


def _back_to_preview(draft: Any, code: str) -> HttpResponse:
    url = reverse("employees:import_preview", kwargs={"pk": draft.pk})
    return redirect(f"{url}?err={code}")


@login_required
@require_POST
def import_run(request: HttpRequest, pk: Any) -> HttpResponse:
    user = _user(request)
    draft = service.draft_of(user, pk)
    try:
        code = service.start_run(user, draft, request.POST.get("confirm_count", ""))
    except WrongStep as exc:
        return _step_redirect(exc.step, draft.pk)
    if code:
        return _back_to_preview(draft, code)
    return redirect("employees:import_result", pk=draft.pk)


@login_required
@require_GET
def import_result(request: HttpRequest, pk: Any) -> HttpResponse:
    user = _user(request)
    draft = service.draft_of(user, pk)
    try:
        page = service.result_page(draft)
    except WrongStep as exc:
        return _step_redirect(exc.step, draft.pk)
    context = {
        "draft": draft,
        "list_results": [
            {"title": title, "added": added, "refused": refused} for title, added, refused in page.list_results
        ],
        "list_refused": page.list_refused,
    }
    return render(request, "employees/import_result.html", context)


@login_required
@require_GET
def import_rejected(request: HttpRequest, pk: Any) -> HttpResponse:
    user = _user(request)
    draft = service.draft_of(user, pk)
    response = HttpResponse(service.rejected_file_of(draft), content_type=XLSX)
    # An ASCII name for old clients, and the Mongolian name for the rest (RFC 5987).
    disposition = f"attachment; filename=\"rejected-rows.xlsx\"; filename*=UTF-8''{quote(REJECTED_NAME)}"
    response["Content-Disposition"] = disposition
    record_export(
        request,
        "staff_import_rejected_download",
        "Алдаатай мөрүүд",
        rows=draft.rejected_count + sum(c[1] for c in (draft.list_results or {}).values()),
    )
    return response


@login_required
@require_GET
def import_template(request: HttpRequest) -> HttpResponse:
    user = _manager(request)
    response = HttpResponse(template.template_bytes(include_salary=access.can_manage_salary(user)), content_type=XLSX)
    response["Content-Disposition"] = f'attachment; filename="{TEMPLATE_NAME}"'
    return response
