"""The row cap of the employee log's Excel file. The file itself is served by the API (/api/v1/logs/employee/export).

The Django download views this file used to test are gone; their rights, visibility and text-cell checks are in
api/tests/test_logs_export_api.py.
"""

import io
from datetime import date
from decimal import Decimal
from typing import Any

import openpyxl
import pytest
from accounts.models import User
from django.contrib.auth.models import Group
from django.test import Client
from employees.models import ActivityEntry, ActivityKind, Employee
from employees.services import history, macs_writes
from employees.tests.helpers import next_order_number

from logs import export

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
EMPLOYEE_EXPORT_URL = "/api/v1/logs/employee/export"


def _user(name: str, role: str | None, *, first: str = "", last: str = "") -> User:
    user = User.objects.create_user(name, password=PASSWORD, first_name=first, last_name=last)  # noqa: S106
    if role is not None:
        user.groups.add(Group.objects.get(name=role))
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _hire(actor: User, family: str, given: str, register_no: str) -> Employee:
    job: dict[str, Any] = {
        "position": macs_writes.save_position("Нягтлан"),
        "department": macs_writes.save_department("Санхүү"),
        "employee_type": "full_time",
        "status": "active",
        "contract_type": "open_ended",
    }
    values = {
        "family_name": family,
        "given_name": given,
        "register_no": register_no,
        "birth_date": date(1999, 11, 22),
        "gender": "F",
        "work_phone": "99112233",
        "first_hire_date": date(2026, 1, 5),
        "work_conditions": 1,
    }
    return history.hire(
        values,
        {},
        start=date(2026, 1, 5),
        job=job,
        salary=Decimal("2500000"),
        by=actor,
        order_number=next_order_number(),
    )


def _entry(employee: Employee, message: str, **fields: Any) -> ActivityEntry:
    fields.setdefault("kind", ActivityKind.CHANGED)
    return ActivityEntry.objects.create(employee=employee, message=message, **fields)


def _sheet(response: Any) -> Any:
    """The first sheet of a downloaded file. Untyped on purpose: openpyxl's stubs type `active` as Optional."""
    return openpyxl.load_workbook(io.BytesIO(response.content)).active


@pytest.fixture
def actor(db: None) -> User:
    return _user("log_xlsx_actor", None)


@pytest.fixture
def own(actor: User) -> Employee:
    employee = _hire(actor, "Батын", "Сараа", "УБ99120001")
    _entry(employee, "Хаяг өөрчлөгдсөн", changes=[{"field": "Хаяг", "old": "Сүхбаатар", "new": "Баянзүрх"}])
    _entry(
        employee, "Цалингийн нууц өөрчлөлт", sensitive=True, changes=[{"field": "Цалин", "old": "1000", "new": "2000"}]
    )
    _entry(employee, '=HYPERLINK("x")')
    return employee


@pytest.fixture
def other(actor: User) -> Employee:
    employee = _hire(actor, "Доржийн", "Ганзориг", "УБ99120002")
    _entry(employee, "Ажлын байр шилжсэн")
    return employee


@pytest.fixture
def hr(own: Employee, other: Employee) -> User:
    return _user("log_xlsx_hr", "HR", first="Оюун", last="Хүний")


def test_default_row_limit_is_100000() -> None:
    assert export.ROW_LIMIT == 100_000


def test_row_limit_cuts_the_file_with_a_last_line(monkeypatch: pytest.MonkeyPatch, hr: User, own: Employee) -> None:
    monkeypatch.setattr(export, "ROW_LIMIT", 3)
    ws = _sheet(_client(hr).get(EMPLOYEE_EXPORT_URL))
    lines = [row[0].value for row in ws.iter_rows(min_row=2)]
    assert len(lines) == 4
    assert str(lines[-1]).startswith("Хязгаарласан")
