"""GET /api/v1/admin-order-templates and its routes: the list, the editor page, save, reset, upload, preview and
download of the order templates. The rules come from adminpanel.order_templates; these tests pin the shapes, the rights
(401, 403 "forbidden" for a non-staff user and for a view-only user's writes, 404 for an unknown template), the refused
saves and uploads (200 with ok false, nothing written), the preview (a PDF that creates nothing) and the download
audit event."""

import io
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from accounts import audit_context
from accounts.models import SystemLogEntry, User
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import InMemoryUploadedFile, SimpleUploadedFile, TemporaryUploadedFile
from django.test import Client
from docx import Document
from employees.models import CompanySettings, Employee, Event, HrOrder, OrderTemplate, OrderType
from employees.order_template_editor_views import (
    BAD_EMPLOYEE_MESSAGE,
    BAD_LETTERHEAD_MESSAGE,
    BAD_REQUEST_MESSAGE,
    BAD_UPDATED_AT_MESSAGE,
)
from employees.services import history, macs_writes, order_docs
from employees.services.order_template_admin import (
    MAX_TEMPLATE_BYTES,
    NOT_DOCX_MESSAGE,
    NOT_EDITABLE_MESSAGE,
    STALE_MESSAGE,
    TOO_BIG_MESSAGE,
)
from employees.tests.conftest import hire_values

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
TEMPLATES = "/api/v1/admin-order-templates"
NOT_LOGGED_IN = {"field_errors": {}, "form_errors": ["Нэвтрэх шаардлагатай."], "code": "not_authenticated"}
FORBIDDEN = {"field_errors": {}, "form_errors": ["Хандах эрх байхгүй."], "code": "forbidden"}
NOT_FOUND = {"field_errors": {}, "form_errors": ["Хуудас олдсонгүй"]}
FIRED = OrderType.FIRED
HIRED = OrderType.HIRED


@pytest.fixture(autouse=True)
def _private_files(settings: Any, tmp_path: Path) -> Iterator[None]:
    settings.ORDER_FILES_ROOT = tmp_path
    yield
    audit_context.clear_context()


def _user(name: str, *, staff: bool = True, superuser: bool = False, perms: tuple[str, ...] = ()) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_staff=staff, is_superuser=superuser)
    for codename in perms:
        user.user_permissions.add(Permission.objects.get(content_type__app_label="employees", codename=codename))
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def superuser() -> User:
    return _user("order_tpl_api_super", superuser=True)


@pytest.fixture
def admin_client(superuser: User) -> Client:
    return _client(superuser)


@pytest.fixture
def view_client() -> Client:
    return _client(_user("order_tpl_api_viewer", perms=("view_ordertemplate",)))


@pytest.fixture
def actor(db: None) -> User:
    return User.objects.create_user("order_tpl_api_actor", password=PASSWORD)  # noqa: S106


@pytest.fixture
def job_values(db: None) -> dict[str, Any]:
    return {
        "position": macs_writes.save_position("Нягтлан"),
        "department": macs_writes.save_department("Санхүү"),
        "employee_type": "full_time",
        "status": "active",
        "contract_type": "open_ended",
    }


@pytest.fixture
def hired(actor: User, job_values: dict[str, Any]) -> Employee:
    return history.hire(
        hire_values(),
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=Decimal("2500000"),
        by=actor,
        order_number="1",
        order_date=date(2026, 1, 5),
    )


def _row(order_type: OrderType) -> OrderTemplate:
    OrderTemplate.ensure_all()
    return OrderTemplate.objects.get(order_type=order_type.value)


def _para(*parts: dict[str, str]) -> dict[str, Any]:
    return {"align": "left", "bold": False, "italic": False, "size": None, "parts": list(parts)}


def _doc(text: str = "Тушаалын текст") -> dict[str, Any]:
    return {"paragraphs": [_para({"text": text})]}


def _docx(*paragraphs: str) -> bytes:
    document = Document()
    for text in paragraphs:
        document.add_paragraph(text)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def _save(client: Client, pk: int, updated_at: str, doc: Any = None, show_letterhead: bool = True) -> Any:
    body = {"updated_at": updated_at, "doc": _doc() if doc is None else doc, "show_letterhead": show_letterhead}
    return client.post(f"{TEMPLATES}/{pk}/save", body, content_type="application/json")


def _upload(client: Client, pk: int, data: bytes, filename: str = "загвар.docx", show: str = "true") -> Any:
    upload = SimpleUploadedFile(filename, data, content_type=order_docs.DOCX_TYPE)
    return client.post(f"{TEMPLATES}/{pk}/upload", {"file": upload, "show_letterhead": show})


def _json_post(client: Client, path: str, raw: Any) -> Any:
    return client.post(path, raw, content_type="application/json")


@pytest.fixture
def read_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    """Records every read() the server makes on an uploaded file, with the arguments it was given."""
    calls: list[tuple[Any, ...]] = []

    def recording_read(self: Any, *args: Any) -> bytes:
        # SimpleUploadedFile (the test client's own copy, read while the request is encoded) is not the server's file.
        if type(self) is not SimpleUploadedFile:
            calls.append(args)
        return self.file.read(*args)

    for upload_class in (InMemoryUploadedFile, TemporaryUploadedFile):
        monkeypatch.setattr(upload_class, "read", recording_read)
    return calls


def test_get_requires_login_401() -> None:
    row = _row(FIRED)
    anonymous = Client()
    response = anonymous.get(TEMPLATES)
    assert response.status_code == 401
    assert response.json() == NOT_LOGGED_IN
    assert anonymous.get(f"{TEMPLATES}/{row.pk}").json() == NOT_LOGGED_IN


def test_non_staff_403_forbidden() -> None:
    outsider = _client(_user("order_tpl_api_outsider", staff=False, superuser=True))
    row = _row(FIRED)
    response = outsider.get(TEMPLATES)
    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    assert outsider.get(f"{TEMPLATES}/{row.pk}").status_code == 403
    assert _save(outsider, row.pk, row.updated_at.isoformat()).status_code == 403


def test_list_and_page_no_store(admin_client: Client) -> None:
    row = _row(FIRED)
    _row(HIRED)
    listing = admin_client.get(TEMPLATES)
    assert listing.status_code == 200
    assert listing["Cache-Control"] == "no-store"
    body = listing.json()
    assert body["can_change"] is True
    assert len(body["rows"]) == len(OrderType.values)
    assert {"id", "order_type", "label", "source", "needed", "letterhead", "updated_at"} <= set(body["rows"][0])

    page = admin_client.get(f"{TEMPLATES}/{row.pk}")
    assert page.status_code == 200
    assert page["Cache-Control"] == "no-store"
    page_body = page.json()
    assert page_body["id"] == row.pk
    assert page_body["uses_starter"] is True
    assert page_body["can_change"] is True
    assert page_body["doc"] is not None


def test_save_ok_returns_new_updated_at(admin_client: Client) -> None:
    row = _row(FIRED)
    old = row.updated_at.isoformat()
    response = _save(admin_client, row.pk, old, _doc("Шинэ текст"))
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["updated_at"] is not None
    assert body["updated_at"] != old
    assert body["errors"] == []
    assert body["stale"] is False
    row.refresh_from_db()
    assert row.file


def test_save_stale_is_200_ok_false_stale_true(admin_client: Client) -> None:
    row = _row(FIRED)
    old = row.updated_at.isoformat()
    assert _save(admin_client, row.pk, old, _doc("Эхний")).json()["ok"] is True
    response = _save(admin_client, row.pk, old, _doc("Хоёр дахь"))
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["stale"] is True
    assert body["updated_at"] is None
    assert body["errors"] == [STALE_MESSAGE]


def test_save_refused_doc_200_ok_false_errors_listed(admin_client: Client) -> None:
    row = _row(FIRED)
    bad = {"paragraphs": [_para({"field": "no_such_field_here"})]}
    response = _save(admin_client, row.pk, row.updated_at.isoformat(), bad)
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["stale"] is False
    assert body["errors"]
    row.refresh_from_db()
    assert not row.file


def test_view_only_save_reset_upload_403(view_client: Client) -> None:
    row = _row(FIRED)
    assert _save(view_client, row.pk, row.updated_at.isoformat()).status_code == 403
    assert _json_post(view_client, f"{TEMPLATES}/{row.pk}/reset", {}).json() == FORBIDDEN
    assert _upload(view_client, row.pk, _docx("x")).status_code == 403
    page = view_client.get(f"{TEMPLATES}/{row.pk}")
    assert page.status_code == 200
    assert page.json()["can_change"] is False


def test_reset_ok_clears_file(admin_client: Client) -> None:
    row = _row(FIRED)
    assert _upload(admin_client, row.pk, _docx("Өөрийн файл"), show="false").json()["ok"] is True
    row.refresh_from_db()
    assert row.file
    response = _json_post(admin_client, f"{TEMPLATES}/{row.pk}/reset", {})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["updated_at"] is not None
    assert body["errors"] == []
    row.refresh_from_db()
    assert not row.file
    assert row.show_letterhead is True


def test_upload_good_and_bad_file(admin_client: Client) -> None:
    row = _row(FIRED)
    good = _upload(admin_client, row.pk, _docx("Тушаал"), show="false")
    assert good.status_code == 200
    assert good.json()["ok"] is True
    row.refresh_from_db()
    assert row.file
    assert row.show_letterhead is False

    not_word = _upload(admin_client, row.pk, b"%PDF-1.4", filename="загвар.pdf")
    assert not_word.status_code == 200
    assert not_word.json()["ok"] is False
    assert not_word.json()["errors"] == [NOT_DOCX_MESSAGE]

    unknown_tag = _upload(admin_client, row.pk, _docx("{{ no_such_placeholder }}"))
    assert unknown_tag.status_code == 200
    assert unknown_tag.json()["ok"] is False
    assert unknown_tag.json()["stale"] is False
    assert unknown_tag.json()["errors"]
    row.refresh_from_db()
    assert row.show_letterhead is False  # the refused upload changed nothing

    bad_switch = _upload(admin_client, row.pk, _docx("Тушаал"), show="maybe")
    assert bad_switch.status_code == 400
    assert bad_switch.json() == {"ok": False, "errors": [BAD_LETTERHEAD_MESSAGE]}


def test_upload_oversize_is_refused_without_being_read(admin_client: Client, read_calls: list[Any]) -> None:
    row = _row(FIRED)
    too_big = b"\0" * (MAX_TEMPLATE_BYTES + 1)

    response = _upload(admin_client, row.pk, too_big)

    assert response.status_code == 200
    assert response.json() == {"ok": False, "updated_at": None, "errors": [TOO_BIG_MESSAGE], "stale": False}
    assert read_calls == []  # the declared size refused it: the server never read the file
    row.refresh_from_db()
    assert not row.file


def test_upload_reads_at_most_one_byte_past_the_limit(admin_client: Client, read_calls: list[Any]) -> None:
    row = _row(FIRED)

    assert _upload(admin_client, row.pk, _docx("Тушаал")).json()["ok"] is True

    assert read_calls == [(MAX_TEMPLATE_BYTES + 1,)]


def test_view_only_upload_is_403_before_reading(view_client: Client, read_calls: list[Any]) -> None:
    row = _row(FIRED)

    response = _upload(view_client, row.pk, b"\0" * (MAX_TEMPLATE_BYTES + 1))

    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    assert read_calls == []


def test_upload_staff_without_view_right_404(read_calls: list[Any]) -> None:
    row = _row(FIRED)
    novice = _client(_user("order_tpl_api_novice"))

    response = _upload(novice, row.pk, _docx("Тушаал"))

    assert response.status_code == 404
    assert response.json() == NOT_FOUND
    assert read_calls == []


def test_preview_pdf_content_type_and_creates_nothing(admin_client: Client, hired: Employee) -> None:
    row = _row(FIRED)
    CompanySettings.get()  # the one-off company row the renderer creates on first use: setup, as on a first print
    before = (HrOrder.objects.count(), Event.objects.count(), SystemLogEntry.objects.count(), row.updated_at)
    body = {"doc": _doc("Урьдчилан харах"), "employee_id": hired.pk, "show_letterhead": True}

    response = _json_post(admin_client, f"{TEMPLATES}/{row.pk}/preview", body)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    after = (HrOrder.objects.count(), Event.objects.count(), SystemLogEntry.objects.count(), _row(FIRED).updated_at)
    assert after == before
    assert not _row(FIRED).file


def test_preview_unknown_employee_404(admin_client: Client) -> None:
    row = _row(FIRED)
    body = {"doc": _doc(), "employee_id": 987654, "show_letterhead": True}
    response = _json_post(admin_client, f"{TEMPLATES}/{row.pk}/preview", body)
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_preview_bad_body_400(admin_client: Client) -> None:
    row = _row(FIRED)
    path = f"{TEMPLATES}/{row.pk}/preview"
    not_object = _json_post(admin_client, path, [1, 2])
    assert not_object.status_code == 400
    assert not_object.json() == {"ok": False, "errors": [BAD_REQUEST_MESSAGE]}

    bad_letterhead = _json_post(admin_client, path, {"doc": _doc(), "show_letterhead": "yes"})
    assert bad_letterhead.status_code == 400
    assert bad_letterhead.json() == {"ok": False, "errors": [BAD_LETTERHEAD_MESSAGE]}

    bad_employee = _json_post(admin_client, path, {"doc": _doc(), "employee_id": "12", "show_letterhead": True})
    assert bad_employee.status_code == 400
    assert bad_employee.json() == {"ok": False, "errors": [BAD_EMPLOYEE_MESSAGE]}

    bad_save = _json_post(admin_client, f"{TEMPLATES}/{row.pk}/save", {"updated_at": 5, "show_letterhead": True})
    assert bad_save.status_code == 400
    assert bad_save.json() == {"ok": False, "errors": [BAD_UPDATED_AT_MESSAGE]}


def test_download_which_current_and_starter_and_audit_event(admin_client: Client) -> None:
    row = _row(FIRED)
    uploaded = _docx("Өөрийн файл")
    assert _upload(admin_client, row.pk, uploaded).json()["ok"] is True
    starter = order_docs.starter_path(FIRED).read_bytes()
    path = f"{TEMPLATES}/{row.pk}/download"
    name = order_docs.TEMPLATE_FILES[FIRED]

    current = admin_client.get(path, {"which": "current"})
    assert current.status_code == 200
    assert current["Content-Type"] == order_docs.DOCX_TYPE
    assert current["Content-Disposition"].startswith("attachment")
    assert name in current["Content-Disposition"]
    assert b"".join(current.streaming_content) == uploaded

    before = SystemLogEntry.objects.filter(action="order_template_download").count()
    starter_response = admin_client.get(path, {"which": "starter"})
    assert starter_response.status_code == 200
    assert b"".join(starter_response.streaming_content) == starter
    assert SystemLogEntry.objects.filter(action="order_template_download").count() == before + 1
    entry = SystemLogEntry.objects.filter(action="order_template_download").order_by("pk").last()
    assert entry is not None
    assert "Тушаалын загвар:" in entry.message


def test_wrong_pk_404(admin_client: Client) -> None:
    missing = 987654
    assert admin_client.get(f"{TEMPLATES}/{missing}").json() == NOT_FOUND
    assert _save(admin_client, missing, "2026-01-01T00:00:00+00:00").json() == NOT_FOUND
    assert admin_client.get(f"{TEMPLATES}/{missing}/download").status_code == 404
    assert _json_post(admin_client, f"{TEMPLATES}/{missing}/preview", {"show_letterhead": True}).status_code == 404


def test_not_editable_save_is_refused_and_unchanged(admin_client: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    """A stored file the editor cannot show: a save answers 409 not-editable, which the API maps to ok false."""
    from employees.services import order_template_admin as svc

    row = _row(FIRED)
    monkeypatch.setattr(svc, "editor_doc", lambda _row: None)
    response = _save(admin_client, row.pk, row.updated_at.isoformat())
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["stale"] is False
    assert body["errors"] == [NOT_EDITABLE_MESSAGE]


def test_anonymous_writes_and_download_401() -> None:
    row = _row(FIRED)
    anonymous = Client()
    base = f"{TEMPLATES}/{row.pk}"
    assert _save(anonymous, row.pk, row.updated_at.isoformat()).status_code == 401
    assert _json_post(anonymous, f"{base}/reset", {}).status_code == 401
    assert _upload(anonymous, row.pk, _docx("x")).status_code == 401
    assert _json_post(anonymous, f"{base}/preview", {"show_letterhead": True}).status_code == 401
    assert anonymous.get(f"{base}/download").status_code == 401
