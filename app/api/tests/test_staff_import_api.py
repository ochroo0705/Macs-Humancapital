"""The staff import API under /api/v1/staff-import: the recent imports, the upload and the template. Every route needs a
signed-in session (401), the manage right (403 "forbidden") and answers Cache-Control no-store."""

import io
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from urllib.parse import quote

import pytest
from accounts import roles
from accounts.models import User
from assistant.providers import ProviderError
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpRequest
from django.test import Client
from django.utils import timezone
from employees.models import Employee, StaffImportDraft, StaffImportSettings
from employees.staff_import import plan, reader, template
from employees.staff_import import run as run_module
from employees.staff_import.fields import BY_KEY, FIELDS
from employees.staff_import.plan import Preview
from employees.staff_import.run import DraftBusy, DraftNotAvailable
from employees.staff_import.service import IN_PROGRESS, SHEET_OR_HEADER_ERROR
from openpyxl import Workbook, load_workbook

from api import staff_import as staff_import_api

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SHEET = "Ажилтан"
HEADINGS = ["Овог", "Нэр", "Регистр", "Ажилд орсон огноо", "Хэлтэс", "Албан тушаал", "Цалин"]
FORBIDDEN = "Хандах эрх байхгүй."
UPLOAD_NOT_XLSX = "Зөвхөн .xlsx файл оруулна уу."
UPLOAD_TOO_BIG = "Файл хэт том байна. Дээд хэмжээ 5 МБ."
UPLOAD_REQUIRED = "Файлаа сонгоно уу."
UPLOAD_NO_DATA = "Файлд ажилтны мөр олдсонгүй."
URL = "/api/v1/staff-import"


def _user(name: str, group: str) -> User:
    user = User.objects.create_user(name, password=PASSWORD)
    user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission and scope cache


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def hr_user(db: None) -> User:
    return _user("staff_import_api_hr", roles.HR)


@pytest.fixture
def admin_user(db: None) -> User:
    return _user("staff_import_api_admin", roles.ADMIN)


@pytest.fixture
def accountant(db: None) -> User:
    return _user("staff_import_api_accountant", roles.ACCOUNTANT)


def _make_xlsx(rows: list[list[object]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = SHEET
    ws.append(HEADINGS)
    for row in rows:
        ws.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _person(serial: int) -> list[object]:
    return [
        "Бат",
        f"Дорж{serial}",
        f"УБ991122{serial:02d}",
        date(2026, 3, 1),
        "Санхүү",
        "Нягтлан",
        1500000,
    ]


def _xlsx_upload(content: bytes, name: str = "staff.xlsx") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type=XLSX)


def _headings_of(content: bytes) -> list[object]:
    sheet = load_workbook(io.BytesIO(content)).active
    assert sheet is not None
    return [cell.value for cell in sheet[1]]


def _imported(user: User, name: str, finished: datetime, **counts: int) -> StaffImportDraft:
    return StaffImportDraft.objects.create(
        created_by=user,
        filename=name,
        data=b"",
        state="imported",
        finished_at=finished,
        **counts,
    )


def test_anonymous_is_401_on_all(db: None) -> None:
    anonymous = Client()
    assert anonymous.get(f"{URL}/recent").status_code == 401
    assert anonymous.post(f"{URL}/upload", {"file": _xlsx_upload(_make_xlsx([_person(10)]))}).status_code == 401
    assert anonymous.get(f"{URL}/template").status_code == 401


def test_recent_lists_only_my_imported_drafts_newest_first(hr_user: User, admin_user: User) -> None:
    older = _imported(
        hr_user,
        "older.xlsx",
        datetime(2026, 11, 1, 9, 0, tzinfo=UTC),
        created_count=3,
        duplicate_count=1,
        rejected_count=2,
    )
    newer = _imported(hr_user, "newer.xlsx", datetime(2026, 11, 20, 9, 0, tzinfo=UTC), created_count=5)
    _imported(admin_user, "foreign.xlsx", datetime(2026, 11, 25, 9, 0, tzinfo=UTC), created_count=9)
    StaffImportDraft.objects.create(created_by=hr_user, filename="waiting.xlsx", data=b"", state="uploaded")

    response = _client(hr_user).get(f"{URL}/recent")

    assert response.status_code == 200
    recent = response.json()["recent"]
    assert [item["id"] for item in recent] == [str(newer.pk), str(older.pk)]
    assert recent[0] == {
        "id": str(newer.pk),
        "filename": "newer.xlsx",
        "finished_on": "2026-11-20",
        "created": 5,
        "duplicates": 0,
        "rejected": 0,
    }
    assert recent[1]["created"] == 3
    assert recent[1]["duplicates"] == 1
    assert recent[1]["rejected"] == 2


def test_recent_finish_day_is_the_local_day(hr_user: User) -> None:
    # 20:00 UTC is already the next day in Asia/Ulaanbaatar (UTC+8): the list must say the local day.
    _imported(hr_user, "late.xlsx", datetime(2026, 11, 20, 20, 0, tzinfo=UTC), created_count=1)

    recent = _client(hr_user).get(f"{URL}/recent").json()["recent"]

    assert recent[0]["finished_on"] == "2026-11-21"


def test_recent_is_forbidden_without_manage_right(accountant: User) -> None:
    response = _client(accountant).get(f"{URL}/recent")
    assert response.status_code == 403
    assert response.json() == {"field_errors": {}, "form_errors": [FORBIDDEN], "code": "forbidden"}


def test_upload_returns_the_draft_id_and_stores_the_file(hr_user: User) -> None:
    content = _make_xlsx([_person(10)])

    response = _client(hr_user).post(f"{URL}/upload", {"file": _xlsx_upload(content)})

    assert response.status_code == 200
    draft = StaffImportDraft.objects.get()
    assert response.json() == {"id": str(draft.pk)}
    assert draft.created_by == hr_user
    assert draft.filename == "staff.xlsx"
    assert bytes(draft.data) == content
    assert draft.sheet == SHEET
    assert draft.state == "uploaded"


def test_upload_non_xlsx_is_400_with_the_file_line(hr_user: User) -> None:
    response = _client(hr_user).post(f"{URL}/upload", {"file": _xlsx_upload(b"ovog,ner\n", name="staff.csv")})

    assert response.status_code == 400
    assert response.json()["field_errors"] == {"file": [UPLOAD_NOT_XLSX]}
    assert response["Cache-Control"] == "no-store"
    assert not StaffImportDraft.objects.exists()


def test_upload_oversize_is_400(hr_user: User) -> None:
    too_big = b"0" * (reader.MAX_BYTES + 1)

    response = _client(hr_user).post(f"{URL}/upload", {"file": _xlsx_upload(too_big)})

    assert response.status_code == 400
    assert response.json()["field_errors"] == {"file": [UPLOAD_TOO_BIG]}
    assert not StaffImportDraft.objects.exists()


def test_upload_without_a_file_is_400_required_line(hr_user: User) -> None:
    response = _client(hr_user).post(f"{URL}/upload", {})

    assert response.status_code == 400
    assert response.json()["field_errors"] == {"file": [UPLOAD_REQUIRED]}
    assert not StaffImportDraft.objects.exists()


def test_upload_empty_workbook_is_400_no_data_line_and_no_draft(hr_user: User) -> None:
    response = _client(hr_user).post(f"{URL}/upload", {"file": _xlsx_upload(_make_xlsx([]))})

    assert response.status_code == 400
    assert response.json()["field_errors"] == {"file": [UPLOAD_NO_DATA]}
    assert not StaffImportDraft.objects.exists()


def test_upload_is_forbidden_without_manage_right(accountant: User) -> None:
    response = _client(accountant).post(f"{URL}/upload", {"file": _xlsx_upload(_make_xlsx([_person(10)]))})
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"
    assert not StaffImportDraft.objects.exists()


def test_template_is_a_workbook_and_has_no_salary_columns_without_the_right(hr_user: User) -> None:
    response = _client(hr_user).get(f"{URL}/template")

    assert response.status_code == 200
    assert response["Content-Type"] == XLSX
    assert 'filename="ajiltan-zagvar.xlsx"' in response["Content-Disposition"]
    assert "Цалин" not in _headings_of(response.content)
    assert _headings_of(response.content) == _headings_of(template.template_bytes(include_salary=False))


def test_template_has_salary_columns_with_the_salary_right(admin_user: User) -> None:
    response = _client(admin_user).get(f"{URL}/template")

    assert response.status_code == 200
    assert "Цалин" in _headings_of(response.content)


def test_template_is_forbidden_without_manage_right(accountant: User) -> None:
    response = _client(accountant).get(f"{URL}/template")
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


def test_answers_are_no_store(hr_user: User) -> None:
    client = _client(hr_user)
    ok = client.post(f"{URL}/upload", {"file": _xlsx_upload(_make_xlsx([_person(10)]))})
    refused = client.post(f"{URL}/upload", {"file": _xlsx_upload(b"junk", name="staff.csv")})
    listing = client.get(f"{URL}/recent")
    template_file = client.get(f"{URL}/template")

    for response in (ok, refused, listing, template_file):
        assert response["Cache-Control"] == "no-store"


# --- the map step: GET map, GET map/ai, POST map/reread, POST map ---

NOT_FOUND = "Хуудас олдсонгүй"
SALARY_KEYS = {field.key for field in FIELDS if field.needs_salary}
UNPLACED_HEADINGS = [*HEADINGS, "Тэмдэглэл"]  # the last heading matches no field, so the AI is asked about it
MAP_COLUMNS = {
    "0": "family_name",
    "1": "given_name",
    "2": "register_no",
    "3": "start",
    "4": "department",
    "5": "position",
}


class FakeProvider:
    def __init__(self, reply: object = None, error: Exception | None = None) -> None:
        self.reply = reply
        self.error = error

    def complete_json(self, system: str, user: str) -> object:
        if self.error is not None:
            raise self.error
        return self.reply


def _draft(user: User, content: bytes | None = None, **fields: object) -> StaffImportDraft:
    fields.setdefault("state", "uploaded")
    return StaffImportDraft.objects.create(
        created_by=user,
        filename="staff.xlsx",
        data=content if content is not None else _make_xlsx([_person(10)]),
        sheet=SHEET,
        **fields,
    )


def _workbook(headings: list[str]) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = SHEET
    ws.append(headings)
    ws.append(["Бат", "Дорж", "УБ99112210", date(2026, 3, 1), "Санхүү", "Нягтлан", 1500000, "x"][: len(headings)])
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _with_provider(monkeypatch: pytest.MonkeyPatch, provider: FakeProvider | None) -> None:
    from assistant import providers

    monkeypatch.setattr(providers, "get_provider", lambda: provider)


def _map_body(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "columns": dict(MAP_COLUMNS),
        "defaults": {},
        "date_format": "iso",
        "ai": {},
    }
    body.update(overrides)
    return body


def _post_json(client: Client, url: str, body: object) -> object:
    return client.post(url, data=json.dumps(body), content_type="application/json")


def test_map_get_first_visit_has_plain_matches_and_ai_pending(hr_user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_provider(monkeypatch, FakeProvider({"matches": []}))
    draft = _draft(hr_user, _workbook(UNPLACED_HEADINGS))

    response = _client(hr_user).get(f"{URL}/{draft.pk}/map")

    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    page = response.json()
    columns = {column["index"]: column for column in page["columns"]}
    assert columns[0] == {"index": 0, "label": "Овог", "key": "family_name", "ai": False}
    assert columns[1]["key"] == "given_name"
    assert columns[7] == {"index": 7, "label": "Тэмдэглэл", "key": "", "ai": False}
    assert page["ai_pending"] is True
    assert page["header_max"] == 10
    assert page["header_rows"] == 1
    assert page["sheet"] == SHEET
    assert page["sheet_names"] == [SHEET]
    assert page["filename"] == "staff.xlsx"
    assert [item["value"] for item in page["date_formats"]] == ["iso", "slash", "dmy"]
    assert set(page["choices"]) == {"departments", "positions", "branches", "countries"}


def test_map_get_unnamed_column_is_labelled_bagana_n(hr_user: User) -> None:
    draft = _draft(hr_user, _workbook(["Овог", "", "Нэр"]))

    page = _client(hr_user).get(f"{URL}/{draft.pk}/map").json()

    assert page["columns"][1]["label"] == "Багана 2"


def test_map_get_imported_draft_is_409_wrong_step_result(hr_user: User) -> None:
    draft = _draft(hr_user, state="imported", finished_at=datetime(2026, 11, 1, 9, 0, tzinfo=UTC))

    response = _client(hr_user).get(f"{URL}/{draft.pk}/map")

    assert response.status_code == 409
    assert response.json() == {"code": "wrong_step", "step": "result"}
    assert response["Cache-Control"] == "no-store"


def test_map_get_foreign_draft_is_404_same_as_missing(hr_user: User) -> None:
    other = _user("staff_import_api_other", roles.HR)
    foreign = _draft(other)

    foreign_response = _client(hr_user).get(f"{URL}/{foreign.pk}/map")
    missing_response = _client(hr_user).get(f"{URL}/{uuid.uuid4()}/map")

    expected = {"field_errors": {}, "form_errors": [NOT_FOUND], "code": "not_found"}
    assert foreign_response.status_code == 404
    assert missing_response.status_code == 404
    assert foreign_response.json() == expected
    assert missing_response.json() == expected


def test_map_get_hides_salary_for_a_user_without_the_right(hr_user: User, admin_user: User) -> None:
    hr_draft = _draft(hr_user, _workbook(HEADINGS))
    admin_draft = _draft(admin_user, _workbook(HEADINGS))

    hr_page = _client(hr_user).get(f"{URL}/{hr_draft.pk}/map").json()
    admin_page = _client(admin_user).get(f"{URL}/{admin_draft.pk}/map").json()

    assert hr_page["allow_salary"] is False
    assert hr_page["ignored"] == ["Цалин"]
    assert not SALARY_KEYS & {field["key"] for field in hr_page["fields"]}
    assert "base_salary" in {field["key"] for field in admin_page["fields"]}
    assert admin_page["ignored"] == []


def test_map_get_hostile_heading_comes_back_as_plain_text(hr_user: User) -> None:
    hostile = "<img onerror=x>"
    draft = _draft(hr_user, _workbook([hostile, "Нэр"]))

    page = _client(hr_user).get(f"{URL}/{draft.pk}/map").json()

    assert page["columns"][0]["label"] == hostile


def test_map_get_unreadable_file_is_409_unreadable(hr_user: User) -> None:
    draft = _draft(hr_user, b"not a workbook")

    response = _client(hr_user).get(f"{URL}/{draft.pk}/map")

    assert response.status_code == 409
    assert response.json()["code"] == "unreadable"
    assert response.json()["detail"]
    assert response["Cache-Control"] == "no-store"


def test_map_ai_returns_suggestions_only_for_gaps(hr_user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    reply = {
        "matches": [
            {"column": 0, "field": "email"},  # column 0 is matched already, so it is not offered
            {"column": 7, "field": "email"},
            {"column": 7, "field": "bank"},  # the first suggestion for a column wins
        ]
    }
    _with_provider(monkeypatch, FakeProvider(reply))
    draft = _draft(hr_user, _workbook(UNPLACED_HEADINGS))

    response = _client(hr_user).get(f"{URL}/{draft.pk}/map/ai")

    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    assert response.json()["suggestions"] == {"7": "email"}
    assert response.json()["failed"] is False


def test_map_ai_provider_error_is_200_failed_true(hr_user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_provider(monkeypatch, FakeProvider(error=ProviderError("boom")))
    draft = _draft(hr_user, _workbook(UNPLACED_HEADINGS))

    response = _client(hr_user).get(f"{URL}/{draft.pk}/map/ai")

    assert response.status_code == 200
    assert response.json() == {"suggestions": {}, "failed": True}


def test_map_reread_ok_clears_mapping(hr_user: User) -> None:
    draft = _draft(hr_user, mapping={"0": "family_name"})

    response = _post_json(_client(hr_user), f"{URL}/{draft.pk}/map/reread", {"sheet": SHEET, "header_rows": 1})

    assert response.status_code == 200
    assert response.json() == {"ok": True, "errors": []}
    draft.refresh_from_db()
    assert draft.mapping == {}


def test_map_reread_bad_sheet_is_ok_false_with_the_line(hr_user: User) -> None:
    draft = _draft(hr_user, mapping={"0": "family_name"})

    response = _post_json(_client(hr_user), f"{URL}/{draft.pk}/map/reread", {"sheet": "Нет", "header_rows": 1})

    assert response.status_code == 200
    assert response.json() == {"ok": False, "errors": [SHEET_OR_HEADER_ERROR]}
    draft.refresh_from_db()
    assert draft.mapping == {"0": "family_name"}


def test_map_save_ok_moves_to_preview_and_remembers_the_mapping(hr_user: User) -> None:
    draft = _draft(hr_user)

    response = _post_json(_client(hr_user), f"{URL}/{draft.pk}/map", _map_body())

    assert response.status_code == 200
    assert response.json() == {"ok": True, "errors": [], "missing": []}
    assert response["Cache-Control"] == "no-store"
    draft.refresh_from_db()
    assert draft.mapping["0"] == "family_name"
    assert draft.state == "uploaded"  # the state changes only on the run
    assert StaffImportSettings.get().mapping["овог"] == "family_name"  # remembered by normalised heading


def test_map_save_duplicate_field_ok_false_with_the_line_and_saves_nothing(hr_user: User) -> None:
    draft = _draft(hr_user)
    body = _map_body(columns={"0": "family_name", "1": "family_name"})

    response = _post_json(_client(hr_user), f"{URL}/{draft.pk}/map", body)

    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert response.json()["errors"] == [f"«{BY_KEY['family_name'].label}» талбарыг хоёр баганад холбосон байна."]
    draft.refresh_from_db()
    assert draft.mapping == {}


def test_map_save_missing_required_lists_labels(hr_user: User) -> None:
    draft = _draft(hr_user)

    response = _post_json(_client(hr_user), f"{URL}/{draft.pk}/map", _map_body(columns={"0": "family_name"}))

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["errors"] == []
    assert BY_KEY["given_name"].label in body["missing"]
    assert "Регистр эсвэл паспортын дугаар" in body["missing"]
    draft.refresh_from_db()
    assert draft.mapping == {}


def test_map_save_ignores_a_hostile_ai_map(hr_user: User) -> None:
    draft = _draft(hr_user)
    hostile_ai = {"x,0:family_name": "bad", "0": "no_such_field", "a": "email", "99": "email"}

    response = _post_json(_client(hr_user), f"{URL}/{draft.pk}/map", _map_body(ai=hostile_ai))

    assert response.status_code == 200
    assert response.json()["ok"] is True
    draft.refresh_from_db()
    assert draft.mapping["0"] == "family_name"
    assert "no_such_field" not in draft.mapping.values()


def test_map_save_drops_a_salary_key_without_the_right(hr_user: User) -> None:
    draft = _draft(hr_user)
    body = _map_body(columns={**MAP_COLUMNS, "6": "base_salary"})

    response = _post_json(_client(hr_user), f"{URL}/{draft.pk}/map", body)

    assert response.status_code == 200
    assert response.json()["ok"] is True
    draft.refresh_from_db()
    assert "6" not in draft.mapping


def test_map_post_on_an_imported_draft_is_409_wrong_step(hr_user: User) -> None:
    draft = _draft(hr_user, state="imported", finished_at=datetime(2026, 11, 1, 9, 0, tzinfo=UTC))

    response = _post_json(_client(hr_user), f"{URL}/{draft.pk}/map", _map_body())

    assert response.status_code == 409
    assert response.json() == {"code": "wrong_step", "step": "result"}


def test_map_routes_are_forbidden_without_manage_right(hr_user: User, accountant: User) -> None:
    draft = _draft(hr_user)
    client = _client(accountant)

    assert client.get(f"{URL}/{draft.pk}/map").json() == {
        "field_errors": {},
        "form_errors": [FORBIDDEN],
        "code": "forbidden",
    }
    assert client.get(f"{URL}/{draft.pk}/map/ai").status_code == 403
    assert _post_json(client, f"{URL}/{draft.pk}/map", _map_body()).status_code == 403
    assert _post_json(client, f"{URL}/{draft.pk}/map/reread", {"sheet": SHEET, "header_rows": 1}).status_code == 403


# --- the preview, run, result and rejected rows ---

COUNT_LINE = "Ажилтны тоо таарахгүй байна. Импорт хийгдсэнгүй. Тоог дахин бичнэ үү."
NONE_LINE = "Импорт хийх шинэ ажилтан алга."
CLAIMED_LINE = "Энэ файлыг аль хэдийн импортолж байна эсвэл импортолсон байна."
UNFINISHED_LINE = "Импорт дуусаагүй байна. Файлыг дахин оруулна уу."
NEW_LABEL = "Шинэ"
DUPLICATE_LABEL = "Давхардсан"
ERROR_LABEL = "Алдаатай"
REJECTED_NAME = "алдаатай-мөрүүд.xlsx"
PREVIEW_ERRORS_FILE = "Файлыг уншиж чадсангүй. Файлыг дахин оруулна уу."


def _person_with_register(serial: int, register: str | None = None) -> list[object]:
    """A person with a valid register: the first six digits are a birth date, one day per serial."""
    row = _person(serial)
    row[2] = register or f"УБ{(date(1980, 1, 1) + timedelta(days=serial)):%y%m%d}12"
    return row


def _mapped(user: User, content: bytes | None = None, **fields: object) -> StaffImportDraft:
    return _draft(user, content, mapping=dict(MAP_COLUMNS), **fields)


def _run(client: Client, draft: StaffImportDraft, confirm_count: str = "") -> object:
    return _post_json(client, f"{URL}/{draft.pk}/run", {"confirm_count": confirm_count})


def test_preview_counts_rows_and_new_lists(hr_user: User) -> None:
    draft = _mapped(hr_user, _make_xlsx([_person_with_register(10), _person_with_register(11)]))

    response = _client(hr_user).get(f"{URL}/{draft.pk}/preview")

    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    page = response.json()
    assert page["filename"] == "staff.xlsx"
    assert (page["busy"], page["busy_link"]) == ("", False)
    assert (page["new"], page["duplicates"], page["errors"]) == (2, 0, 0)
    assert page["total_rows"] == 2
    assert page["lists"] == []
    assert page["confirm_above"] == 20
    assert page["needs_confirm"] is False
    assert page["can_download_rejected_instead"] is False
    assert [row["status_label"] for row in page["rows"]] == [NEW_LABEL, NEW_LABEL]
    assert page["rows"][0]["name"] == "Бат Дорж10"
    assert page["rows"][0]["identity"] == _person_with_register(10)[2]


def test_preview_caps_rows_at_100_and_says_the_total(hr_user: User) -> None:
    draft = _mapped(hr_user, _make_xlsx([_person_with_register(serial) for serial in range(105)]))

    page = _client(hr_user).get(f"{URL}/{draft.pk}/preview").json()

    assert len(page["rows"]) == 100
    assert page["total_rows"] == 105
    assert page["new"] == 105


def test_preview_status_labels_new_duplicate_error(hr_user: User) -> None:
    bad = _person_with_register(11, register="XX")
    draft = _mapped(hr_user, _make_xlsx([_person_with_register(10), _person_with_register(10), bad]))

    page = _client(hr_user).get(f"{URL}/{draft.pk}/preview").json()

    assert [row["status"] for row in page["rows"]] == ["new", "duplicate", "error"]
    assert [row["status_label"] for row in page["rows"]] == [NEW_LABEL, DUPLICATE_LABEL, ERROR_LABEL]
    assert (page["new"], page["duplicates"], page["errors"]) == (1, 1, 1)
    assert page["rows"][2]["note"]
    assert page["can_download_rejected_instead"] is False


def test_preview_running_draft_is_200_with_the_busy_line_fresh_and_stale(hr_user: User) -> None:
    fresh = _draft(hr_user, state="running", started_at=timezone.now())
    stale = _draft(hr_user, state="running", started_at=timezone.now() - timedelta(hours=2))
    client = _client(hr_user)

    fresh_response = client.get(f"{URL}/{fresh.pk}/preview")
    stale_response = client.get(f"{URL}/{stale.pk}/preview")

    assert fresh_response.status_code == 200
    assert fresh_response["Cache-Control"] == "no-store"
    assert fresh_response.json()["busy"] == IN_PROGRESS
    assert fresh_response.json()["busy_link"] is False
    assert fresh_response.json()["new"] == 0
    assert fresh_response.json()["rows"] == []
    assert stale_response.status_code == 200
    assert stale_response.json()["busy"] == UNFINISHED_LINE
    assert stale_response.json()["busy_link"] is True
    assert stale_response.json()["rows"] == []


def test_preview_without_mapping_is_409_map(hr_user: User) -> None:
    draft = _draft(hr_user)

    response = _client(hr_user).get(f"{URL}/{draft.pk}/preview")

    assert response.status_code == 409
    assert response.json() == {"code": "wrong_step", "step": "map"}
    assert response["Cache-Control"] == "no-store"


def test_preview_imported_draft_is_409_result(hr_user: User) -> None:
    draft = _mapped(hr_user, state="imported", finished_at=datetime(2026, 11, 1, 9, 0, tzinfo=UTC))

    response = _client(hr_user).get(f"{URL}/{draft.pk}/preview")

    assert response.status_code == 409
    assert response.json() == {"code": "wrong_step", "step": "result"}


def test_preview_needs_confirm_above_20_new(hr_user: User) -> None:
    twenty_one = _mapped(hr_user, _make_xlsx([_person_with_register(s) for s in range(10, 31)]))
    twenty = _mapped(hr_user, _make_xlsx([_person_with_register(s) for s in range(40, 60)]))
    client = _client(hr_user)

    assert client.get(f"{URL}/{twenty_one.pk}/preview").json()["needs_confirm"] is True
    assert client.get(f"{URL}/{twenty.pk}/preview").json()["needs_confirm"] is False


def test_run_imports_and_returns_ok(hr_user: User) -> None:
    draft = _mapped(hr_user, _make_xlsx([_person_with_register(10)]))

    response = _run(_client(hr_user), draft)

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert response["Cache-Control"] == "no-store"
    draft.refresh_from_db()
    assert draft.state == "imported"
    assert draft.created_count == 1


def test_run_over_20_without_count_is_ok_false_count(hr_user: User) -> None:
    draft = _mapped(hr_user, _make_xlsx([_person_with_register(s) for s in range(10, 31)]))

    response = _run(_client(hr_user), draft)

    assert response.status_code == 200
    assert response.json() == {"ok": False, "code": "count", "detail": COUNT_LINE}
    draft.refresh_from_db()
    assert draft.state == "uploaded"


def test_run_wrong_count_is_ok_false_count(hr_user: User) -> None:
    draft = _mapped(hr_user, _make_xlsx([_person_with_register(s) for s in range(10, 31)]))

    response = _run(_client(hr_user), draft, "20")

    assert response.json() == {"ok": False, "code": "count", "detail": COUNT_LINE}
    draft.refresh_from_db()
    assert draft.state == "uploaded"


def test_run_correct_count_imports(hr_user: User) -> None:
    draft = _mapped(hr_user, _make_xlsx([_person_with_register(s) for s in range(10, 31)]))

    response = _run(_client(hr_user), draft, "21")

    assert response.json() == {"ok": True}
    draft.refresh_from_db()
    assert draft.state == "imported"
    assert draft.created_count == 21


def test_run_second_call_after_success_is_409_result_and_imports_nothing_twice(hr_user: User) -> None:
    draft = _mapped(hr_user, _make_xlsx([_person_with_register(10)]))
    client = _client(hr_user)
    assert _run(client, draft).json() == {"ok": True}
    people = Employee.objects.count()

    second = _run(client, draft)

    assert second.status_code == 409
    assert second.json() == {"code": "wrong_step", "step": "result"}
    assert Employee.objects.count() == people
    draft.refresh_from_db()
    assert draft.created_count == 1


def test_run_busy_and_claimed_codes(hr_user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    draft = _mapped(hr_user, _make_xlsx([_person_with_register(10)]))
    client = _client(hr_user)

    def busy(*args: object, **kwargs: object) -> None:
        raise DraftBusy("busy")

    monkeypatch.setattr(run_module, "run_import", busy)
    assert _run(client, draft).json() == {"ok": False, "code": "busy", "detail": IN_PROGRESS}

    def claimed(*args: object, **kwargs: object) -> None:
        raise DraftNotAvailable("claimed")

    monkeypatch.setattr(run_module, "run_import", claimed)
    assert _run(client, draft).json() == {"ok": False, "code": "claimed", "detail": CLAIMED_LINE}
    draft.refresh_from_db()
    assert draft.state == "uploaded"


def test_run_nothing_in_file_is_code_none(hr_user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    draft = _mapped(hr_user, _make_xlsx([_person_with_register(10)]))

    def nothing(*args: object, **kwargs: object) -> Preview:
        return Preview(rows=[], new=0, duplicates=0, errors=0, new_departments=[], new_positions=[], ignored_columns=[])

    monkeypatch.setattr(plan, "build_preview", nothing)

    response = _run(_client(hr_user), draft)

    assert response.json() == {"ok": False, "code": "none", "detail": NONE_LINE}
    draft.refresh_from_db()
    assert draft.state == "uploaded"


def test_run_running_draft_is_409_preview(hr_user: User) -> None:
    draft = _draft(hr_user, state="running", started_at=timezone.now())

    response = _run(_client(hr_user), draft)

    assert response.status_code == 409
    assert response.json() == {"code": "wrong_step", "step": "preview"}


def test_result_numbers_and_list_results(hr_user: User) -> None:
    draft = StaffImportDraft.objects.create(
        created_by=hr_user,
        filename="staff.xlsx",
        data=b"",
        state="imported",
        finished_at=datetime(2026, 11, 1, 9, 0, tzinfo=UTC),
        created_count=1,
        duplicate_count=2,
        rejected_count=3,
        rejected_file=b"rows",
        list_results={"family": [2, 1]},
    )

    response = _client(hr_user).get(f"{URL}/{draft.pk}/result")

    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    assert response.json() == {
        "filename": "staff.xlsx",
        "finished_on": "2026-11-01",
        "created": 1,
        "duplicates": 2,
        "rejected": 3,
        "list_results": [{"title": "Гэр бүл", "added": 2, "refused": 1}],
        "list_refused": 1,
        "can_download_rejected": True,
    }


def test_result_uploaded_draft_is_409_map(hr_user: User) -> None:
    draft = _mapped(hr_user)

    response = _client(hr_user).get(f"{URL}/{draft.pk}/result")

    assert response.status_code == 409
    assert response.json() == {"code": "wrong_step", "step": "map"}


def test_result_running_draft_is_409_preview(hr_user: User) -> None:
    draft = _draft(hr_user, state="running", started_at=timezone.now())

    response = _client(hr_user).get(f"{URL}/{draft.pk}/result")

    assert response.status_code == 409
    assert response.json() == {"code": "wrong_step", "step": "preview"}


def test_rejected_download_headers_and_audit_line(hr_user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    draft = StaffImportDraft.objects.create(
        created_by=hr_user,
        filename="staff.xlsx",
        data=b"",
        state="imported",
        finished_at=datetime(2026, 11, 1, 9, 0, tzinfo=UTC),
        rejected_count=3,
        rejected_file=b"rows",
        list_results={"family": [2, 1]},
    )
    audits: list[tuple[object, ...]] = []

    def record(request: HttpRequest, action: str, what: str, *, filters: str = "", rows: int | None = None) -> None:
        assert isinstance(request, HttpRequest)
        audits.append((action, what, rows))

    monkeypatch.setattr(staff_import_api, "record_export", record)

    response = _client(hr_user).get(f"{URL}/{draft.pk}/rejected")

    assert response.status_code == 200
    assert response.content == b"rows"
    assert response["Content-Type"] == XLSX
    assert response["Content-Disposition"] == (
        f"attachment; filename=\"rejected-rows.xlsx\"; filename*=UTF-8''{quote(REJECTED_NAME)}"
    )
    assert response["Cache-Control"] == "no-store"
    assert audits == [("staff_import_rejected_download", "Алдаатай мөрүүд", 4)]


def test_rejected_is_404_when_nothing_was_rejected(hr_user: User) -> None:
    finished = _draft(hr_user, state="imported", finished_at=datetime(2026, 11, 1, 9, 0, tzinfo=UTC))
    uploaded = _mapped(hr_user)
    client = _client(hr_user)

    for draft in (finished, uploaded):
        response = client.get(f"{URL}/{draft.pk}/rejected")
        assert response.status_code == 404
        assert response.json()["code"] == "not_found"
        assert response["Cache-Control"] == "no-store"


def test_foreign_draft_is_404_on_all_four(hr_user: User) -> None:
    other = _user("staff_import_api_other", roles.HR)
    foreign = _mapped(other)
    client = _client(hr_user)
    missing_id = uuid.uuid4()

    checks = [
        ("preview", None),
        ("result", None),
        ("rejected", None),
        ("run", {"confirm_count": ""}),
    ]
    for name, body in checks:
        if body is None:
            answer = client.get(f"{URL}/{foreign.pk}/{name}")
            gone = client.get(f"{URL}/{missing_id}/{name}")
        else:
            answer = _post_json(client, f"{URL}/{foreign.pk}/{name}", body)
            gone = _post_json(client, f"{URL}/{missing_id}/{name}", body)
        assert answer.status_code == 404
        assert answer.json() == gone.json()
        assert answer.json()["code"] == "not_found"


def test_no_salary_value_in_preview_rows_without_the_right(hr_user: User) -> None:
    mapping = {**MAP_COLUMNS, "6": "base_salary"}
    draft = _draft(hr_user, _make_xlsx([_person_with_register(10)]), mapping=mapping)

    response = _client(hr_user).get(f"{URL}/{draft.pk}/preview")

    assert response.status_code == 200
    assert "1500000" not in response.content.decode()
    assert response.json()["ignored"] == ["Цалин"]


def test_run_on_an_unmapped_draft_is_409_map_and_consumes_nothing(hr_user: User) -> None:
    draft = _draft(hr_user)  # uploaded, no column map saved

    response = _run(_client(hr_user), draft)

    assert response.status_code == 409
    assert response.json() == {"code": "wrong_step", "step": "map"}
    draft.refresh_from_db()
    assert draft.state == "uploaded"
    assert draft.rejected_file is None


def test_run_on_a_broken_file_is_ok_false_file(hr_user: User) -> None:
    draft = _mapped(hr_user, b"not a workbook")

    response = _run(_client(hr_user), draft)

    assert response.status_code == 200
    assert response.json() == {"ok": False, "code": "file", "detail": PREVIEW_ERRORS_FILE}
    draft.refresh_from_db()
    assert draft.state == "uploaded"


def test_preview_says_download_rejected_when_only_errors(hr_user: User) -> None:
    draft = _mapped(hr_user, _make_xlsx([_person_with_register(11, register="XX")]))

    page = _client(hr_user).get(f"{URL}/{draft.pk}/preview").json()

    assert (page["new"], page["errors"]) == (0, 1)
    assert page["can_download_rejected_instead"] is True


def test_new_routes_need_a_session_and_the_manage_right(hr_user: User, accountant: User) -> None:
    draft = _mapped(hr_user)
    routes = [
        ("GET", f"{URL}/{draft.pk}/preview", None),
        ("POST", f"{URL}/{draft.pk}/run", {"confirm_count": ""}),
        ("GET", f"{URL}/{draft.pk}/result", None),
        ("GET", f"{URL}/{draft.pk}/rejected", None),
    ]
    anonymous = Client()
    for method, url, body in routes:
        if method == "GET":
            answer = anonymous.get(url)
        else:
            answer = _post_json(anonymous, url, body)
        assert answer.status_code == 401, url

    for method, url, body in routes:
        if method == "GET":
            answer = _client(accountant).get(url)
        else:
            answer = _post_json(_client(accountant), url, body)
        assert answer.status_code == 403, url
        assert answer.json()["code"] == "forbidden"
