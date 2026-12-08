"""Screens leak test, part B (spec §7): orders register and print, reports and their exports,
and two scope modes (nothing ticked, own team). A limited HR user never sees, counts or opens a person outside the
scope. Shares fixtures and helpers with part A (test_scope_screens.py).
"""

# F811: pytest fixtures imported from part A are requested as test parameters, which is how pytest uses them.
# ruff: noqa: F811

import io
import json
import re
from datetime import date
from decimal import Decimal
from typing import Any
from urllib.parse import quote_plus

import openpyxl
import pytest
from accounts import roles
from accounts.models import User
from config import paths
from django.db import connection
from django.test import Client
from django.utils import timezone
from leave.services import records
from leave.services.records import Draft
from macs.models import Command, DisciplineRow, DisciplineType, FactoryAccidentRow

from employees.models import Employee

from .conftest import named
from .test_scope_screens import (  # noqa: F401 (fixtures and helpers shared with part A)
    IN_FAMILY,
    OUT_FAMILY,
    OUT_GIVEN,
    OUT_ORDER,
    OUT_REGISTER,
    _client,
    _hire,
    _user_in,
    due_soon,
    hr_north,
    leave_type,
    north,
    people,
    root,
    south,
    working_day,
)
from .test_today import frozen_today  # noqa: F401 (the pinned clock, used by working_day)

pytestmark = pytest.mark.django_db

THIRD_FAMILY, THIRD_GIVEN = "Гуравдугаар", "Баатар"  # branch north, reports to the inside person (own-team scope)
FOURTH_FAMILY, FOURTH_GIVEN = "Дөрөвдүгээр", "Сараа"  # branch south, reports to nobody in scope
LEGACY_OUT = "Хуучин гадны тушаал"  # a MACS order row of the outside person
LEGACY_IN = "Хуучин дотны тушаал"  # a MACS order row of the inside person


def _year_period() -> dict[str, str]:
    """The whole current year, so the rows these tests create this year (dated from today's year) fall inside it."""
    year = timezone.localdate().year
    return {"from": f"{year}-01-01", "to": f"{year}-12-31"}


@pytest.fixture
def hr_all(db: None) -> Client:
    """Control: an HR user who is not limited sees everyone, so each screen really would show the outside person."""
    return _client(_user_in(roles.HR, "hr_all_b"))


def _get(client: Client, name: str, url: str, params: dict[str, str] | None = None, htmx: bool = False) -> str:
    headers = {"HX-Request": "true"} if htmx else {}
    response = client.get(url, params or {}, headers=headers)
    assert response.status_code == 200, f"{name} answered {response.status_code}"
    return response.content.decode()


def _api(client: Client, name: str, url: str, params: dict[str, str] | None = None) -> str:
    """A report API answer as text with the Mongolian letters unescaped (JSON writes them as backslash-u escapes)."""
    response = client.get(url, params or {})
    assert response.status_code == 200, f"{name} answered {response.status_code}"
    return json.dumps(response.json(), ensure_ascii=False)


def _xlsx_text(response: Any) -> str:
    assert response.status_code == 200, f"export answered {response.status_code}"
    book = openpyxl.load_workbook(io.BytesIO(response.content))
    cells = (cell for sheet in book.worksheets for row in sheet.iter_rows(values_only=True) for cell in row)
    return " ".join(str(cell) for cell in cells if cell is not None)


def _no_echo(body: str, query: str) -> str:
    """A search box echoes the typed text in its value, and a print link carries it in its address (?q=...).
    That echo is not a person or order shown by the screen. Only the echo is removed: the same text elsewhere stays."""
    body = body.replace(f'value="{query}"', "")
    return re.sub(rf"([?&](?:q|emp)={re.escape(quote_plus(query))})(?=[&\"'])", "", body)


def _leave_on(employee: Employee, leave_type_row: Any, actor: User, day: date) -> None:
    today = timezone.localdate()
    draft = Draft(employee, leave_type_row, day, day)
    assert not records.check(draft, today).errors
    records.record(draft, actor, today)


def _leave_today(employee: Employee, leave_type_row: Any, actor: User) -> None:
    _leave_on(employee, leave_type_row, actor, timezone.localdate())


def _type_code() -> int:
    """The factory_accident_type row every accident row points to (no model for it)."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT faccident_type_id FROM factory_accident_type")  # no LIMIT: Firebird has none
        found = cursor.fetchone()
        if found is not None:
            return int(found[0])
        cursor.execute(
            "INSERT INTO factory_accident_type (description) VALUES (%s) RETURNING faccident_type_id", ["Тест"]
        )
        return int(cursor.fetchone()[0])


def _accident(person: Employee) -> None:
    FactoryAccidentRow.objects.create(
        kind="accident",
        type_code=_type_code(),
        employee=person,
        accident_date=date(timezone.localdate().year, 6, 15),
        group_accident=None,
        facc_type=3,
        facc_reason=14,
        facc_result=3,
        name="Осол",
        branch=None,
    )


def _discipline(person: Employee) -> None:
    DisciplineRow.objects.create(
        employee=person,
        from_discipline="Санхүүгийн алба",
        discipline_type=named(DisciplineType, "Сануулга"),
        discipline_date=date(timezone.localdate().year, 2, 10),
        description="Хоцорсон",
        discipline_sal_percent=Decimal("12.50"),
        discipline_enddate=date(timezone.localdate().year, 5, 1),
    )


# --- orders register, its search and print ---


def _legacy_orders(people: tuple[Employee, Employee]) -> None:
    inside, outside = people
    Command.objects.create(employee_id=outside.pk, number="А/77", date=date(2025, 2, 2), summary=LEGACY_OUT)
    Command.objects.create(employee_id=inside.pk, number="А/78", date=date(2025, 2, 3), summary=LEGACY_IN)


# --- reports: one per family, each on the page, the print page and the Excel file ---


def _report_surfaces(client: Client, key: str, params: dict[str, str]) -> dict[str, str]:
    return {
        "page": _api(client, f"{key} page", f"/api/v1/reports/{key}", params),
        "print": _api(client, f"{key} print", f"/api/v1/reports/{key}/print", params),
        "excel": _xlsx_text(client.get(f"/api/v1/reports/{key}/excel", params)),
    }


def _assert_report_scoped(hr_north: Client, hr_all: Client, key: str, params: dict[str, str]) -> None:
    for surface, text in _report_surfaces(hr_all, key, params).items():
        assert OUT_FAMILY in text, f"{key} {surface}: control does not show the outside person"
    for surface, text in _report_surfaces(hr_north, key, params).items():
        assert IN_FAMILY in text, f"{key} {surface}: the inside person is missing"
        assert OUT_FAMILY not in text, f"{key} {surface}: the outside person leaks"


def test_staff_list_report_and_exports_hide_outside_person(
    hr_north: Client, hr_all: Client, people: tuple[Employee, Employee]
) -> None:
    _assert_report_scoped(hr_north, hr_all, "staff-list", {})


def test_leave_report_and_exports_hide_outside_person(
    hr_north: Client, hr_all: Client, people: tuple[Employee, Employee], due_soon: None
) -> None:
    _assert_report_scoped(hr_north, hr_all, "leave-requests", _year_period())


def test_movements_report_and_exports_hide_outside_person(
    hr_north: Client, hr_all: Client, people: tuple[Employee, Employee]
) -> None:
    _assert_report_scoped(hr_north, hr_all, "movements", _year_period())


def test_personal_list_report_and_exports_hide_outside_person(
    hr_north: Client, hr_all: Client, people: tuple[Employee, Employee]
) -> None:
    inside, outside = people
    _discipline(inside)
    _discipline(outside)
    _assert_report_scoped(hr_north, hr_all, "discipline", _year_period())


def test_safety_report_and_exports_ignore_outside_accident(
    hr_north: Client, hr_all: Client, people: tuple[Employee, Employee]
) -> None:
    """The safety report shows counts, not names: the outside accident must change the control's numbers
    (page, print and Excel) and must leave the limited user's numbers as they were."""
    inside, outside = people
    _accident(inside)
    before_all = _report_surfaces(hr_all, "accidents", _year_period())
    before_limited = _report_surfaces(hr_north, "accidents", _year_period())
    _accident(outside)
    after_all = _report_surfaces(hr_all, "accidents", _year_period())
    after_limited = _report_surfaces(hr_north, "accidents", _year_period())

    def same_page(text: str) -> str:
        return re.sub(r"[A-Za-z0-9]{32,}", "", text)  # a page carries a new CSRF token on every request

    for surface in before_all:
        assert same_page(after_all[surface]) != same_page(before_all[surface]), (
            f"{surface}: control does not count the outside accident"
        )
        assert same_page(after_limited[surface]) == same_page(before_limited[surface]), (
            f"{surface}: the outside accident is counted"
        )


# The activity log by employee (logs:employee and its Excel file) was a Django page and was deleted with logs/views.py.
# Its scope test is in app/api/tests/test_logs_api.py and test_logs_export_api.py.


# --- scope modes across the screens ---


def _screens(client: Client) -> dict[str, str]:
    """The full page of each screen the scope governs: orders, staff report (the employees screen).
    The leave pages are React now: their scope is checked by the leave API tests."""
    return {
        "orders register": _get(client, "orders register", paths.orders()),
        "staff report": _api(client, "staff report", "/api/v1/reports/staff-list"),
    }


# --- reports: the employee filter, and a saved view (only the staff list keeps saved views) ---


def test_movements_employee_filter_for_outside_person_is_reset(
    hr_north: Client, hr_all: Client, people: tuple[Employee, Employee]
) -> None:
    """The movements report has an employee filter. An outside pk in the address is reset to the default (table.py),
    so the visible people show and the outside person does not."""
    inside, outside = people
    params = {**_year_period(), "employee": str(outside.pk)}
    for surface, text in _report_surfaces(hr_all, "movements", params).items():  # control
        assert OUT_FAMILY in text, surface
    for surface, text in _report_surfaces(hr_north, "movements", params).items():
        assert IN_FAMILY in text, surface
        assert OUT_FAMILY not in text, surface
