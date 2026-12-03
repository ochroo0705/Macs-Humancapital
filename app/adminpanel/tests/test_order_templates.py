"""The order template service of the admin panel (adminpanel.order_templates): the list, the editor page, save, reset,
upload, preview and download. Rights come from the registered OrderTemplateAdmin (adminpanel.rights); the document work
is the request-free service in employees.services.order_template_admin, tested in its own file."""

import io
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from accounts.models import User
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.db import connection
from django.http import Http404
from django.test.utils import CaptureQueriesContext
from docx import Document
from employees.models import CompanySettings, Employee, OrderTemplate, OrderType
from employees.services import history, macs_writes, order_docs

from adminpanel.order_templates import (
    list_order_templates,
    load_editor,
    preview_template,
    reset_template,
    save_template_doc,
    template_download,
    upload_template,
)
from adminpanel.rights import NOT_FOUND_MESSAGE

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
HIRED = OrderType.HIRED


@pytest.fixture(autouse=True)
def private_files(settings: Any, tmp_path: Path) -> None:
    settings.ORDER_FILES_ROOT = tmp_path
    OrderTemplate.ensure_all()


def _user(name: str, codenames: list[str] | None = None, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_staff=staff)
    for full_name in codenames or []:  # "app_label.codename", e.g. "macs.view_employees"
        app_label, _, codename = full_name.partition(".")
        user.user_permissions.add(Permission.objects.get(content_type__app_label=app_label, codename=codename))
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture
def admin_user() -> User:
    return User.objects.create_superuser("tpl_admin", password=PASSWORD)  # noqa: S106


@pytest.fixture
def view_only() -> User:
    """Staff who may open and download every template, but not change one."""
    return _user("tpl_view", ["employees.view_ordertemplate", "macs.view_employees"])


@pytest.fixture
def no_view() -> User:
    return _user("tpl_none")


@pytest.fixture
def non_staff() -> User:
    return _user("tpl_nonstaff", ["employees.view_ordertemplate", "macs.view_employees"], staff=False)


def _row(order_type: OrderType) -> OrderTemplate:
    return OrderTemplate.objects.get(order_type=order_type.value)


def _store(order_type: OrderType, data: bytes, show_letterhead: bool = True) -> None:
    row = _row(order_type)
    row.file.save("mine.docx", ContentFile(data), save=False)
    row.show_letterhead = show_letterhead
    row.save()


def _docx(*paragraphs: str) -> bytes:
    document = Document()
    for text in paragraphs:
        document.add_paragraph(text)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def _docx_with_table() -> bytes:
    document = Document()
    document.add_paragraph("Хүснэгттэй загвар")
    document.add_table(rows=1, cols=1)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def _doc(text: str) -> dict[str, Any]:
    paragraph = {"align": "left", "bold": False, "italic": False, "size": None, "numbered": False, "show_if": None}
    return {"paragraphs": [{**paragraph, "parts": [{"text": text}]}]}


def _read(handle: Any) -> bytes:
    try:
        data: bytes = handle.read()
    finally:
        handle.close()
    return data


def _job_values() -> dict[str, Any]:
    return {
        "position": macs_writes.save_position("Нягтлан"),
        "department": macs_writes.save_department("Санхүү"),
        "employee_type": "full_time",
        "status": "active",
        "contract_type": "open_ended",
    }


@pytest.fixture
def hired(admin_user: User) -> Employee:
    return history.hire(
        {
            "family_name": "Батын",
            "given_name": "Сараа",
            "register_no": "УБ99112233",
            "birth_date": date(1999, 11, 22),
            "gender": "F",
            "work_phone": "99112233",
            "first_hire_date": date(2026, 1, 5),
            "work_conditions": 1,
        },
        {},
        start=date(2026, 1, 5),
        job=_job_values(),
        salary=Decimal("2500000"),
        by=admin_user,
        order_number="1",
        order_date=date(2026, 1, 5),
    )


def test_list_has_all_six_types_with_source_and_flags(admin_user: User) -> None:
    _store(HIRED, _docx("Загвар"), show_letterhead=False)

    result = list_order_templates(admin_user)

    assert result["can_change"] is True
    assert [row["order_type"] for row in result["rows"]] == list(OrderType.values)
    hired_row = next(row for row in result["rows"] if row["order_type"] == HIRED)
    assert hired_row["source"] == "Өөрийн файл"
    assert hired_row["letterhead"] is False
    others = [row for row in result["rows"] if row["order_type"] != HIRED]
    assert {row["source"] for row in others} == {"Анхдагч (стандарт)"}
    assert all(row["letterhead"] is True for row in others)
    needed = CompanySettings.get()
    assert all(row["needed"] == needed.requires_order(row["order_type"]) for row in result["rows"])


def test_list_query_count_bounded(admin_user: User, view_only: User) -> None:
    for user in (admin_user, view_only):
        with CaptureQueriesContext(connection) as context:
            list_order_templates(user)
        assert len(context.captured_queries) <= 5


def test_load_editor_returns_doc_fields_and_scope_limited_choices(
    admin_user: User, view_only: User, hired: Employee
) -> None:
    page = load_editor(admin_user, _row(HIRED).pk)

    assert page["doc"] is not None
    assert page["doc"]["paragraphs"]
    assert page["uses_starter"] is True
    assert page["can_change"] is True
    assert page["fields"] and all(
        {"name", "label", "meaning", "for_this_type", "group"} <= set(f) for f in page["fields"]
    )
    assert all(item["for_this_type"] for group in page["panel_groups"] for item in group["items"])
    assert all(item["for_this_type"] is False for item in page["other_fields"])
    assert [choice["pk"] for choice in page["employee_choices"]] == [hired.pk]

    # A user who may view the template but not the employees is offered nobody for the preview picker.
    no_employees = _user("tpl_noemp", ["employees.view_ordertemplate"])
    assert load_editor(no_employees, _row(HIRED).pk)["employee_choices"] == []
    assert [c["pk"] for c in load_editor(view_only, _row(HIRED).pk)["employee_choices"]] == [hired.pk]


def test_load_editor_read_only_file_has_doc_none(admin_user: User) -> None:
    _store(HIRED, _docx_with_table())

    page = load_editor(admin_user, _row(HIRED).pk)

    assert page["doc"] is None
    assert page["uses_starter"] is False
    assert page["can_change"] is True


def test_view_only_user_can_load_and_preview_not_save(view_only: User, hired: Employee) -> None:
    row = _row(HIRED)
    updated_at = load_editor(view_only, row.pk)["updated_at"]

    assert load_editor(view_only, row.pk)["can_change"] is False
    pdf = preview_template(view_only, row.pk, None, None, True)
    assert pdf.startswith(b"%PDF")

    with pytest.raises(PermissionDenied):
        save_template_doc(view_only, row.pk, updated_at, _doc("Сайн уу"), True)
    with pytest.raises(PermissionDenied):
        upload_template(view_only, row.pk, _docx("Загвар"), "mine.docx", True)
    with pytest.raises(PermissionDenied):
        reset_template(view_only, row.pk)


def test_user_without_view_404(no_view: User) -> None:
    row = _row(HIRED)

    with pytest.raises(Http404, match=NOT_FOUND_MESSAGE):
        list_order_templates(no_view)
    with pytest.raises(Http404, match=NOT_FOUND_MESSAGE):
        load_editor(no_view, row.pk)
    with pytest.raises(Http404, match=NOT_FOUND_MESSAGE):
        save_template_doc(no_view, row.pk, row.updated_at.isoformat(), _doc("x"), True)
    with pytest.raises(Http404, match=NOT_FOUND_MESSAGE):
        template_download(no_view, row.pk, "current")


def test_non_staff_404(non_staff: User) -> None:
    with pytest.raises(Http404, match=NOT_FOUND_MESSAGE):
        load_editor(non_staff, _row(HIRED).pk)


def test_save_roundtrip_load_shows_saved_doc(admin_user: User) -> None:
    row = _row(HIRED)
    before = load_editor(admin_user, row.pk)["updated_at"]

    saved_at = save_template_doc(admin_user, row.pk, before, _doc("Сайн уу"), False)
    page = load_editor(admin_user, row.pk)

    assert saved_at != before
    assert page["updated_at"] == saved_at
    assert page["show_letterhead"] is False
    assert page["doc"] is not None
    assert page["doc"]["paragraphs"][0]["parts"] == [{"text": "Сайн уу"}]


def test_download_current_and_starter_use_the_right_source(admin_user: User) -> None:
    starter = order_docs.starter_path(HIRED).read_bytes()
    name = order_docs.TEMPLATE_FILES[HIRED]

    handle, filename, label = template_download(admin_user, _row(HIRED).pk, "current")
    assert _read(handle) == starter
    assert filename == name
    assert label == HIRED.label

    uploaded = _docx("Өөрийн загвар")
    _store(HIRED, uploaded)
    assert _read(template_download(admin_user, _row(HIRED).pk, "current")[0]) == uploaded
    assert _read(template_download(admin_user, _row(HIRED).pk, "starter")[0]) == starter


def test_download_needs_only_view(view_only: User) -> None:
    row = _row(HIRED)
    handle, filename, _label = template_download(view_only, row.pk, "starter")
    assert _read(handle) == order_docs.starter_path(HIRED).read_bytes()
    assert filename == order_docs.TEMPLATE_FILES[HIRED]
