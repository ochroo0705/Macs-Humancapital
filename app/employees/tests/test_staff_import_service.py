"""The import rules as a request-free service: the same answers the screens give, with no request object."""

import io
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from accounts.models import User
from assistant import providers
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.utils import timezone
from openpyxl import Workbook

from employees.models import StaffImportDraft, StaffImportSettings
from employees.staff_import import plan, run
from employees.staff_import.fields import BY_KEY, FIELDS
from employees.staff_import.matching import REGISTER_OR_PASSPORT_LABEL
from employees.staff_import.plan import Preview
from employees.staff_import.reader import NO_DATA, NOT_XLSX
from employees.staff_import.run import DraftNotAvailable
from employees.staff_import.service import (
    IN_PROGRESS,
    UNFINISHED,
    UploadError,
    WrongStep,
    ai_guesses,
    draft_of,
    map_page,
    preview_page,
    recent_imports,
    rejected_file_of,
    reread,
    result_page,
    save_map,
    start_run,
    step_of,
    upload,
)

SHEET = "Ажилтан"
KEYS = ("family_name", "given_name", "register_no", "start", "department", "position", "base_salary")
HEADINGS = ["Овог", "Нэр", "Регистр", "Ажилд орсон огноо", "Хэлтэс", "Албан тушаал", "Цалин"]
NO_SALARY_KEYS = KEYS[:-1]


def make_xlsx(rows: list[list[object]], headings: list[str] = HEADINGS) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = SHEET
    ws.append(headings)
    for row in rows:
        ws.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def person(serial: int, **changes: Any) -> list[object]:
    cells: dict[str, Any] = {
        "family_name": "Бат",
        "given_name": f"Дорж{serial}",
        "register_no": f"УБ991122{serial:02d}",
        "start": date(2026, 3, 1),
        "department": "Санхүү",
        "position": "Нягтлан",
        "base_salary": 1500000,
        **changes,
    }
    return [cells[key] for key in KEYS]

pytestmark = pytest.mark.django_db

UNKNOWN = "Төрсөн өдөр"  # not an alias, so the plain matcher leaves this column for the AI
UNKNOWN_HEADINGS = [*HEADINGS[:-1], UNKNOWN]
SALARY_KEY = next(field.key for field in FIELDS if field.needs_salary)
NO_SALARY_COLUMNS = {str(index): key for index, key in enumerate(NO_SALARY_KEYS)}
ALL_COLUMNS = {str(index): key for index, key in enumerate(KEYS)}
DATE_TEXT = "2026-03-01"
PASSWORD = "x-long-pass-123"  # noqa: S105


class FakeAssistant:
    """Stands in for the configured provider: counts its calls and gives back a fixed reply."""

    def __init__(self, reply: Any = None) -> None:
        self.reply = reply
        self.calls = 0

    def complete_json(self, system: str, user: str) -> Any:
        self.calls += 1
        return self.reply


@pytest.fixture(autouse=True)
def assistant_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test reaches a real provider unless it sets one."""
    monkeypatch.setattr(providers, "get_provider", lambda: None)


def make_user(role: str) -> User:
    user = User.objects.create_user(f"svc_{uuid.uuid4().hex[:10]}", password=PASSWORD)
    user.groups.add(Group.objects.get(name=role))
    return user


def upload_rows(user: User, rows: list[list[object]], headings: list[str] = HEADINGS) -> StaffImportDraft:
    return upload(user, "staff.xlsx", None, make_xlsx(rows, headings=headings))


def mapped(user: User, rows: list[list[object]]) -> StaffImportDraft:
    draft = upload_rows(user, rows)
    result = save_map(user, draft, NO_SALARY_COLUMNS, {}, "iso")
    assert result.ok, result.errors + result.missing
    return draft


def numbered(serials: range) -> list[list[object]]:
    """People with unique, valid register numbers: the first six digits are a birth date, one day per serial."""
    return [
        person(serial, register_no=f"УБ{(date(1980, 1, 1) + timedelta(days=serial)):%y%m%d}12") for serial in serials
    ]


def test_draft_of_needs_manage_right() -> None:
    owner = make_user("HR")
    draft = upload_rows(owner, [person(10)])
    with pytest.raises(PermissionDenied):
        draft_of(make_user("Employee"), draft.pk)
    assert draft_of(owner, draft.pk).pk == draft.pk


def test_draft_of_hides_another_users_draft_but_not_from_admin() -> None:
    owner = make_user("HR")
    draft = upload_rows(owner, [person(10)])
    with pytest.raises(Http404):
        draft_of(make_user("HR"), draft.pk)
    with pytest.raises(Http404):
        draft_of(make_user("HR"), uuid.uuid4())  # a missing id gives the same answer
    assert draft_of(make_user("Admin"), draft.pk).pk == draft.pk


def test_step_of_per_state() -> None:
    assert step_of(StaffImportDraft(state="uploaded")) == "map"
    assert step_of(StaffImportDraft(state="running")) == "preview"
    assert step_of(StaffImportDraft(state="imported")) == "result"


def test_upload_refuses_non_xlsx_oversize_and_empty_workbook_with_the_django_lines() -> None:
    user = make_user("HR")
    with pytest.raises(UploadError) as wrong_ext:
        upload(user, "staff.csv", None, make_xlsx([person(10)]))
    assert str(wrong_ext.value) == "Зөвхөн .xlsx файл оруулна уу."
    too_big = b"0" * (5 * 1024 * 1024 + 1)
    with pytest.raises(UploadError) as oversize:
        upload(user, "staff.xlsx", len(too_big), too_big)
    assert str(oversize.value) == "Файл хэт том байна. Дээд хэмжээ 5 МБ."
    with pytest.raises(UploadError) as junk:
        upload(user, "staff.xlsx", 4, b"junk")
    assert str(junk.value) == NOT_XLSX
    with pytest.raises(UploadError) as empty:
        upload_rows(user, [])  # headings only: no staff rows on any sheet
    assert str(empty.value) == NO_DATA


def test_upload_skips_an_empty_first_sheet() -> None:
    user = make_user("HR")
    wb = Workbook()
    first = wb.active
    assert first is not None
    first.title = "Хоосон"
    second = wb.create_sheet(SHEET)
    second.append(HEADINGS)
    second.append(person(10))
    buffer = io.BytesIO()
    wb.save(buffer)
    assert upload(user, "staff.xlsx", None, buffer.getvalue()).sheet == SHEET


def test_upload_creates_no_draft_on_refusal() -> None:
    user = make_user("HR")
    with pytest.raises(UploadError):
        upload(user, "staff.csv", None, make_xlsx([person(10)]))
    with pytest.raises(UploadError):
        upload_rows(user, [])
    assert not StaffImportDraft.objects.exists()


def test_map_page_first_visit_guesses_columns_and_flags_ai_pending(monkeypatch: pytest.MonkeyPatch) -> None:
    user = make_user("HR")
    draft = upload_rows(user, [person(10)[:6] + [date(1990, 5, 1)]], headings=UNKNOWN_HEADINGS)
    monkeypatch.setattr(providers, "get_provider", lambda: FakeAssistant())
    page = map_page(user, draft)
    assert page.ai_pending is True
    assert page.columns[0].key == "family_name"
    assert page.columns[6].label == UNKNOWN
    assert page.columns[6].key == ""
    assert not any(column.ai for column in page.columns)


def test_map_page_after_save_shows_saved_mapping_and_iso_start() -> None:
    user = make_user("HR")
    draft = upload_rows(user, [person(10)])
    assert save_map(user, draft, NO_SALARY_COLUMNS, {"start": DATE_TEXT}, "iso").ok
    page = map_page(user, draft)
    assert page.start == DATE_TEXT
    assert page.defaults["start"] == DATE_TEXT
    assert [column.key for column in page.columns[: len(NO_SALARY_KEYS)]] == list(NO_SALARY_KEYS)


def test_map_page_hides_salary_fields_and_lists_ignored_salary_headings_without_the_right() -> None:
    hr = make_user("HR")
    draft = upload_rows(hr, [person(10)])
    page = map_page(hr, draft)
    assert SALARY_KEY not in [field.key for field in page.fields]
    assert "Цалин" in page.ignored
    assert page.allow_salary is False
    admin = make_user("Admin")
    assert SALARY_KEY in [field.key for field in map_page(admin, draft).fields]


def test_save_map_two_columns_one_field_is_an_error() -> None:
    user = make_user("HR")
    draft = upload_rows(user, [person(10)])
    result = save_map(user, draft, {"0": "family_name", "1": "family_name"}, {}, "iso")
    assert not result.ok
    assert any("хоёр баганад холбосон байна" in line for line in result.errors)
    draft.refresh_from_db()
    assert draft.mapping == {}


def test_save_map_unknown_key_is_an_error_and_salary_key_without_right_is_dropped() -> None:
    user = make_user("HR")
    draft = upload_rows(user, [person(10)])
    unknown = save_map(user, draft, {"0": "not_a_field"}, {}, "iso")
    assert "Талбарын сонголт буруу байна." in unknown.errors
    result = save_map(user, draft, {**NO_SALARY_COLUMNS, "6": SALARY_KEY}, {"start": DATE_TEXT}, "iso")
    assert result.errors == []
    assert result.ok
    draft.refresh_from_db()
    assert "6" not in draft.mapping
    assert SALARY_KEY not in draft.mapping.values()


def test_save_map_bad_start_date_branch_country_work_conditions_date_format_each_give_their_line() -> None:
    user = make_user("HR")
    draft = upload_rows(user, [person(10)])
    cases = [
        ({"start": "31/12/2026"}, "iso", "Анх ажилд орсон огноо буруу байна."),
        ({"branch": "Үгүй салбар"}, "iso", "Салбар буруу байна."),
        ({"citizenship": "Үгүй улс"}, "iso", "Иргэншил буруу байна."),
        ({"work_conditions": "Тодорхойгүй"}, "iso", "Ажлын нөхцөл буруу байна."),
        ({}, "bogus", "Огнооны хэлбэр буруу байна."),
    ]
    for defaults, date_format, line in cases:
        result = save_map(user, draft, NO_SALARY_COLUMNS, defaults, date_format)
        assert line in result.errors, (defaults, date_format)
        assert not result.ok


def test_save_map_missing_required_lists_the_labels() -> None:
    user = make_user("HR")
    draft = upload_rows(user, [person(10)])
    result = save_map(user, draft, {"1": "given_name"}, {}, "iso")
    assert result.errors == []
    assert not result.ok
    assert BY_KEY["family_name"].label in result.missing
    assert BY_KEY["start"].label in result.missing
    assert REGISTER_OR_PASSPORT_LABEL in result.missing


def test_save_map_remembers_defaults_without_the_start_date() -> None:
    user = make_user("HR")
    draft = upload_rows(user, [person(10)])
    columns = {"0": "family_name", "1": "given_name", "2": "register_no", "4": "department"}
    result = save_map(user, draft, columns, {"start": DATE_TEXT, "position": "Нягтлан"}, "iso")
    assert result.ok
    settings = StaffImportSettings.get()
    assert settings.defaults.get("position") == "Нягтлан"
    assert "start" not in settings.defaults


def test_reread_clears_mapping_and_refuses_unknown_sheet_or_11_header_rows() -> None:
    user = make_user("HR")
    draft = upload_rows(user, [person(10)])
    assert save_map(user, draft, NO_SALARY_COLUMNS, {}, "iso").ok
    draft.refresh_from_db()
    assert draft.mapping
    line = "Хуудас эсвэл толгой мөрийн тоо буруу байна."
    assert reread(draft, "Нет хуудас", 1) == line
    assert reread(draft, SHEET, 11) == line
    draft.refresh_from_db()
    assert draft.mapping
    assert reread(draft, SHEET, 1) == ""
    draft.refresh_from_db()
    assert draft.mapping == {}


def test_ai_guesses_empty_after_save(monkeypatch: pytest.MonkeyPatch) -> None:
    user = make_user("HR")
    draft = upload_rows(user, [person(10)[:6] + [date(1990, 5, 1)]], headings=UNKNOWN_HEADINGS)
    fake = FakeAssistant(reply={"matches": [{"column": 6, "field": "birth_date"}]})
    monkeypatch.setattr(providers, "get_provider", lambda: fake)
    assert ai_guesses(user, draft) == {"6": "birth_date"}
    assert save_map(user, draft, NO_SALARY_COLUMNS, {}, "iso").ok
    draft.refresh_from_db()
    assert ai_guesses(user, draft) == {}
    assert fake.calls == 1


def test_preview_page_counts_rows_and_caps_at_100_with_total() -> None:
    user = make_user("HR")
    draft = mapped(user, numbered(range(10, 115)))  # 105 new people
    page = preview_page(user, draft)
    assert page.busy == ""
    assert page.link is False
    assert page.new == 105
    assert page.total_rows == 105
    assert len(page.rows) == 100
    assert page.confirm_above == 20
    assert page.needs_confirm is True


def test_preview_page_running_fresh_and_stale_lines() -> None:
    user = make_user("HR")
    fresh = StaffImportDraft.objects.create(
        created_by=user, filename="a.xlsx", data=b"", state="running", started_at=timezone.now()
    )
    page = preview_page(user, fresh)
    assert page.busy == IN_PROGRESS
    assert page.link is False
    stale = StaffImportDraft.objects.create(
        created_by=user,
        filename="b.xlsx",
        data=b"",
        state="running",
        started_at=timezone.now() - timedelta(minutes=31),
    )
    page = preview_page(user, stale)
    assert page.busy == UNFINISHED
    assert page.link is True


def test_start_run_codes_none_count_busy_claimed_file(monkeypatch: pytest.MonkeyPatch) -> None:
    user = make_user("HR")
    broken = StaffImportDraft.objects.create(
        created_by=user, filename="a.xlsx", data=b"junk", sheet=SHEET, mapping={"0": "family_name"}
    )
    assert start_run(user, broken, "") == "file"
    draft = mapped(user, numbered(range(10, 35)))  # 25 new people: the count is needed
    assert start_run(user, draft, "24") == "count"
    assert start_run(user, draft, "") == "count"
    other = StaffImportDraft.objects.create(
        created_by=user, filename="b.xlsx", data=b"", state="running", started_at=timezone.now()
    )
    assert start_run(user, draft, "25") == "busy"
    other.delete()

    def nothing_to_import(*args: Any, **kwargs: Any) -> Preview:
        return Preview(rows=[], new=0, duplicates=0, errors=0, new_departments=[], new_positions=[], ignored_columns=[])

    monkeypatch.setattr(plan, "build_preview", nothing_to_import)
    assert start_run(user, draft, "25") == "none"
    monkeypatch.undo()

    def claimed(*args: Any, **kwargs: Any) -> None:
        raise DraftNotAvailable("already")

    monkeypatch.setattr(run, "run_import", claimed)
    assert start_run(user, draft, "25") == "claimed"
    monkeypatch.undo()
    assert start_run(user, draft, "25") == ""
    draft.refresh_from_db()
    assert draft.state == "imported"


def test_start_run_needs_typed_count_above_20_only() -> None:
    user = make_user("HR")
    twenty = mapped(user, numbered(range(10, 30)))
    assert start_run(user, twenty, "") == ""
    twenty.refresh_from_db()
    assert twenty.state == "imported"
    twenty_one = mapped(user, numbered(range(40, 61)))
    assert start_run(user, twenty_one, "") == "count"
    assert start_run(user, twenty_one, "21") == ""


def test_result_page_lists_and_rejected_flag() -> None:
    user = make_user("HR")
    draft = mapped(user, [person(10)])
    assert start_run(user, draft, "") == ""
    draft.refresh_from_db()
    page = result_page(draft)
    assert page.filename == "staff.xlsx"
    assert page.created == 1
    assert page.duplicates == 0
    assert page.rejected == 0
    assert page.list_results == []
    assert page.list_refused == 0
    assert page.can_download_rejected is False
    StaffImportDraft.objects.filter(pk=draft.pk).update(rejected_file=b"rows", list_results={"family": [2, 1]})
    draft.refresh_from_db()
    page = result_page(draft)
    assert page.can_download_rejected is True
    assert page.list_results == [("Гэр бүл", 2, 1)]
    assert page.list_refused == 1
    assert rejected_file_of(draft) == b"rows"


def test_result_page_finish_day_is_the_local_day() -> None:
    # 20:00 UTC is already the next day in Asia/Ulaanbaatar (UTC+8): the finish day must be the local day.
    user = make_user("HR")
    draft = mapped(user, [person(10)])
    assert start_run(user, draft, "") == ""
    StaffImportDraft.objects.filter(pk=draft.pk).update(finished_at=datetime(2026, 11, 20, 20, 0, tzinfo=UTC))
    draft.refresh_from_db()
    assert result_page(draft).finished_on == date(2026, 11, 21)


def test_wrong_step_names_the_step_to_go_to() -> None:
    user = make_user("HR")
    unmapped = upload_rows(user, [person(10)])
    with pytest.raises(WrongStep) as exc:
        preview_page(user, unmapped)
    assert exc.value.step == "map"
    with pytest.raises(WrongStep) as exc:
        result_page(unmapped)
    assert exc.value.step == "map"
    with pytest.raises(Http404):
        rejected_file_of(unmapped)
    running = StaffImportDraft.objects.create(created_by=user, filename="a.xlsx", data=b"", state="running")
    with pytest.raises(WrongStep) as exc:
        map_page(user, running)
    assert exc.value.step == "preview"
    imported = StaffImportDraft.objects.create(created_by=user, filename="b.xlsx", data=b"", state="imported")
    with pytest.raises(WrongStep) as exc:
        map_page(user, imported)
    assert exc.value.step == "result"


def test_recent_imports_lists_the_last_ten_finished() -> None:
    user = make_user("HR")
    for number in range(11):
        StaffImportDraft.objects.create(
            created_by=user, filename=f"file{number}.xlsx", data=b"", state="imported", finished_at=timezone.now()
        )
    assert len(recent_imports(user)) == 10
