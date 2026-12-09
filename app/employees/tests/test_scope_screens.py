"""Screens leak test (data scope, spec §7). A limited HR user never sees, counts or opens a person outside the scope.

Part A covers the employee screens: the list (full page, htmx batches, grid and table), the detail page and its
partials, every write that takes an employee pk, the palette, Today, and the register check. Part B (leave, orders,
reports and exports, activity log, scope modes) lives in test_scope_screens_b.py and imports this file's fixtures.
"""

import re
from datetime import date, timedelta
from typing import Any

import pytest
from accounts import roles
from accounts.models import AccessScope, User
from django.contrib.auth.models import Group
from django.test import Client
from django.utils import timezone
from leave.models import LeaveTypeExt
from leave.services import records
from leave.services.records import Draft
from macs.models import Branch, FiredReason, LeaveTypeRow

from employees.forms import JobCorrectionForm
from employees.models import (
    ActivityEntry,
    Department,
    Employee,
    EmployeeExt,
    Event,
    HrOrder,
    JobRecord,
    Position,
    SalaryRecord,
)
from employees.services import events, history, page_writes

from .conftest import hire_values, named, set_ext
from .helpers import next_order_number, record_signed
from .test_today import frozen_today  # noqa: F401 (the pinned clock every test in this file runs on)

# F811: the pinned clock fixture is imported, then requested as a parameter, which is how pytest uses it.
# ruff: noqa: F811

pytestmark = pytest.mark.django_db

IN_FAMILY, IN_GIVEN = "Цэрэнпил", "Оюунчимэг"  # branch north: in scope
OUT_FAMILY, OUT_GIVEN = "Лхагвасүрэн", "Мөнхтуяа"  # branch south: out of scope
IN_REGISTER, OUT_REGISTER = "УБ00000011", "УБ00000022"
PEND_OUT_FAMILY, PEND_OUT_GIVEN = "Тэнгис", "Болд"  # branch south: no order number yet
OUT_ORDER = "7001"  # the order number of the out-of-scope hire
OTHER_FAMILY, OTHER_GIVEN = "Дашдорж", "Саранчимэг"  # branch south: a third person outside the scope
OTHER_REGISTER = "УБ00000044"
PASSWORD = "x-long-pass-123"  # noqa: S105


def _hire(
    actor: User,
    job: dict[str, Any],
    branch: Branch,
    register_no: str,
    family: str,
    given: str,
    order: str = "",
) -> Employee:
    values = {**hire_values(register_no), "family_name": family, "given_name": given}
    start = date(timezone.localdate().year, 1, 1)  # this year, so the reports' whole-year period includes the hire
    # Every hire is numbered (D-083): the given order number, else a fresh one.
    extra: dict[str, Any] = {"order_number": order or next_order_number()}
    if order:
        extra |= {"order_date": start, "order_summary": "Ажилд авах"}
    employee = history.hire(values, {}, start=start, job=dict(job), salary=None, by=actor, **extra)
    Employee.objects.filter(pk=employee.pk).update(branch_id=branch.pk)
    return employee


def _user_in(role: str, name: str, *, limit: list[int] | None = None) -> User:
    user = User.objects.create_user(name, password=PASSWORD)  # noqa: S106
    user.groups.add(Group.objects.get(name=role))
    if limit is not None:
        AccessScope.objects.create(user=user, limited=True, branch_ids=limit)
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _waiting_promotion(employee: Employee, actor: User, position: Position) -> Event:
    """A promotion that waits for its signed order (nothing written yet), effective next month."""
    effective = timezone.localdate() + timedelta(days=30)
    ev = events.record(
        employee,
        type="promotion",
        effective=effective,
        changes={"position": position},
        salary=None,
        reason="",
        note="",
        order_number=next_order_number(),
        by=actor,
    )
    assert ev.applied_at is None
    return ev


@pytest.fixture
def north(db: None) -> Branch:
    return Branch.objects.create(name="Хойд")


@pytest.fixture
def south(db: None) -> Branch:
    return Branch.objects.create(name="Өмнөд")


@pytest.fixture
def people(actor: User, job_values: dict[str, Any], north: Branch, south: Branch) -> tuple[Employee, Employee]:
    """(inside, outside): the first is in branch north, the second in branch south and has an order number."""
    inside = _hire(actor, job_values, north, IN_REGISTER, IN_FAMILY, IN_GIVEN)
    outside = _hire(actor, job_values, south, OUT_REGISTER, OUT_FAMILY, OUT_GIVEN, order=OUT_ORDER)
    return inside, outside


@pytest.fixture
def hr_north(north: Branch, people: tuple[Employee, Employee]) -> Client:
    """An HR user limited to branch north (no employee row of their own)."""
    return _client(_user_in(roles.HR, "hr_north", limit=[north.pk]))


@pytest.fixture(autouse=True)
def working_day(frozen_today: date) -> None:
    """Pins today to a Wednesday (frozen_today): the leave fixtures need a working day, which a weekend lacks."""


@pytest.fixture
def root(db: None) -> User:
    return User.objects.create_superuser("root", password="Root-pass-1")  # noqa: S106


@pytest.fixture
def leave_type(db: None) -> LeaveTypeRow:
    row = LeaveTypeRow.objects.create(name="Чөлөө")
    LeaveTypeExt.objects.create(leave_type=row, uses_annual_balance=False, is_paid=False)
    return row


@pytest.fixture
def due_soon(actor: User, leave_type: LeaveTypeRow, people: tuple[Employee, Employee]) -> None:
    """Both people get a birthday, a contract end, a probation end and leave today: a leak would show on Today."""
    today = timezone.localdate()
    soon = today + timedelta(days=3)
    for employee in people:
        Employee.objects.filter(pk=employee.pk).update(birth_date=date(1990, soon.month, soon.day))
        JobRecord.objects.filter(employee=employee).update(contract_end=today + timedelta(days=5))
        set_ext(employee, probation_end=today + timedelta(days=5))
        draft = Draft(employee, leave_type, today, today)
        assert not records.check(draft, today).errors
        records.record(draft, actor, today)


def _snapshot(pk: int) -> list[Any]:
    """Everything a write on one person could change, plus the global counts of events and activity."""
    return [
        list(Employee.objects.filter(pk=pk).values()),
        list(EmployeeExt.objects.filter(employee_id=pk).values()),
        list(JobRecord.objects.filter(employee_id=pk).values()),
        list(SalaryRecord.objects.filter(employee_id=pk).values()),
        list(HrOrder.objects.filter(employee_id=pk).values()),
        Event.objects.count(),
        ActivityEntry.objects.count(),
    ]


# --- employee page and its partials ---


# --- event cancel: a real waiting change of the outside person; the same request for the inside one is the control ---


# --- Today ---


# --- old pending order rows: no Today tile and no attention item (D-083) ---


# --- command palette ---


# --- register check (hire form) ---


# --- Анхаарах (attention) box ---


# --- hire: a limited user who hires outside the scope is sent to the list, not to a page that 404s ---
# The hire form has no branch field (a branch is set on the employee page), so these tests limit the HR user by
# department, which the hire form does set.


def _hire_post(job: dict[str, Any], department: Department, register_no: str, family: str) -> dict[str, str]:
    return {
        "order-number": next_order_number(),
        "family_name": family,
        "given_name": "Ажилтан",
        "register_no": register_no,
        "birth_date": "1999-11-22",
        "gender": "F",
        "work_phone": "99112233",
        "first_hire_date": "2026-01-05",
        "work_conditions": "1",
        "prior_service_years": "0",
        "prior_service_months": "0",
        "start": "2026-01-05",
        "position": str(job["position"].pk),
        "department": str(department.pk),
        "employee_type": "full_time",
        "status": "active",
        "contract_type": "open_ended",
    }


def _hr_in_department(department: Department) -> Client:
    user = _user_in(roles.HR, "hr_dept")
    AccessScope.objects.create(user=user, limited=True, department_ids=[department.pk])
    return _client(User.objects.get(pk=user.pk))


def _shown_password(page: str) -> str:
    return page.split('rounded bg-surface px-2 py-1 font-mono text-base tracking-wider select-all">')[1].split("<")[0]


# --- controls: the same screens show both people to users who are not limited ---


# --- manager picker: the choice lists only people the user may see (plus the employee's current manager) ---


def _manager_select(body: str) -> str:
    match = re.search(r'<select[^>]*\bname="manager".*?</select>', body, re.S)
    assert match is not None, "no manager select on the page"
    return match.group(0)


@pytest.fixture
def reporting(
    actor: User,
    job_values: dict[str, Any],
    north: Branch,
    south: Branch,
    people: tuple[Employee, Employee],
) -> Employee:
    """Inside branch north, reports to the OUT person (branch south). Other people: IN_FAMILY, OTHER_FAMILY."""
    _, outside = people
    _other = _hire(actor, job_values, south, OTHER_REGISTER, OTHER_FAMILY, OTHER_GIVEN)
    return _hire(actor, {**job_values, "manager": outside}, north, "УБ00000055", "Дэлгэрмаа", "Бат")


def _transfer_post(
    reporting: Employee, job_values: dict[str, Any], position: Position, manager: Employee
) -> dict[str, str]:
    return {
        "effective": timezone.localdate().isoformat(),
        "position": str(position.pk),
        "department": str(job_values["department"].pk),
        "manager": str(manager.pk),
        "reason": "",
        "note": "",
        "order-number": next_order_number(),
    }


def test_correction_form_manager_picker_scoped(
    north: Branch,
    reporting: Employee,
    people: tuple[Employee, Employee],
    job_values: dict[str, Any],
) -> None:
    inside, outside = people
    other = Employee.objects.get(family_name=OTHER_FAMILY)
    record = JobRecord.objects.get(employee=reporting)
    limited = _user_in(roles.HR, "hr_correct", limit=[north.pk])
    scoped = JobCorrectionForm(user=limited, instance=record)
    scoped_choices = scoped.fields["manager"].queryset  # type: ignore[attr-defined]
    assert set(scoped_choices.values_list("pk", flat=True)) == {inside.pk, outside.pk}
    everyone = JobCorrectionForm(instance=record)  # no user: every employee except the employee themself
    everyone_choices = everyone.fields["manager"].queryset  # type: ignore[attr-defined]
    assert set(everyone_choices.values_list("pk", flat=True)) == {inside.pk, outside.pk, other.pk}


def _correction_post(record: JobRecord, manager: Employee, **changes: Any) -> dict[str, Any]:
    """The whole correction form: every job field as the record is now, the manager, a reason, and any change."""
    initial = JobCorrectionForm(instance=record).initial
    data: dict[str, Any] = {f: "" if initial.get(f) is None else initial[f] for f in JobRecord.JOB_FIELDS}
    data.update(manager=manager.pk, reason="засвар", **changes)
    return data


# --- hire branch: the hire form sets the person's branch; a branch-limited hirer may pick only their branches ---


def _branch_select(body: str) -> str:
    match = re.search(r'<select[^>]*\bname="branch".*?</select>', body, re.S)
    assert match is not None, "no branch select on the page"
    return match.group(0)


def _branch_select_tag(body: str) -> str:
    match = re.search(r'<select[^>]*\bname="branch"[^>]*>', body)
    assert match is not None, "no branch select on the page"
    return match.group(0)


def _branch_and_department_hr(branch: Branch, department: int, name: str) -> Client:
    """An HR user limited by BOTH a branch and a department: they see the people in either."""
    user = User.objects.create_user(name, password=PASSWORD)  # noqa: S106
    user.groups.add(Group.objects.get(name=roles.HR))
    AccessScope.objects.create(user=user, limited=True, branch_ids=[branch.pk], department_ids=[department])
    return _client(User.objects.get(pk=user.pk))


def _stored_branch(employee: Employee) -> int | None:
    return Employee.objects.get(pk=employee.pk).branch_id


# --- leavers: the picker offers only people who work here now, plus the employee's current manager ---


def _terminate(employee: Employee, actor: User) -> None:
    record_signed(
        employee,
        type="termination",
        effective=timezone.localdate(),
        changes={},
        salary=None,
        reason="",
        note="",
        order_number=next_order_number(),
        by=actor,
        fired_reason=named(FiredReason, "Өөрийн хүсэлтээр"),
    )


@pytest.fixture
def leavers(actor: User, job_values: dict[str, Any], north: Branch) -> tuple[Employee, Employee]:
    """(terminated, dismissed): both in branch north, neither works here now. The second has no HR job history
    and a MACS emptype of 3 (dismissed), so it is judged by the MACS row, as the employee list judges it."""
    gone = _hire(actor, job_values, north, "УБ00000031", "Явсан", "Бат")
    _terminate(gone, actor)
    dismissed = _hire(actor, job_values, north, "УБ00000032", "Чөлөөлөгдсөн", "Дорж")
    JobRecord.objects.filter(employee=dismissed).delete()
    Employee.objects.filter(pk=dismissed.pk).update(emptype=3)
    return gone, dismissed


@pytest.fixture
def ex_boss_report(actor: User, job_values: dict[str, Any], north: Branch) -> tuple[Employee, Employee]:
    """(ex_manager, report): the report's current manager has left."""
    ex = _hire(actor, job_values, north, "УБ00000041", "Хуучин", "Дарга")
    report = _hire(actor, {**job_values, "manager": ex}, north, "УБ00000042", "Тайлагдсан", "Ажилтан")
    _terminate(ex, actor)
    return ex, report


def _assert_no_leaver(select: str, leaver_people: tuple[Employee, Employee]) -> None:
    for leaver in leaver_people:
        code, family = leaver.code or "", leaver.family_name or ""
        assert code and family and family not in select and code not in select


def test_correction_form_manager_picker_keeps_current_leaver_only(
    north: Branch,
    people: tuple[Employee, Employee],
    ex_boss_report: tuple[Employee, Employee],
    leavers: tuple[Employee, Employee],
) -> None:
    inside, _ = people
    ex, report = ex_boss_report
    record = JobRecord.objects.get(employee=report)
    limited = _user_in(roles.HR, "hr_correct_leaver", limit=[north.pk])
    choices = JobCorrectionForm(user=limited, instance=record).fields["manager"].queryset  # type: ignore[attr-defined]
    pks = set(choices.values_list("pk", flat=True))
    assert {inside.pk, ex.pk} <= pks
    assert not {gone.pk for gone in leavers} & pks


def test_error_on_a_field_the_page_did_not_post_is_named_in_the_form_wide_line() -> None:
    # A field the Ажил tab does not post (completed from the stored value) has no box on the page: its error is
    # copied, with the field's label, to the form-wide error line so the save is never refused silently.
    from django import forms
    from django.http import QueryDict

    class Two(forms.Form):
        shown = forms.CharField(label="Харагдах")
        hidden = forms.CharField(label="Регистрийн дугаар")

    form = Two({"shown": "", "hidden": ""})
    assert not form.is_valid()
    page_writes._surface_hidden_errors(form, QueryDict("shown="))  # type: ignore[arg-type]

    line = form.non_field_errors()
    assert any(e.startswith("Регистрийн дугаар: ") for e in line)
    assert not any(e.startswith("Харагдах: ") for e in line)  # a posted field keeps its own box only
