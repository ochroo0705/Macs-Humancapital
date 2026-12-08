"""The order panel: register on a change or hire, edit, upload the signed scan, view it, cancel."""

from datetime import date
from typing import Any

import pytest
from accounts.models import User
from django.contrib.auth.models import Group, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.test import Client
from macs.models import Command

from employees.models import Employee, HrOrder, OrderState
from employees.services import orders

from .test_event_views import promote_data, url
from .test_hire_personal import hire_post, place  # noqa: F401
from .test_views import login_as

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n%test\n"


@pytest.fixture
def hr(client: Client) -> Client:
    login_as(client, "HR", "hr1")
    return client


def order_of(emp: Employee) -> HrOrder:
    return HrOrder.objects.filter(employee=emp, event__isnull=False).get()


def registered_hire(emp: Employee, actor: User) -> HrOrder:
    order = HrOrder.objects.get(employee=emp, is_hire=True)
    return orders.register(order, number="15", date=date(2026, 1, 5), summary="Ажилд авав", issued_by="", by=actor)


def legacy_pending_hire(emp: Employee) -> HrOrder:
    """The hire order turned into a legacy pending row (old data): pending, with no number."""
    HrOrder.objects.filter(employee=emp, is_hire=True).update(state=OrderState.PENDING, number="", number_key="")
    return HrOrder.objects.get(employee=emp, is_hire=True)


def edit_url(emp: Employee, order: HrOrder, tail: str = "") -> str:
    return f"/employees/{emp.pk}/order/{order.pk}/{tail}"


def test_signed_order_cannot_be_edited(hr: Client, hired: Employee, actor: User) -> None:
    order = registered_hire(hired, actor)
    orders.attach_signed_file(order, SimpleUploadedFile("a.pdf", PDF), by=actor)
    data = {"number": "99", "date": "2026-01-06", "summary": "", "issued_by": ""}
    assert hr.post(edit_url(hired, order), data).status_code == 404
    assert hr.get(edit_url(hired, order)).status_code == 404


def test_file_view_hidden_from_other_employees(client: Client, hired: Employee, actor: User) -> None:
    order = registered_hire(hired, actor)
    orders.attach_signed_file(order, SimpleUploadedFile("a.pdf", PDF), by=actor)
    login_as(client, "Employee", "someone")  # linked to nobody
    assert client.get(edit_url(hired, order, "file/")).status_code == 404


def test_missing_file_404_for_a_salary_right_holder(client: Client, hired: Employee, actor: User) -> None:
    order = registered_hire(hired, actor)
    login_as(client, "Accountant", "acc2")
    assert client.get(edit_url(hired, order, "file/")).status_code == 404  # nothing uploaded yet


def test_order_fields_length_error_is_mongolian() -> None:
    from employees.forms import OrderFieldsForm

    form = OrderFieldsForm(data={"number": "x" * 11, "summary": "y" * 51, "issued_by": "z" * 26})
    assert not form.is_valid()
    for name in ("number", "summary", "issued_by"):
        assert "тэмдэгт" in form.errors[name][0], form.errors[name]


def test_cancel_signed_missing_number_names_the_field() -> None:
    from employees.forms import CancelEventForm

    form = CancelEventForm(data={"reason": "алдаа"}, signed=True)
    assert not form.is_valid()
    assert "цуцлах шинэ тушаалын дугаар" in str(form.errors["cancel_order_no"][0]).lower()


def test_suggest_number_is_highest_plain_number_of_the_year_plus_one(hired: Employee, actor: User) -> None:
    assert orders.suggest_number(date(2026, 3, 1)) == "2"  # the hired fixture's order is "1"
    order = HrOrder.objects.get(employee=hired, is_hire=True)
    orders.register(order, number="12", date=date(2026, 1, 5), summary="", issued_by="", by=actor)
    assert orders.suggest_number(date(2026, 3, 1)) == "13"
    assert orders.suggest_number(date(2027, 3, 1)) == "1"  # numbers are counted per calendar year


def test_suggest_number_ignores_lettered_numbers_and_never_guesses_for_letters_only(
    hired: Employee, actor: User
) -> None:
    order = HrOrder.objects.get(employee=hired, is_hire=True)
    orders.register(order, number="А/54", date=date(2026, 1, 5), summary="", issued_by="", by=actor)
    assert orders.suggest_number(date(2026, 3, 1)) == ""


def test_suggest_number_counts_old_program_orders(hired: Employee) -> None:
    Command.objects.create(employee_id=hired.pk, number="20", date=date(2026, 6, 1), summary="Хуучин")
    Command.objects.create(employee_id=hired.pk, number="99", date=date(2025, 6, 1), summary="Өмнөх жил")
    assert orders.suggest_number(date(2026, 7, 1)) == "21"


# --- the order pop-up: attachments list and attach button, the employee page menu (Task 5) ---------------------


def _hr_without_switch(client: Client, name: str) -> User:
    """An HR user whose group no longer carries the attach switch (the change lasts for this test only)."""
    group = Group.objects.get(name="HR")
    group.permissions.remove(Permission.objects.get(codename="attach_order_files", content_type__app_label="accounts"))
    return login_as(client, "HR", name)


def _attach_url(emp: Employee, order: HrOrder) -> str:
    return edit_url(emp, order, "upload/")


def _detail(client: Client, emp: Employee, order: HrOrder) -> str:
    return client.get(edit_url(emp, order, "detail/")).content.decode()


def _removable_attachment(hr: Client, hired: Employee, actor: User, name: str, number: str) -> tuple[HrOrder, Any]:
    """A change order with one extra file that HR may remove."""
    hr.post(url(hired, "promotion"), promote_data(hired, **{"order-number": number, "order-date": "2026-02-01"}))
    order = order_of(hired)
    return order, orders.add_attachment(order, SimpleUploadedFile(name, PDF), by=actor)


def _order_row_html(emp: Employee, order: HrOrder, can_attach: bool) -> str:
    """The «Бусад тушаал» partial with one row, as the Work tab gets it (the row context from detail_page)."""
    row = {"order": order, "legacy": None, "cancels": [], "cancelled_by": None, "scan_ok": True}
    return render_to_string(
        "employees/_orders.html",
        {"orders": [row], "employee": emp, "can_manage": True, "can_attach": can_attach},
    )
