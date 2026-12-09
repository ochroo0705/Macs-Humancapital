from datetime import date

import pytest
from accounts.models import User
from django.contrib.auth.models import Group
from employees import attention
from employees.listing import employee_rows
from employees.models import Employee
from macs.models import LeaveTypeRow

from leave.models import LeaveSettings
from leave.services import requests
from leave.services.approvers import Rule, approvers

pytestmark = pytest.mark.django_db
TODAY = date(2026, 10, 30)
PASSWORD = "x-long-pass-123"  # noqa: S105
REMOVED_TEXT = "Чөлөө батлах роль устгагдсан тул тохиргоо өөрчлөгдсөн"


def _in_group(name: str) -> User:
    u = User.objects.create_user(f"u_{name}_{User.objects.count()}", password=PASSWORD)
    u.groups.add(Group.objects.get(name=name))
    return u


def _settings() -> LeaveSettings:
    return LeaveSettings.get()


def _set_step1(group: Group) -> None:
    LeaveSettings.objects.update_or_create(pk=1, defaults={"approval1_group": group, "approval1_manager": False})


def _attention_texts(user: User) -> list[str]:
    return [a.text for a in attention.items(user, employee_rows(Employee.objects.all(), TODAY), TODAY)]


def test_deleting_unrelated_role_sets_no_flag() -> None:
    selected = Group.objects.create(name="Сонгосон")
    other = Group.objects.create(name="Бусад")
    _set_step1(selected)
    other.delete()
    assert _settings().approval_role_removed is False
    assert _settings().approval1_group_id == selected.pk


def test_deleting_selected_role_turns_step_off(sick: LeaveTypeRow, employee: Employee, actor: User) -> None:
    role = Group.objects.create(name="Салбарын HR")
    _set_step1(role)
    req = requests.submit(employee, sick, date(2026, 11, 2), date(2026, 11, 3), "", actor, TODAY)

    role.delete()

    s = _settings()
    assert s.approval_on is False
    assert s.approval_role_removed is True
    assert REMOVED_TEXT in _attention_texts(_in_group("Admin"))
    req.refresh_from_db()
    assert approvers(req, TODAY).rule == Rule.FALLBACK


def test_deleting_selected_step2_role_keeps_step1() -> None:
    first = Group.objects.create(name="Нэг")
    second = Group.objects.create(name="Хоёр")
    LeaveSettings.objects.update_or_create(pk=1, defaults={"approval1_group": first, "approval2_group": second})
    second.delete()
    s = _settings()
    assert s.approval_on is True and s.approval1_group_id == first.pk
    assert s.approval2_group_id is None
    assert s.approval_role_removed is True


def test_attention_item_for_admin_only() -> None:
    role = Group.objects.create(name="Салбар")
    _set_step1(role)
    role.delete()
    assert REMOVED_TEXT in _attention_texts(_in_group("Admin"))
    assert REMOVED_TEXT not in _attention_texts(_in_group("HR"))


