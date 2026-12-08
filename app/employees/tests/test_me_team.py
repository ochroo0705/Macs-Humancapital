"""My page: the manager's team strip («Багийн чөлөө») and the holiday line; the Today page's link to My page.

A manager sees names and dates only (no leave type) for the own team, even without the leave view right.
"""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from accounts.models import User
from django.contrib.auth.models import Group
from django.test import Client
from django.utils import timezone
from leave.models import LeaveTypeExt
from macs.models import LeaveAssign, LeaveTypeRow

from employees.models import Employee, JobRecord
from employees.scope import team_ids
from employees.services import history, me_page
from employees.tests.conftest import hire_values, link_login
from employees.tests.helpers import next_order_number

pytestmark = pytest.mark.django_db
TODAY = date(2026, 10, 30)
PASSWORD = "x-long-pass-123"  # noqa: S105
LEAVE_TYPE = "Өвчний амралт"


@pytest.fixture(autouse=True)
def _frozen(monkeypatch: pytest.MonkeyPatch) -> None:
    """The My page and the Today page read timezone.localdate(); freeze it so the fixed dates sit in the window."""
    monkeypatch.setattr(timezone, "localdate", lambda *a, **k: TODAY)


@pytest.fixture
def sick() -> LeaveTypeRow:
    row = LeaveTypeRow.objects.create(name=LEAVE_TYPE)
    LeaveTypeExt.objects.create(leave_type=row, uses_annual_balance=False, is_paid=True)
    return row


@pytest.fixture
def boss(actor: User, job_values: dict[str, Any]) -> Employee:
    values = hire_values("УБ99000010") | {"given_name": "Батаа"}
    return history.hire(
        values,
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=Decimal("2500000"),
        by=actor,
        order_number=next_order_number(),
    )


def _hire(actor: User, job_values: dict[str, Any], register_no: str, given: str, manager: Employee | None) -> Employee:
    values = hire_values(register_no) | {"given_name": given}
    emp = history.hire(
        values,
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=Decimal("2500000"),
        by=actor,
        order_number=next_order_number(),
    )
    if manager is not None:
        JobRecord.objects.filter(employee=emp).update(manager=manager)
    return emp


def _leave(employee: Employee, leave_type: LeaveTypeRow, start: date, end: date) -> None:
    """A recorded leave as the old program wrote it (status NULL = recorded)."""
    LeaveAssign.objects.create(employee=employee, leave_type=leave_type, date1=start, date2=end, status=None)


def _away(manager: Employee) -> list[dict[str, Any]]:
    return me_page.team_away(manager, TODAY, team_ids(manager.pk, TODAY))


def _login(employee: Employee, name: str) -> Client:
    """A login in the Employee role, linked to `employee` (may use My page, no employee rights)."""
    user = User.objects.create_user(name, password=PASSWORD)
    user.groups.add(Group.objects.get_or_create(name="Employee")[0])
    link_login(employee, user)
    client = Client()
    client.force_login(user)
    return client


def test_team_away_lists_only_the_team(
    actor: User, boss: Employee, job_values: dict[str, Any], sick: LeaveTypeRow
) -> None:
    report = _hire(actor, job_values, "УБ99000011", "Болд", boss)
    _hire(actor, job_values, "УБ99000012", "Отгон", boss)  # no leave
    outsider = _hire(actor, job_values, "УБ99000013", "Гантулга", None)
    _leave(report, sick, date(2026, 11, 2), date(2026, 11, 3))
    _leave(outsider, sick, date(2026, 11, 2), date(2026, 11, 3))

    found = _away(boss)

    assert [(a["employee"].pk, a["start"], a["end"]) for a in found] == [
        (report.pk, date(2026, 11, 2), date(2026, 11, 3))
    ]


def test_team_away_lists_a_report_on_leave_today(
    actor: User, boss: Employee, job_values: dict[str, Any], sick: LeaveTypeRow
) -> None:
    report = _hire(actor, job_values, "УБ99000014", "Болд", boss)
    _leave(report, sick, TODAY, TODAY)
    assert [a["employee"].pk for a in _away(boss)] == [report.pk]


def test_team_away_ignores_leave_after_the_window(
    actor: User, boss: Employee, job_values: dict[str, Any], sick: LeaveTypeRow
) -> None:
    report = _hire(actor, job_values, "УБ99000015", "Болд", boss)
    _leave(report, sick, date(2026, 11, 13), date(2026, 11, 14))  # window is 2026-10-30 .. 2026-11-12
    assert _away(boss) == []


def test_team_away_empty_without_reports(actor: User, job_values: dict[str, Any], sick: LeaveTypeRow) -> None:
    alone = _hire(actor, job_values, "УБ99000016", "Ганаа", None)
    assert _away(alone) == []


