# ruff: noqa: F811  (the reused fixtures are imported, then named as test arguments)
from dataclasses import replace
from datetime import date, timedelta

import pytest
from accounts import modules
from accounts.models import AccessScope, User
from checklists.models import Checklist, ChecklistKind, ChecklistState, ChecklistTask
from django.contrib.auth.models import Permission
from django.utils import timezone
from macs.models import Branch, LeaveTypeRow, LegalHoliday
from recruitment.models import Vacancy, VacancyStatus

from employees import access, today
from employees.listing import Row, employee_rows
from employees.models import Employee

from .test_today import (  # noqa: F401
    TODAY,
    _record,
    _second_employee,
    _user,
    annual,
    frozen_today,
    leave_actor,
)

pytestmark = pytest.mark.django_db


def _rows() -> list[Row]:
    return employee_rows(Employee.objects.all(), TODAY)


def _nobody() -> User:
    return User.objects.create_user("nobody", password="x-long-pass-123")  # noqa: S106


def test_away_strip_counts_distinct_people_per_working_day(
    hired: Employee, annual: LeaveTypeRow, leave_actor: User, actor: User, job_values: dict[str, object]
) -> None:
    second = _second_employee(actor, job_values)
    _record(hired, annual, date(2026, 10, 14), date(2026, 10, 16), leave_actor)
    _record(second, annual, date(2026, 10, 15), date(2026, 10, 15), leave_actor)
    user = _user("HR", "strip1")
    strip = today.away_strip(user, _rows(), TODAY)
    assert strip.counts[:4] == [1, 2, 1, None]
    assert len(strip.days) == today.WINDOW_DAYS
    assert strip.days[0].is_today
    assert strip.show_leave


def test_away_strip_without_the_leave_right_is_all_none_and_hidden(hired: Employee) -> None:
    strip = today.away_strip(_nobody(), _rows(), TODAY)
    assert strip.counts == [None] * today.WINDOW_DAYS
    assert strip.today_split == []
    assert not strip.show_leave


def test_today_split_groups_by_leave_type_name(
    hired: Employee,
    annual: LeaveTypeRow,
    leave_actor: User,
    actor: User,
    job_values: dict[str, object],
) -> None:
    second = _second_employee(actor, job_values)
    _record(hired, annual, date(2026, 10, 14), date(2026, 10, 16), leave_actor)
    _record(second, annual, date(2026, 10, 14), date(2026, 10, 14), leave_actor)
    strip = today.away_strip(_user("HR", "strip2"), _rows(), TODAY)
    assert strip.today_split == [(annual.name, 2)]


def test_away_on_day_returns_only_people_covered_that_day(
    hired: Employee, annual: LeaveTypeRow, leave_actor: User
) -> None:
    _record(hired, annual, date(2026, 10, 15), date(2026, 10, 16), leave_actor)
    user = _user("HR", "strip3")
    assert today.away_on_day(user, _rows(), TODAY) == []
    found = today.away_on_day(user, _rows(), date(2026, 10, 16))
    assert [(a.row.employee.pk, a.until) for a in found] == [(hired.pk, date(2026, 10, 16))]
    assert today.away_on_day(user, _rows(), date(2026, 10, 17)) == []


def test_upcoming_counts_has_both_keys_when_empty() -> None:
    assert today.upcoming_counts([]) == {"birthday": 0, "anniversary": 0}


def test_upcoming_counts_counts_each_kind(hired: Employee) -> None:
    hired.birth_date = date(1990, 10, 20)
    hired.first_hire_date = date(2023, 10, 31)
    hired.save()
    found = today.upcoming(_user("HR", "strip4"), _rows(), TODAY)
    assert today.upcoming_counts(found) == {"birthday": 1, "anniversary": 1}


def _employee_viewer_without_leave_right() -> User:
    """Sees every employee (macs.view_employees) but has no leave.view_leave."""
    user = User.objects.create_user("no_leave", password="x-long-pass-123")  # noqa: S106
    user.user_permissions.add(Permission.objects.get(codename="view_employees"))
    return User.objects.get(pk=user.pk)


def test_today_split_is_empty_when_today_is_an_off_day(
    hired: Employee, annual: LeaveTypeRow, leave_actor: User
) -> None:
    saturday = date(2026, 10, 17)
    _record(hired, annual, date(2026, 10, 16), date(2026, 10, 19), leave_actor)
    strip = today.away_strip(_user("HR", "strip_off"), employee_rows(Employee.objects.all(), saturday), saturday)
    assert strip.counts[0] is None
    assert strip.today_split == []


def test_new_hires_window(hired: Employee, actor: User, job_values: dict[str, object]) -> None:
    old = _second_employee(actor, job_values)
    Employee.objects.filter(pk=hired.pk).update(first_hire_date=TODAY - timedelta(days=10))
    Employee.objects.filter(pk=old.pk).update(first_hire_date=TODAY - timedelta(days=40))
    found = today.new_hires(_rows(), TODAY)
    assert [r.employee.pk for r in found] == [hired.pk]
    assert today.new_hires([replace(r, state="left") for r in _rows()], TODAY) == []


def test_holidays_ahead_window(frozen_today: date) -> None:
    LegalHoliday.objects.create(
        name="Тестийн баяр", start_date=date(2026, 10, 20), end_date=date(2026, 10, 20), hdays=1
    )
    LegalHoliday.objects.create(
        name="Хоцрогдсон баяр", start_date=date(2026, 12, 25), end_date=date(2026, 12, 25), hdays=1
    )
    assert today.holidays_ahead(TODAY) == [(date(2026, 10, 20), "Тестийн баяр")]


def test_holidays_ahead_year_boundary(frozen_today: date) -> None:
    LegalHoliday.objects.create(name="Шинэ жил", start_date=date(2027, 1, 1), end_date=date(2027, 1, 1), hdays=1)
    assert today.holidays_ahead(date(2026, 12, 20)) == [(date(2027, 1, 1), "Шинэ жил")]


def test_holidays_none_configured(frozen_today: date) -> None:
    assert today.holidays_ahead(TODAY) == []


def _vacancy(job_values: dict[str, object], status: str) -> None:
    Vacancy.objects.create(
        title="Нягтлан",
        position=job_values["position"],
        department=job_values["department"],
        headcount=1,
        status=status,
    )


def test_open_vacancies_none_without_right() -> None:
    assert today.open_vacancies(_user("Accountant", "vac_none")) is None


def test_open_vacancies_counts_open_only(job_values: dict[str, object]) -> None:
    _vacancy(job_values, VacancyStatus.OPEN)
    _vacancy(job_values, VacancyStatus.OPEN)
    _vacancy(job_values, VacancyStatus.CLOSED)
    assert today.open_vacancies(_user("HR", "vac1")) == 2


def test_checklist_summary_none_without_right() -> None:
    assert today.checklist_summary(_user("HR", "ck_none"), _rows(), TODAY) is None


def test_checklist_summary_counts_open_lists_and_overdue_tasks(
    hired: Employee, actor: User, job_values: dict[str, object]
) -> None:
    second = _second_employee(actor, job_values)
    open_one = Checklist.objects.create(
        employee=hired, kind=ChecklistKind.OFFBOARDING, template_name="Загвар", anchor_day=TODAY
    )
    Checklist.objects.create(employee=second, kind=ChecklistKind.OFFBOARDING, template_name="Загвар", anchor_day=TODAY)
    cancelled = Checklist.objects.create(
        employee=hired,
        kind=ChecklistKind.ONBOARDING,
        template_name="Загвар",
        anchor_day=TODAY,
        state=ChecklistState.CANCELLED,
    )
    ChecklistTask.objects.create(checklist=open_one, title="Хоцорсон", due_on=TODAY - timedelta(days=2))
    ChecklistTask.objects.create(checklist=open_one, title="Цаашдаа", due_on=TODAY + timedelta(days=2))
    ChecklistTask.objects.create(
        checklist=open_one, title="Хийгдсэн", due_on=TODAY - timedelta(days=3), done_at=timezone.now()
    )
    ChecklistTask.objects.create(checklist=cancelled, title="Цуцлагдсан", due_on=TODAY - timedelta(days=2))
    assert today.checklist_summary(_user("Admin", "ck1"), _rows(), TODAY) == (2, 1)


def test_checklist_summary_counts_only_people_the_viewer_sees(
    hired: Employee, actor: User, job_values: dict[str, object]
) -> None:
    second = _second_employee(actor, job_values)
    north, south = Branch.objects.create(name="Хойд"), Branch.objects.create(name="Өмнөд")
    Employee.objects.filter(pk=hired.pk).update(branch_id=north.pk)
    Employee.objects.filter(pk=second.pk).update(branch_id=south.pk)
    for person in (hired, second):
        checklist = Checklist.objects.create(
            employee=person, kind=ChecklistKind.OFFBOARDING, template_name="Загвар", anchor_day=TODAY
        )
        ChecklistTask.objects.create(checklist=checklist, title="Хоцорсон", due_on=TODAY - timedelta(days=1))
    scoped = _user("HR", "ck_scoped")  # the Admin group is never limited by scope, so use HR plus the right
    right = Permission.objects.get(content_type__app_label="checklists", codename="manage_checklists")
    scoped.user_permissions.add(right)
    AccessScope.objects.update_or_create(user=scoped, defaults={"limited": True, "branch_ids": [north.pk]})
    visible = employee_rows(access.visible_employees(scoped).filter(ext__isnull=False), TODAY)
    assert today.checklist_summary(scoped, visible, TODAY) == (1, 1)
    assert today.checklist_summary(_user("Admin", "ck_all"), _rows(), TODAY) == (2, 2)


def test_checklist_summary_none_when_the_module_is_off(
    monkeypatch: pytest.MonkeyPatch, hired: Employee, job_values: dict[str, object]
) -> None:
    Checklist.objects.create(employee=hired, kind=ChecklistKind.OFFBOARDING, template_name="Загвар", anchor_day=TODAY)
    monkeypatch.setattr(modules, "enabled", lambda key: key != "checklists")
    assert today.checklist_summary(_user("Admin", "ck_off"), _rows(), TODAY) is None
