"""The staff import API under /api/v1/staff-import, as the React import pages call it:

- GET /staff-import/recent: the user's last finished imports, newest first (file name, finished day, the counts).
- POST /staff-import/upload (multipart `file`): stores the workbook as a new draft and answers its id. A file the import
  refuses answers 400 with the line under field_errors.file, and no draft is made.
- GET /staff-import/template: the import template as an .xlsx (salary columns only with the salary right).
- GET /staff-import/{id}/map, GET .../map/ai, POST .../map/reread and POST .../map: the column map step (see below).
- GET /staff-import/{id}/preview: what the import would do, row by row (the first 100, with the counts and the
  confirm flag above 20 new people). A running draft answers the busy line.
- POST /staff-import/{id}/run (JSON `confirm_count`): runs the import. Answers ok true, or ok false with a code
  (file, none, count, busy or claimed) and the line to show.
- GET /staff-import/{id}/result: the finished import's counts and list results.
- GET /staff-import/{id}/rejected: the rejected rows as an .xlsx (404 when nothing was rejected).

The rules are employees.staff_import.service and template; this module reads the request and presents the answer.
Every route needs a signed-in session (401) and the manage right (403 "forbidden"). Every answer is Cache-Control
no-store: it carries staff data.
"""

from urllib.parse import quote
from uuid import UUID

from accounts.audit import record_export
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from employees import access
from employees.models import StaffImportDraft
from employees.staff_import import reader, service, template
from employees.staff_import.constants import PREVIEW_ERRORS, REJECTED_NAME, STATUS_LOOK
from employees.staff_import.fields import BY_KEY
from ninja import File, Router, Schema
from ninja.files import UploadedFile
from ninja.security import django_auth

from api.errors import ApiError, ErrorOut
from api.popups import FORBIDDEN, request_user

staff_import_router = Router(tags=["employees"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TEMPLATE_NAME = "ajiltan-zagvar.xlsx"
UPLOAD_REQUIRED = "Файлаа сонгоно уу."


class StaffImportRecentItem(Schema):
    id: str  # the draft's id
    filename: str
    finished_on: str | None  # the day the import finished, "YYYY-MM-DD"; None when it has no finish time
    created: int  # people added
    duplicates: int  # people already in MACS, left out
    rejected: int  # rows refused


class StaffImportRecentOut(Schema):
    recent: list[StaffImportRecentItem]  # newest first, at most ten


class StaffImportUploadOut(Schema):
    id: str  # the new draft's id; the column map is the next step


def _refusal(error: ApiError) -> JsonResponse:
    """A refusal in the API's error body, marked no-store. The ApiError handler does not set Cache-Control, so the
    answer is built here (the same way api/assistant.py does it)."""
    body: dict[str, object] = {"field_errors": error.field_errors, "form_errors": error.form_errors}
    if error.code:
        body["code"] = error.code
    response = JsonResponse(body, status=error.status)
    response["Cache-Control"] = "no-store"
    return response


def _forbidden() -> JsonResponse:
    return _refusal(ApiError(403, [FORBIDDEN], code="forbidden"))


def _recent_item(draft: StaffImportDraft) -> dict[str, object]:
    return {
        "id": str(draft.pk),
        "filename": draft.filename,
        "finished_on": timezone.localtime(draft.finished_at).date().isoformat() if draft.finished_at else None,
        "created": draft.created_count,
        "duplicates": draft.duplicate_count,
        "rejected": draft.rejected_count,
    }


@staff_import_router.get("/recent", auth=django_auth, response={200: StaffImportRecentOut, 403: ErrorOut})
def staff_import_recent(request: HttpRequest, response: HttpResponse) -> HttpResponse | dict[str, object]:
    """The user's last finished imports. Needs the manage right (403 without it)."""
    user = request_user(request)
    if not access.can_manage(user):
        return _forbidden()
    response["Cache-Control"] = "no-store"
    return {"recent": [_recent_item(draft) for draft in service.recent_imports(user)]}


@staff_import_router.post(
    "/upload",
    auth=django_auth,
    response={200: StaffImportUploadOut, 400: ErrorOut, 403: ErrorOut},
)
def staff_import_upload(
    request: HttpRequest, response: HttpResponse, file: File[UploadedFile | None] = None
) -> HttpResponse | dict[str, object]:
    """Store the uploaded workbook as a draft. A missing, non-.xlsx, oversize or staff-less file answers 400 with the
    Mongolian line under field_errors.file; nothing is stored then."""
    user = request_user(request)
    if not access.can_manage(user):
        return _forbidden()
    if file is None:
        return _refusal(ApiError(400, [], {"file": [UPLOAD_REQUIRED]}))
    # Only as much as the service needs to refuse an oversize file; the rest is never read into memory.
    data = file.read(reader.MAX_BYTES + 1)
    try:
        draft = service.upload(user, file.name or "", file.size, data)
    except service.UploadError as exc:
        return _refusal(ApiError(400, [], {"file": [str(exc)]}))
    response["Cache-Control"] = "no-store"
    return {"id": str(draft.pk)}


@staff_import_router.get("/template", auth=django_auth, response={200: None, 403: ErrorOut})
def staff_import_template(request: HttpRequest) -> HttpResponse:
    """The import template as an .xlsx. Salary columns are in it only for the salary right. Needs the manage right."""
    user = request_user(request)
    if not access.can_manage(user):
        return _forbidden()
    content = template.template_bytes(include_salary=access.can_manage_salary(user))
    response = HttpResponse(content, content_type=XLSX)
    response["Content-Disposition"] = f'attachment; filename="{TEMPLATE_NAME}"'
    response["Cache-Control"] = "no-store"
    return response


# The map step: the column map of an uploaded draft. Every route answers 403 without the manage right, 404 for a draft
# the user may not see (the same as a missing id), 409 wrong_step when the draft is not at this step, and 409
# unreadable with the line when its file cannot be read.

NOT_FOUND = "Хуудас олдсонгүй"  # the line the other routes give for a page that is not there
MAP_ERRORS = (PermissionDenied, Http404, service.WrongStep, reader.ImportFileError)


class StaffImportMapColumn(Schema):
    index: int  # the column's position in the sheet, from 0
    label: str  # the heading as the file has it, or «Багана N» when it has none
    key: str  # the field the column is matched to; "" for none
    ai: bool  # True when the field is the AI's suggestion for this column


class StaffImportMapField(Schema):
    key: str
    label: str


class StaffImportMapDefaults(Schema):
    start: str  # the start date, ISO (YYYY-MM-DD), or ""
    department: str
    position: str
    branch: str
    citizenship: str
    work_conditions: str


class StaffImportDateFormat(Schema):
    value: str  # "iso", "slash" or "dmy"
    label: str


class StaffImportChoices(Schema):
    departments: list[str]
    positions: list[str]
    branches: list[str]  # the branches this user may import into
    countries: list[str]


class StaffImportMapOut(Schema):
    columns: list[StaffImportMapColumn]
    fields: list[StaffImportMapField]  # the fields the user may map (salary fields only with the right)
    defaults: StaffImportMapDefaults
    date_format: str
    date_formats: list[StaffImportDateFormat]
    work_condition_choices: list[str]
    choices: StaffImportChoices
    ignored: list[str]  # headings of salary columns this user does not import
    allow_salary: bool
    ai_pending: bool  # True while the AI's guesses are still to be asked for (GET .../map/ai)
    sheet: str
    sheet_names: list[str]
    header_rows: int
    header_max: int
    filename: str


class StaffImportAiOut(Schema):
    suggestions: dict[str, str]  # {column index as str: field key}, only for columns the plain match left empty
    failed: bool = False  # True when the AI provider failed; the suggestions are then empty


class StaffImportMapIn(Schema):
    columns: dict[str, str]  # {column index as str: field key, or "" for none}
    defaults: dict[str, str] = {}  # the fixed values as typed; the start date as ISO (YYYY-MM-DD)
    date_format: str  # "iso", "slash" or "dmy"
    ai: dict[str, str] = {}  # the AI's suggestions as the page showed them; checked for shape, never stored


class StaffImportSaveOut(Schema):
    ok: bool  # True: saved, and the user goes on to the preview
    errors: list[str]
    missing: list[str]  # labels of the required fields with neither a column nor a fixed value


class StaffImportRereadIn(Schema):
    sheet: str
    header_rows: int  # 1 to 10


class StaffImportRereadOut(Schema):
    ok: bool  # True: the sheet and heading rows are saved and the old mapping is dropped
    errors: list[str]


class StaffImportConflictOut(Schema):
    code: str  # "wrong_step" or "unreadable"
    step: str | None = None  # wrong_step: where the draft is now: "map", "preview" or "result"
    detail: str | None = None  # unreadable: the line to show the user


def _json_no_store(body: dict[str, object], status: int) -> JsonResponse:
    response = JsonResponse(body, status=status)
    response["Cache-Control"] = "no-store"
    return response


def _map_refusal(exc: Exception) -> JsonResponse:
    """The answer for a map-step call that cannot go on (see MAP_ERRORS)."""
    if isinstance(exc, PermissionDenied):
        return _forbidden()
    if isinstance(exc, Http404):
        return _refusal(ApiError(404, [NOT_FOUND], code="not_found"))
    if isinstance(exc, service.WrongStep):
        return _json_no_store({"code": "wrong_step", "step": exc.step}, 409)
    return _json_no_store({"code": "unreadable", "detail": str(exc)}, 409)


def _map_out(page: service.MapPage) -> dict[str, object]:
    return {
        "columns": [
            {"index": column.index, "label": column.label, "key": column.key, "ai": column.ai}
            for column in page.columns
        ],
        "fields": [{"key": field.key, "label": field.label} for field in page.fields],
        "defaults": page.defaults,
        "date_format": page.date_format,
        "date_formats": [{"value": value, "label": label} for value, label in page.date_formats],
        "work_condition_choices": list(page.work_condition_choices),
        "choices": page.choices,
        "ignored": page.ignored,
        "allow_salary": page.allow_salary,
        "ai_pending": page.ai_pending,
        "sheet": page.sheet,
        "sheet_names": page.sheet_names,
        "header_rows": page.header_rows,
        "header_max": max(service.HEADER_ROWS),
        "filename": page.filename,
    }


@staff_import_router.get(
    "/{pk}/map",
    auth=django_auth,
    response={200: StaffImportMapOut, 403: ErrorOut, 404: ErrorOut, 409: StaffImportConflictOut},
)
def staff_import_map(request: HttpRequest, response: HttpResponse, pk: UUID) -> HttpResponse | dict[str, object]:
    """The column map of an uploaded draft: the guesses of a first visit, or the map as saved."""
    user = request_user(request)
    try:
        page = service.map_page(user, service.draft_of(user, pk))
    except MAP_ERRORS as exc:
        return _map_refusal(exc)
    response["Cache-Control"] = "no-store"
    return _map_out(page)


@staff_import_router.get(
    "/{pk}/map/ai",
    auth=django_auth,
    response={200: StaffImportAiOut, 403: ErrorOut, 404: ErrorOut, 409: StaffImportConflictOut},
)
def staff_import_map_ai(request: HttpRequest, response: HttpResponse, pk: UUID) -> HttpResponse | dict[str, object]:
    """The AI's column guesses for the columns the plain match left empty. A provider failure is 200, failed true."""
    user = request_user(request)
    try:
        suggestions, failed = service.ai_guesses_checked(user, service.draft_of(user, pk))
    except MAP_ERRORS as exc:
        return _map_refusal(exc)
    response["Cache-Control"] = "no-store"
    return {"suggestions": suggestions, "failed": failed}


@staff_import_router.post(
    "/{pk}/map/reread",
    auth=django_auth,
    response={200: StaffImportRereadOut, 403: ErrorOut, 404: ErrorOut, 409: StaffImportConflictOut},
)
def staff_import_map_reread(
    request: HttpRequest, response: HttpResponse, pk: UUID, payload: StaffImportRereadIn
) -> HttpResponse | dict[str, object]:
    """Another sheet or another number of heading rows. The old mapping is dropped when it is saved."""
    user = request_user(request)
    try:
        line = service.reread(service.draft_of(user, pk), payload.sheet, payload.header_rows)
    except MAP_ERRORS as exc:
        return _map_refusal(exc)
    response["Cache-Control"] = "no-store"
    return {"ok": not line, "errors": [line] if line else []}


@staff_import_router.post(
    "/{pk}/map",
    auth=django_auth,
    response={200: StaffImportSaveOut, 403: ErrorOut, 404: ErrorOut, 409: StaffImportConflictOut},
)
def staff_import_map_save(
    request: HttpRequest, response: HttpResponse, pk: UUID, payload: StaffImportMapIn
) -> HttpResponse | dict[str, object]:
    """Checks and saves the column map. Nothing is saved on an error; ok true means saved."""
    user = request_user(request)
    # Only pairs that read as a column index and a known field go on; the service drops anything else as well.
    ai_cols = ",".join(
        f"{index}:{key}" for index, key in payload.ai.items() if index.isascii() and index.isdecimal() and key in BY_KEY
    )
    try:
        result = service.save_map(
            user,
            service.draft_of(user, pk),
            payload.columns,
            payload.defaults,
            payload.date_format,
            ai_cols=ai_cols,
        )
    except MAP_ERRORS as exc:
        return _map_refusal(exc)
    response["Cache-Control"] = "no-store"
    return {"ok": result.ok, "errors": result.errors, "missing": result.missing}


# The preview, run, result and rejected rows. They use the same refusals as the map step (MAP_ERRORS, _map_refusal).
# A run refused by a rule answers 200 with ok false and the Mongolian line from PREVIEW_ERRORS.


class StaffImportPreviewRow(Schema):
    number: int  # the row's number in the sheet
    name: str  # family name and given name
    identity: str  # register or passport number, or ""
    department: str
    position: str
    status: str  # "new", "duplicate" or "error"
    status_label: str  # the Mongolian word for the status
    note: str  # why the row is a duplicate or an error; "" when it is new


class StaffImportListSheet(Schema):
    title: str  # the personal-tab list's title
    total: int  # rows in the sheet
    ok: int
    refused: int
    notes: list[str]  # up to five «Мөр N: reason» lines of the refused rows


class StaffImportPreviewOut(Schema):
    filename: str
    busy: str  # the busy line for a running draft, else ""; with busy set every count is 0
    busy_link: bool  # True when the busy line offers a new upload (the run is dead)
    new: int
    duplicates: int
    errors: int
    new_departments: list[str]
    new_positions: list[str]
    ignored: list[str]  # headings of salary columns this user does not import
    lists: list[StaffImportListSheet]
    rows: list[StaffImportPreviewRow]  # the first 100 rows
    total_rows: int
    confirm_above: int  # more new people than this: the typed count is needed
    needs_confirm: bool
    can_download_rejected_instead: bool  # no new people, but refused rows: the screen offers the rejected-rows file


class StaffImportRunIn(Schema):
    confirm_count: str = ""  # the typed count, needed only above confirm_above new people


class StaffImportRunOut(Schema):
    ok: bool  # True: the import ran
    code: str | None = None  # file, none, count, busy or claimed when ok is false
    detail: str | None = None  # the Mongolian line for the code


class StaffImportResultListItem(Schema):
    title: str
    added: int
    refused: int


class StaffImportResultOut(Schema):
    filename: str
    finished_on: str | None  # "YYYY-MM-DD", None when the import has no finish time
    created: int
    duplicates: int
    rejected: int
    list_results: list[StaffImportResultListItem]
    list_refused: int
    can_download_rejected: bool  # True when the rejected rows can be downloaded


def _preview_row_out(row: service.PreviewRow) -> dict[str, object]:
    return {
        "number": row.number,
        "name": row.name,
        "identity": row.identity,
        "department": row.department,
        "position": row.position,
        "status": row.status,
        "status_label": STATUS_LOOK[row.status][0],
        "note": row.note,
    }


def _preview_out(page: service.PreviewPage) -> dict[str, object]:
    return {
        "filename": page.filename,
        "busy": page.busy,
        "busy_link": page.link,
        "new": page.new,
        "duplicates": page.duplicates,
        "errors": page.errors,
        "new_departments": page.new_departments,
        "new_positions": page.new_positions,
        "ignored": page.ignored,
        "lists": [
            {"title": sheet.title, "total": sheet.total, "ok": sheet.ok, "refused": sheet.refused, "notes": sheet.notes}
            for sheet in page.lists
        ],
        "rows": [_preview_row_out(row) for row in page.rows],
        "total_rows": page.total_rows,
        "confirm_above": page.confirm_above,
        "needs_confirm": page.needs_confirm,
        "can_download_rejected_instead": not page.new and page.errors > 0,
    }


@staff_import_router.get(
    "/{pk}/preview",
    auth=django_auth,
    response={200: StaffImportPreviewOut, 403: ErrorOut, 404: ErrorOut, 409: StaffImportConflictOut},
)
def staff_import_preview(request: HttpRequest, response: HttpResponse, pk: UUID) -> HttpResponse | dict[str, object]:
    """What the import would do, row by row (the first 100). A running draft answers the busy line with no counts."""
    user = request_user(request)
    try:
        page = service.preview_page(user, service.draft_of(user, pk))
    except MAP_ERRORS as exc:
        return _map_refusal(exc)
    response["Cache-Control"] = "no-store"
    return _preview_out(page)


@staff_import_router.post(
    "/{pk}/run",
    auth=django_auth,
    response={200: StaffImportRunOut, 403: ErrorOut, 404: ErrorOut, 409: StaffImportConflictOut},
)
def staff_import_run(
    request: HttpRequest, response: HttpResponse, pk: UUID, payload: StaffImportRunIn
) -> HttpResponse | dict[str, object]:
    """Runs the import. A refused run answers 200 with ok false and the line; an imported draft is 409."""
    user = request_user(request)
    try:
        code = service.start_run(user, service.draft_of(user, pk), payload.confirm_count)
    except MAP_ERRORS as exc:
        return _map_refusal(exc)
    if code:
        return _json_no_store({"ok": False, "code": code, "detail": PREVIEW_ERRORS[code]}, 200)
    return _json_no_store({"ok": True}, 200)


@staff_import_router.get(
    "/{pk}/result",
    auth=django_auth,
    response={200: StaffImportResultOut, 403: ErrorOut, 404: ErrorOut, 409: StaffImportConflictOut},
)
def staff_import_result(request: HttpRequest, response: HttpResponse, pk: UUID) -> HttpResponse | dict[str, object]:
    """What the finished import did: the counts, the list sheets, and whether the rejected rows can be downloaded."""
    user = request_user(request)
    try:
        page = service.result_page(service.draft_of(user, pk))
    except MAP_ERRORS as exc:
        return _map_refusal(exc)
    response["Cache-Control"] = "no-store"
    return {
        "filename": page.filename,
        "finished_on": page.finished_on.isoformat() if page.finished_on else None,
        "created": page.created,
        "duplicates": page.duplicates,
        "rejected": page.rejected,
        "list_results": [
            {"title": title, "added": added, "refused": refused} for title, added, refused in page.list_results
        ],
        "list_refused": page.list_refused,
        "can_download_rejected": page.can_download_rejected,
    }


@staff_import_router.get(
    "/{pk}/rejected",
    auth=django_auth,
    response={200: None, 403: ErrorOut, 404: ErrorOut, 409: StaffImportConflictOut},
)
def staff_import_rejected(request: HttpRequest, pk: UUID) -> HttpResponse:
    """The rejected rows of a finished import, as an .xlsx. Writes one export line to the audit log."""
    user = request_user(request)
    try:
        draft = service.draft_of(user, pk)
        content = service.rejected_file_of(draft)
    except MAP_ERRORS as exc:
        return _map_refusal(exc)
    response = HttpResponse(content, content_type=XLSX)
    # An ASCII name for old clients, and the Mongolian name for the rest (RFC 5987).
    response["Content-Disposition"] = (
        f"attachment; filename=\"rejected-rows.xlsx\"; filename*=UTF-8''{quote(REJECTED_NAME)}"
    )
    response["Cache-Control"] = "no-store"
    record_export(
        request,
        "staff_import_rejected_download",
        "Алдаатай мөрүүд",
        rows=draft.rejected_count + sum(counts[1] for counts in (draft.list_results or {}).values()),
    )
    return response
