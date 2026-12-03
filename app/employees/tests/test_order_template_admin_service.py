"""The request-free order template service (employees/services/order_template_admin.py), called without HTTP."""

import io
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from accounts.models import SystemLogEntry, User
from django.contrib.auth.models import Permission
from django.core.files.base import ContentFile
from django.http import Http404
from docx import Document

from employees.models import Employee, HrOrder, OrderTemplate, OrderType
from employees.services import history, order_docs
from employees.services import order_template_admin as svc

pytestmark = pytest.mark.django_db

FIRED = OrderType.FIRED
HIRED = OrderType.HIRED
STALE_MESSAGE = "Өөр хүн өөрчилсөн байна. Хуудсаа дахин нээнэ үү."
NOT_EDITABLE_MESSAGE = "Энэ загварыг энд засах боломжгүй. Word файл оруулах эсвэл стандарт загварт буцаана уу."
SIZE_MESSAGE = "Файл 5 MB-аас хэтрэхгүй байх ёстой."
DOCX_MESSAGE = "Зөвхөн Word (.docx) файл оруулна уу."


@pytest.fixture(autouse=True)
def private_files(settings: Any, tmp_path: Path) -> None:
    settings.ORDER_FILES_ROOT = tmp_path


@pytest.fixture
def admin_user(db: None) -> User:
    return User.objects.create_superuser("svc_admin", password="x-long-pass-123")  # noqa: S106


@pytest.fixture
def plain_user(db: None) -> User:
    """Staff with no data rights: sees no employee, so the preview's scope check refuses every employee."""
    return User.objects.create_user("svc_plain", password="x-long-pass-123", is_staff=True)  # noqa: S106


@pytest.fixture
def reader(db: None) -> User:
    user = User.objects.create_user("svc_reader", password="x-long-pass-123", is_staff=True)  # noqa: S106
    user.user_permissions.add(
        Permission.objects.get(codename="view_employees", content_type__app_label="macs"),
    )
    return user


def row_of(order_type: OrderType) -> OrderTemplate:
    OrderTemplate.ensure_all()
    return OrderTemplate.objects.get(order_type=order_type.value)


def current_updated_at(order_type: OrderType) -> str:
    return row_of(order_type).updated_at.isoformat()


def para(*parts: dict[str, str], align: str = "left", bold: bool = False) -> dict[str, Any]:
    return {"align": align, "bold": bold, "italic": False, "size": None, "parts": list(parts)}


def text_para(text: str) -> dict[str, Any]:
    return para({"text": text})


def doc_of(*paragraphs: dict[str, Any]) -> dict[str, Any]:
    return {"paragraphs": list(paragraphs)}


def docx_with(*paragraphs: str) -> bytes:
    document = Document()
    for text in paragraphs:
        document.add_paragraph(text)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def docx_with_table() -> bytes:
    document = Document()
    document.add_paragraph("Хүснэгттэй загвар")
    document.add_table(rows=1, cols=1)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def text_of(data: bytes) -> str:
    return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)


def stored_bytes(order_type: OrderType) -> bytes:
    with row_of(order_type).file.open("rb") as handle:
        data: bytes = handle.read()
    return data


def upload(order_type: OrderType, data: bytes) -> None:
    row_of(order_type).file.save("mine.docx", ContentFile(data))


def hire_values(register_no: str = "УБ99112233") -> dict[str, Any]:
    return {
        "family_name": "Батын",
        "given_name": "Сараа",
        "register_no": register_no,
        "birth_date": date(1999, 11, 22),
        "gender": "F",
        "work_phone": "99112233",
        "first_hire_date": date(2026, 1, 5),
        "work_conditions": 1,
    }


@pytest.fixture
def hired(admin_user: User, job_values: dict[str, Any]) -> Employee:
    return history.hire(
        hire_values(),
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=Decimal("2500000"),
        by=admin_user,
        order_number="1",
        order_date=date(2026, 1, 5),
    )


@pytest.fixture
def job_values(db: None) -> dict[str, Any]:
    from employees.services import macs_writes

    return {
        "position": macs_writes.save_position("Нягтлан"),
        "department": macs_writes.save_department("Санхүү"),
        "employee_type": "full_time",
        "status": "active",
        "contract_type": "open_ended",
    }


# --- save_document ---


def test_save_document_writes_docx_and_returns_new_updated_at(admin_user: User) -> None:
    pk = row_of(FIRED).pk
    before = current_updated_at(FIRED)

    new_updated_at = svc.save_document(admin_user, pk, before, doc_of(text_para("Шинэ текст")), True)

    assert isinstance(new_updated_at, str)
    assert new_updated_at != before
    assert new_updated_at == row_of(FIRED).updated_at.isoformat()
    assert "Шинэ текст" in text_of(stored_bytes(FIRED))


def test_save_document_stale_raises_409_with_stale_message(admin_user: User) -> None:
    pk = row_of(FIRED).pk

    with pytest.raises(svc.TemplateRefused) as caught:
        svc.save_document(admin_user, pk, "2000-01-01T00:00:00+00:00", doc_of(text_para("x")), True)

    assert caught.value.status == 409
    assert caught.value.messages == [STALE_MESSAGE]
    assert not row_of(FIRED).file


def test_save_document_on_unrepresentable_file_raises_409_not_editable_and_bytes_unchanged(admin_user: User) -> None:
    upload(FIRED, docx_with_table())
    before = stored_bytes(FIRED)

    with pytest.raises(svc.TemplateRefused) as caught:
        svc.save_document(admin_user, row_of(FIRED).pk, current_updated_at(FIRED), doc_of(text_para("x")), True)

    assert caught.value.status == 409
    assert caught.value.messages == [NOT_EDITABLE_MESSAGE]
    assert stored_bytes(FIRED) == before


def test_save_document_invalid_doc_raises_400_with_problems(admin_user: User) -> None:
    pk = row_of(FIRED).pk

    with pytest.raises(svc.TemplateRefused) as caught:
        svc.save_document(admin_user, pk, current_updated_at(FIRED), doc_of(text_para("bad\x07char")), True)

    assert caught.value.status == 400
    assert caught.value.messages
    assert all(isinstance(message, str) for message in caught.value.messages)
    assert not row_of(FIRED).file


# --- reset_to_starter ---


def test_reset_to_starter_clears_file_and_turns_letterhead_on(admin_user: User) -> None:
    upload(FIRED, docx_with("Өөрийн файл"))
    row = row_of(FIRED)
    row.show_letterhead = False
    row.save()

    new_updated_at = svc.reset_to_starter(admin_user, row.pk)

    row.refresh_from_db()
    assert not row.file
    assert row.show_letterhead is True
    assert new_updated_at == row.updated_at.isoformat()


# --- preview ---


def test_preview_uses_unsaved_doc_and_creates_nothing(admin_user: User, hired: Employee) -> None:
    pk = row_of(HIRED).pk
    updated_before = current_updated_at(HIRED)
    orders_before = HrOrder.objects.count()
    logs_before = SystemLogEntry.objects.count()

    pdf = svc.preview(
        admin_user,
        pk,
        doc_of(para({"field": "employee_full_name"})),
        hired.pk,
        True,
    )

    assert pdf.startswith(b"%PDF")
    assert HrOrder.objects.count() == orders_before
    assert SystemLogEntry.objects.count() == logs_before
    assert current_updated_at(HIRED) == updated_before
    assert not row_of(HIRED).file


def test_preview_employee_outside_scope_is_404(plain_user: User, hired: Employee) -> None:
    with pytest.raises(Http404):
        svc.preview(plain_user, row_of(HIRED).pk, doc_of(text_para("x")), hired.pk, True)


# --- store_upload ---


@pytest.mark.parametrize(
    ("filename", "data", "messages"),
    [
        pytest.param("plan.pdf", docx_with("Текст"), [DOCX_MESSAGE], id="not-docx"),
        pytest.param("big.docx", b"\0" * (5 * 1024 * 1024 + 1), [SIZE_MESSAGE], id="over-5mb"),
        # an unknown placeholder: check_template's own message, compared below (a table alone passes the check)
        pytest.param("unknown.docx", docx_with("Загвар {{ no_such_field }}"), None, id="check-template"),
    ],
)
def test_store_upload_rejects_non_docx_over_5mb_and_check_template_problems(
    admin_user: User, filename: str, data: bytes, messages: list[str] | None
) -> None:
    pk = row_of(FIRED).pk

    with pytest.raises(svc.TemplateRefused) as caught:
        svc.store_upload(admin_user, pk, data, filename, True)

    assert caught.value.status == 400
    if messages is None:
        assert caught.value.messages == order_docs.check_template(data)
        assert caught.value.messages
    else:
        assert caught.value.messages == messages
    assert not row_of(FIRED).file


def test_store_upload_accepts_good_docx_and_sets_updated_by(admin_user: User) -> None:
    pk = row_of(FIRED).pk

    new_updated_at = svc.store_upload(admin_user, pk, docx_with("Сайн файл"), "good.docx", True)

    row = row_of(FIRED)
    assert row.file
    assert row.updated_by == admin_user
    assert new_updated_at == row.updated_at.isoformat()


# --- employee_choices ---


def test_employee_choices_limited_to_500_and_scope(
    monkeypatch: pytest.MonkeyPatch, admin_user: User, reader: User, plain_user: User, hired: Employee, job_values: dict
) -> None:
    assert svc.EMPLOYEE_CHOICE_LIMIT == 500

    # A user with no data rights is offered nobody; a reader sees the working employee.
    assert svc.employee_choices(plain_user) == []
    assert [choice["pk"] for choice in svc.employee_choices(reader)] == [hired.pk]

    # The limit cuts the list: a second working employee is dropped when the limit is 1.
    history.hire(
        hire_values("УБ99112234"),
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=Decimal("2500000"),
        by=admin_user,
        order_number="2",
        order_date=date(2026, 1, 5),
    )
    monkeypatch.setattr(svc, "EMPLOYEE_CHOICE_LIMIT", 1)
    assert len(svc.employee_choices(reader)) == 1
