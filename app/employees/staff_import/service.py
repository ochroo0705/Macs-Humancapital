"""The rules of the staff Excel import, with no request: the upload, the column map, the preview, the run and the
result. The Django screens in views.py are thin callers. Every function takes the user and the draft; none reads a
request. A function that is called at the wrong step raises WrongStep, and the caller sends the user to that step."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from accounts.models import User
from accounts.roles import ADMIN
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from macs.models import Country, Department, Position

from employees import access
from employees.models import STAFF_IMPORT_DATE_FORMATS, StaffImportDraft, StaffImportSettings
from employees.services.personal_writes import TITLES
from employees.staff_import import ai_match, matching, plan, reader, run
from employees.staff_import.fields import BY_KEY, FIELDS, ImportField
from employees.staff_import.rows import DATE_FORMATS

CONFIRM_ABOVE = 20  # more new people than this: the user must type the count
PREVIEW_ROWS = 100
RETENTION = timedelta(days=7)
RECENT_LIMIT = 10
HEADER_ROWS = range(1, 11)
DEFAULT_KEYS = ("start", "department", "position", "branch", "citizenship", "work_conditions")
WORK_CONDITION_CHOICES = ("Хэвийн", "Хүнд", "Бусад")
UNFINISHED = "Импорт дуусаагүй байна. Файлыг дахин оруулна уу."
IN_PROGRESS = "Импорт явагдаж байна. Хэдэн секундын дараа хуудсаа шинэчилнэ үү."
SHEET_OR_HEADER_ERROR = "Хуудас эсвэл толгой мөрийн тоо буруу байна."
_STEPS = {"uploaded": "map", "running": "preview", "imported": "result"}


class UploadError(ValueError):
    """A file the upload refuses. The message is the Mongolian line shown under the file box."""


class WrongStep(Exception):
    """The draft is at another step. `step` is where the user belongs: "map", "preview" or "result"."""

    def __init__(self, step: str) -> None:
        super().__init__(step)
        self.step = step


@dataclass
class MapColumn:
    index: int
    label: str
    key: str
    ai: bool


@dataclass
class MapPage:
    filename: str
    sheet: str
    sheet_names: list[str]
    header_rows: int
    columns: list[MapColumn]
    fields: list[ImportField]
    defaults: dict[str, str]
    start: str
    date_format: str
    date_formats: list[tuple[str, str]]
    work_condition_choices: tuple[str, ...]
    choices: dict[str, list[str]]
    ignored: list[str]
    allow_salary: bool
    ai_pending: bool


@dataclass
class SaveResult:
    """The outcome of a save. `page` is the map as the user typed it, set only when nothing was saved, so the
    screen can show it again. It is an addition to the plan's fields: the screen needs it to keep the typed values."""

    errors: list[str]
    missing: list[str]
    page: MapPage | None = None

    @property
    def ok(self) -> bool:
        return not self.errors and not self.missing


@dataclass
class PreviewRow:
    number: int
    name: str
    identity: str
    department: str
    position: str
    status: str  # new | duplicate | error
    note: str


@dataclass
class ListSheet:
    title: str
    total: int
    ok: int
    refused: int
    notes: list[str]


@dataclass
class PreviewPage:
    busy: str = ""  # IN_PROGRESS or UNFINISHED for a running draft, else ""
    link: bool = False  # true when the unfinished message offers a new upload
    filename: str = ""
    new: int = 0
    duplicates: int = 0
    errors: int = 0
    new_departments: list[str] = field(default_factory=list)
    new_positions: list[str] = field(default_factory=list)
    rows: list[PreviewRow] = field(default_factory=list)
    total_rows: int = 0
    confirm_above: int = CONFIRM_ABOVE
    needs_confirm: bool = False
    ignored: list[str] = field(default_factory=list)
    lists: list[ListSheet] = field(default_factory=list)


@dataclass
class ResultPage:
    filename: str
    finished_on: date | None
    created: int
    duplicates: int
    rejected: int
    list_results: list[tuple[str, int, int]]  # (list title, added, refused)
    list_refused: int
    can_download_rejected: bool


def _is_admin(user: User) -> bool:
    return user.groups.filter(name=ADMIN).exists()


def _names(qs: Any) -> list[str]:
    return [name for name in qs.values_list("name", flat=True) if name and name.strip()]


def _iso(text: str, date_format: str) -> str:
    """A stored start date in the draft's format, as the ISO value a date box shows. Empty when it does not read."""
    pattern = DATE_FORMATS.get(date_format, DATE_FORMATS["iso"])[1]
    try:
        return datetime.strptime(text, pattern).date().isoformat()
    except ValueError:
        return ""


def _choices(user: User) -> dict[str, list[str]]:
    return {
        "departments": _names(Department.objects.exclude(ext__active=False).order_by("name")),
        "positions": _names(Position.objects.exclude(ext__active=False).order_by("name")),
        "branches": _names(access.branch_choices(user).order_by("name")),
        "countries": _names(Country.objects.order_by("name")),
    }


def _ignored(headings: list[str], mapping: dict[str, str], remembered: dict[str, str]) -> list[str]:
    """Headings of the salary columns this user does not import. A column mapped to a salary field is one; so is a
    column with no mapping whose heading looks like a salary field. A column the user kept for another field is not."""
    found: list[str] = []
    for index, heading in enumerate(headings):
        key = mapping.get(str(index))
        if key is not None:
            if key in BY_KEY and BY_KEY[key].needs_salary:
                found.append(heading)
        elif matching.ignored_salary_headings([heading], remembered=remembered):
            found.append(heading)
    return found


def _purge_old_drafts() -> None:
    """Abandoned drafts older than RETENTION are deleted with their staff data. An import that finished is kept as the
    record of what was imported; only its rejected-rows file (which holds staff data) is dropped."""
    cutoff = timezone.now() - RETENTION
    StaffImportDraft.objects.filter(created_at__lt=cutoff).exclude(state="imported").delete()
    StaffImportDraft.objects.filter(created_at__lt=cutoff, state="imported").update(data=b"", rejected_file=None)


def _first_staff_sheet(data: bytes) -> str:
    """The first sheet that has staff rows. An empty sheet is skipped; if none has rows, the no-data error is raised."""
    for name in reader.sheet_names(data):
        try:
            reader.read_rows(data, name, 1)
        except reader.ImportFileError as exc:
            if str(exc) != reader.NO_DATA:
                raise
            continue
        return name
    raise reader.ImportFileError(reader.NO_DATA)


def _headings(draft: StaffImportDraft) -> list[str]:
    headings, _ = reader.read_rows(bytes(draft.data), draft.sheet, draft.header_rows)
    return headings


def _at_step(draft: StaffImportDraft, step: str) -> None:
    """Refuses a draft that is not at `step`; the caller sends the user to the step the draft is at."""
    if step_of(draft) != step:
        raise WrongStep(step_of(draft))


def draft_of(user: User, pk: Any) -> StaffImportDraft:
    """The draft, if the user may see it: they need the manage right, and the draft is theirs or the user is Admin.
    Anyone else gets 404, the same answer as a missing id."""
    if not access.can_manage(user):
        raise PermissionDenied
    draft = get_object_or_404(StaffImportDraft, pk=pk)
    if draft.created_by_id != user.pk and not _is_admin(user):
        raise Http404
    return draft


def step_of(draft: StaffImportDraft) -> str:
    """The step a draft is at: "map" after upload, "preview" while it runs, "result" once imported."""
    return _STEPS.get(draft.state, "map")


def upload(user: User, name: str, size: int | None, data: bytes) -> StaffImportDraft:
    """Stores an uploaded workbook as a new draft. A file that is not an .xlsx, is too big, or has no staff rows is
    refused with UploadError and no draft is made. `size` is the size the upload reports; `data` may be cut short
    when it is larger than the limit, since only its length past the limit matters."""
    _purge_old_drafts()
    if not name.lower().endswith(".xlsx"):
        raise UploadError("Зөвхөн .xlsx файл оруулна уу.")
    if (size if size is not None else len(data)) > reader.MAX_BYTES:
        raise UploadError(f"Файл хэт том байна. Дээд хэмжээ {reader.MAX_BYTES // (1024 * 1024)} МБ.")
    try:
        sheet = _first_staff_sheet(data)  # refuse a file with no staff rows here, not on the next screen
    except reader.ImportFileError as exc:
        raise UploadError(str(exc)) from exc
    return StaffImportDraft.objects.create(created_by=user, filename=name[:200], data=data, sheet=sheet)


def recent_imports(user: User) -> list[StaffImportDraft]:
    """The user's last finished imports, newest first. Old drafts are purged first."""
    _purge_old_drafts()
    return list(
        StaffImportDraft.objects.filter(created_by=user, state="imported").order_by("-finished_at")[:RECENT_LIMIT]
    )


def _posted_mapping(
    columns: Mapping[str, str], headings: list[str], allow_salary: bool
) -> tuple[dict[str, str], list[str]]:
    """{column index as str: field key} from the typed columns. Blank columns and salary fields the user may not use
    are left out; a field chosen for two columns is an error."""
    mapping: dict[str, str] = {}
    errors: list[str] = []
    for index in range(len(headings)):
        key = columns.get(str(index), "")
        if not key:
            continue
        if key not in BY_KEY:
            errors.append("Талбарын сонголт буруу байна.")
            continue
        if BY_KEY[key].needs_salary and not allow_salary:
            continue
        if key in mapping.values():
            errors.append(f"«{BY_KEY[key].label}» талбарыг хоёр баганад холбосон байна.")
            continue
        mapping[str(index)] = key
    return mapping, errors


def _posted_defaults(
    values: Mapping[str, str], date_format: str, choices: dict[str, list[str]]
) -> tuple[dict[str, str], list[str]]:
    """The fixed values as typed, in the form the import reads them: the start date (ISO as typed) in the chosen date
    format."""
    defaults: dict[str, str] = {}
    errors: list[str] = []
    for key in DEFAULT_KEYS:
        value = values.get(key, "").strip()
        if not value:
            continue
        if key == "start":
            try:
                value = date.fromisoformat(value).strftime(DATE_FORMATS[date_format][1])
            except ValueError:
                errors.append("Анх ажилд орсон огноо буруу байна.")
                continue
        elif key == "branch" and value not in choices["branches"]:
            errors.append("Салбар буруу байна.")
            continue
        elif key == "citizenship" and value not in choices["countries"]:
            errors.append("Иргэншил буруу байна.")
            continue
        elif key == "work_conditions" and value not in WORK_CONDITION_CHOICES:
            errors.append("Ажлын нөхцөл буруу байна.")
            continue
        defaults[key] = value
    return defaults, errors


def _ai_cols_of(text: str) -> dict[str, str]:
    """The AI suggestions the page carried, as its hidden `ai_cols` field lists them: `index:key` pairs. Anything that
    is not an ASCII column index and a known field key is dropped. A badge is shown only where the posted field still
    equals the suggested key, so a tampered value can add a badge only where the posted value matches it."""
    suggestions: dict[str, str] = {}
    for item in text.split(","):
        index, sep, key = item.partition(":")
        if not sep or not index.isascii() or not index.isdecimal() or key not in BY_KEY:
            continue
        suggestions.setdefault(index, key)
    return suggestions


def _map_page(
    user: User,
    draft: StaffImportDraft,
    headings: list[str],
    *,
    mapping: dict[str, str],
    defaults: dict[str, str],
    start: str,
    date_format: str,
    ai_suggested: dict[str, str] | None = None,
    ai_pending: bool = False,
) -> MapPage:
    allow_salary = access.can_manage_salary(user)
    settings_row = StaffImportSettings.get()
    shown = {index: key for index, key in mapping.items() if allow_salary or not BY_KEY[key].needs_salary}
    suggested = ai_suggested or {}
    columns = [
        MapColumn(
            index=index,
            label=heading or f"Багана {index + 1}",
            key=shown.get(str(index), ""),
            ai=str(index) in shown and suggested.get(str(index)) == shown[str(index)],
        )
        for index, heading in enumerate(headings)
    ]
    return MapPage(
        filename=draft.filename,
        sheet=draft.sheet,
        sheet_names=reader.sheet_names(bytes(draft.data)),
        header_rows=draft.header_rows,
        columns=columns,
        fields=[field for field in FIELDS if allow_salary or not field.needs_salary],
        defaults={key: (start if key == "start" else defaults.get(key, "")) for key in DEFAULT_KEYS},
        start=start,
        date_format=date_format,
        date_formats=STAFF_IMPORT_DATE_FORMATS,
        work_condition_choices=WORK_CONDITION_CHOICES,
        choices=_choices(user),
        ignored=[] if allow_salary else _ignored(headings, mapping, settings_row.mapping),
        allow_salary=allow_salary,
        ai_pending=ai_pending,
    )


def saved_map_page(user: User, draft: StaffImportDraft) -> MapPage:
    """The map as it was saved (or as it stands, with no mapping yet): the columns, the fixed values and the date
    format the draft holds. Nothing is guessed and no AI is asked."""
    _at_step(draft, "map")
    return _map_page(
        user,
        draft,
        _headings(draft),
        mapping=dict(draft.mapping),
        defaults=dict(draft.defaults),
        start=_iso(str(draft.defaults.get("start", "")), draft.date_format),
        date_format=draft.date_format,
    )


def map_page(user: User, draft: StaffImportDraft) -> MapPage:
    """The map screen. A saved mapping is shown as saved. A first visit guesses the columns from the headings and the
    remembered choices, and says whether the AI is still to be asked (`ai_pending`)."""
    _at_step(draft, "map")
    if draft.mapping:
        return saved_map_page(user, draft)
    headings = _headings(draft)
    allow_salary = access.can_manage_salary(user)
    settings_row = StaffImportSettings.get()
    mapping = matching.auto_match(headings, remembered=settings_row.mapping, allow_salary=allow_salary)
    return _map_page(
        user,
        draft,
        headings,
        mapping=mapping,
        defaults={key: value for key, value in settings_row.defaults.items() if key != "start"},
        start="",
        date_format=settings_row.date_format,
        ai_pending=ai_match.will_ask(headings, mapping, allow_salary=allow_salary),
    )


def ai_guesses(user: User, draft: StaffImportDraft) -> dict[str, str]:
    """The AI's column guesses for a first visit, for the columns the plain matcher left empty. Empty once a mapping
    was saved. The slow call is made here, so the map page itself never waits for it."""
    return ai_guesses_checked(user, draft)[0]


def ai_guesses_checked(user: User, draft: StaffImportDraft) -> tuple[dict[str, str], bool]:
    """As ai_guesses, and True as the second item only when the AI provider failed (the page says so)."""
    _at_step(draft, "map")
    if draft.mapping:
        return {}, False
    headings = _headings(draft)
    allow_salary = access.can_manage_salary(user)
    settings_row = StaffImportSettings.get()
    mapping = matching.auto_match(headings, remembered=settings_row.mapping, allow_salary=allow_salary)
    return ai_match.suggest_columns_checked(headings, mapping, allow_salary=allow_salary)


def reread(draft: StaffImportDraft, sheet: str, header_rows: int) -> str:
    """Another sheet or another number of heading rows: the headings are read again, so the old mapping is dropped.
    Returns the error line, or "" once the new sheet and heading rows are saved."""
    _at_step(draft, "map")
    if sheet not in reader.sheet_names(bytes(draft.data)) or header_rows not in HEADER_ROWS:
        return SHEET_OR_HEADER_ERROR
    draft.sheet = sheet
    draft.header_rows = header_rows
    draft.mapping = {}
    draft.save(update_fields=["sheet", "header_rows", "mapping"])
    return ""


def save_map(
    user: User,
    draft: StaffImportDraft,
    columns: Mapping[str, str],
    defaults: Mapping[str, str],
    date_format: str,
    *,
    ai_cols: str = "",
) -> SaveResult:
    """Checks and saves the column map. `columns` is {column index as str: field key or ""}; `defaults` is the fixed
    values as typed, the start date in ISO. `ai_cols` is the hidden field the AI badges came from. Nothing is saved
    when there is an error or a required field is missing; the result then carries the map as typed."""
    _at_step(draft, "map")
    headings = _headings(draft)
    allow_salary = access.can_manage_salary(user)
    settings_row = StaffImportSettings.get()
    mapping, errors = _posted_mapping(columns, headings, allow_salary)
    if date_format not in DATE_FORMATS:
        errors.append("Огнооны хэлбэр буруу байна.")
        date_format = draft.date_format
    typed = {key: defaults.get(key, "").strip() for key in DEFAULT_KEYS}
    clean, default_errors = _posted_defaults(typed, date_format, _choices(user))
    errors += default_errors
    missing = matching.missing_required(mapping, clean)
    if errors or missing:
        # The typed values, not the converted ones, so nothing the user typed is lost.
        page = _map_page(
            user,
            draft,
            headings,
            mapping=mapping,
            defaults={key: value for key, value in typed.items() if key != "start"},
            start=typed["start"],
            date_format=date_format,
            ai_suggested=_ai_cols_of(ai_cols),
        )
        return SaveResult(errors, missing, page)

    draft.mapping = mapping
    draft.defaults = clean
    draft.date_format = date_format
    draft.save(update_fields=["mapping", "defaults", "date_format"])
    # A start date is for one import only, so it is not remembered for the next one.
    remembered = {key: value for key, value in clean.items() if key != "start"}
    matching.remember(settings_row, headings, mapping, remembered, date_format)
    return SaveResult([], [])


def _list_notes(rows: list[Any]) -> list[str]:
    """Up to five «row N: reason» lines of the refused rows of one list sheet."""
    return [f"Мөр {row.number}: {'; '.join(row.errors)}" for row in rows if row.status != "ok"][:5]


def _preview_row(row: Any, dept_names: dict[int, str], pos_names: dict[int, str]) -> PreviewRow:
    values = row.values
    department = dept_names[values["department_id"]] if "department_id" in values else values.get("department", "")
    position = pos_names[values["position_id"]] if "position_id" in values else values.get("position", "")
    return PreviewRow(
        number=row.number,
        name=f"{values.get('family_name', '')} {values.get('given_name', '')}".strip(),
        identity=values.get("register_no") or values.get("passport_no") or "",
        department=department,
        position=position,
        status=row.status,
        note="; ".join(row.errors) or row.note,
    )


def preview_page(user: User, draft: StaffImportDraft) -> PreviewPage:
    """What an import would do, counted and shown row by row (the first PREVIEW_ROWS). Writes nothing. A running draft
    gives the busy line instead: a run that started within run.STALE_AFTER is still going, an older one is dead."""
    if draft.state == "running":
        fresh = draft.started_at is not None and timezone.now() - draft.started_at < run.STALE_AFTER
        return PreviewPage(busy=IN_PROGRESS if fresh else UNFINISHED, link=not fresh, filename=draft.filename)
    if draft.state == "imported":
        raise WrongStep("result")
    if not draft.mapping:
        raise WrongStep("map")
    allow_salary = access.can_manage_salary(user)
    preview = plan.build_preview(draft, allow_salary=allow_salary, user=user)
    headings = _headings(draft)
    ignored = [] if allow_salary else _ignored(headings, draft.mapping, StaffImportSettings.get().mapping)
    dept_names = dict(Department.objects.values_list("id", "name"))
    pos_names = dict(Position.objects.values_list("id", "name"))
    return PreviewPage(
        busy="",
        link=False,
        filename=draft.filename,
        new=preview.new,
        duplicates=preview.duplicates,
        errors=preview.errors,
        new_departments=preview.new_departments,
        new_positions=preview.new_positions,
        rows=[_preview_row(row, dept_names, pos_names) for row in preview.rows[:PREVIEW_ROWS]],
        total_rows=len(preview.rows),
        needs_confirm=preview.new > CONFIRM_ABOVE,
        ignored=ignored,
        lists=[
            ListSheet(
                title=sheet.sheet.title,
                total=len(sheet.rows),
                ok=sheet.ok,
                refused=sheet.refused,
                notes=_list_notes(sheet.rows),
            )
            for sheet in preview.lists.values()
        ],
    )


def start_run(user: User, draft: StaffImportDraft, confirm_count: str) -> str:
    """Runs the import. Returns "" when it ran, or the reason it did not: file, none, count, busy or claimed. The
    typed count is needed only above CONFIRM_ABOVE new people."""
    _at_step(draft, "map")
    if not draft.mapping:
        raise WrongStep("map")  # no column map saved yet: nothing to import, the draft is not consumed
    allow_salary = access.can_manage_salary(user)
    try:
        preview = plan.build_preview(draft, allow_salary=allow_salary, user=user)
    except reader.ImportFileError:
        return "file"
    if preview.new == 0 and preview.errors == 0:
        return "none"  # nothing in the file at all
    if preview.new > CONFIRM_ABOVE:
        typed = confirm_count.strip()
        if not typed.isdecimal() or int(typed) != preview.new:
            return "count"
    try:
        run.run_import(draft, by=user, allow_salary=allow_salary)
    except run.DraftBusy:
        return "busy"  # another import is running
    except run.DraftNotAvailable:
        return "claimed"  # only the claim step means "already imported"
    return ""


def result_page(draft: StaffImportDraft) -> ResultPage:
    """What the finished import did: the counts, the list sheets, and whether the rejected rows can be downloaded."""
    _at_step(draft, "result")
    list_results = [
        (TITLES[kind], counts[0], counts[1]) for kind, counts in (draft.list_results or {}).items() if kind in TITLES
    ]
    return ResultPage(
        filename=draft.filename,
        finished_on=timezone.localtime(draft.finished_at).date() if draft.finished_at else None,
        created=draft.created_count,
        duplicates=draft.duplicate_count,
        rejected=draft.rejected_count,
        list_results=list_results,
        list_refused=sum(refused for _, _, refused in list_results),
        can_download_rejected=bool(draft.rejected_file),
    )


def rejected_file_of(draft: StaffImportDraft) -> bytes:
    """The rejected-rows workbook of a finished import. The rows also hold refused list rows, so this is not only the
    rejected count. Http404 when the import is not finished or kept no file."""
    if draft.state != "imported" or not draft.rejected_file:
        raise Http404
    return bytes(draft.rejected_file)
