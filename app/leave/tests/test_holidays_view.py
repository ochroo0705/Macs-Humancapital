from datetime import date

import pytest
from accounts.models import User
from macs.models import Employee, LeaveAssign, LeaveTypeRow

from leave.services import writes
from leave.services.holiday_page import apply_holiday_action

pytestmark = pytest.mark.django_db


NOV_WEEK = (date(2026, 11, 2), date(2026, 11, 6))  # Mon-Fri, 5 working days


def _add_wed_holiday(actor: User) -> None:
    # the holiday page's «add» action, as a service call: it also recounts the leave on that day
    apply_holiday_action(2026, "add", "2026-11-04", "Амралт", actor)


def test_recount_updates_info_hr_rows(employee: Employee, annual: LeaveTypeRow, actor: User) -> None:
    a = writes.record_assign(employee, annual, *NOV_WEEK, 5, "", actor)
    _add_wed_holiday(actor)
    a.refresh_from_db()
    assert a.adays == 4


def test_recount_skips_old_rows(employee: Employee, annual: LeaveTypeRow, actor: User) -> None:
    old = LeaveAssign.objects.create(
        employee=employee,
        leave_type=annual,
        date1=NOV_WEEK[0],
        date2=NOV_WEEK[1],
        status=LeaveAssign.APPROVED,
        adays=5,
        comment="",
    )
    _add_wed_holiday(actor)
    old.refresh_from_db()
    assert old.adays == 5


def test_recount_skips_cancelled(employee: Employee, annual: LeaveTypeRow, actor: User) -> None:
    a = writes.record_assign(employee, annual, *NOV_WEEK, 5, "", actor)
    writes.cancel_assign(a, writes.snapshot(a), "тест", mistake=False, by=actor)
    _add_wed_holiday(actor)
    a.refresh_from_db()
    assert a.adays == 5
