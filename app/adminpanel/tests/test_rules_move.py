"""accounts.admin_rules: the user and role rules moved out of accounts.admin unchanged. The Django admin
module must hand out the very same objects (identity, not copies), and log_reset writes its activity
entry only for a user who has an employee record."""

import pytest
from accounts import admin, admin_rules
from accounts.models import User
from employees.models import ActivityEntry, ActivityKind, Employee, ensure_ext

pytestmark = pytest.mark.django_db


def test_admin_module_reexports_the_moved_rules() -> None:
    assert admin.is_last_admin is admin_rules.is_last_admin
    assert admin.permission_queryset is admin_rules.permission_queryset
    assert admin.permission_group is admin_rules.permission_group
    assert admin.permission_label is admin_rules.permission_label
    assert admin.LAST_ADMIN_MESSAGE is admin_rules.LAST_ADMIN_MESSAGE


def test_log_reset_writes_activity_entry() -> None:
    by = User.objects.create_user("rules_by", password="x-long-pass-123")  # noqa: S106
    user = User.objects.create_user("rules_user", password="x-long-pass-123")  # noqa: S106
    employee = Employee.objects.create(family_name="Батын", given_name="Сараа", register_no="УБ99112299")
    ensure_ext(employee).user = user
    employee.ext.save(update_fields=["user"])

    admin_rules.log_reset(user, by)

    entries = ActivityEntry.objects.filter(employee=employee)
    assert entries.count() == 1
    entry = entries.get()
    assert entry.message == "Нууц үг шинэчилсэн"
    assert entry.kind == ActivityKind.CHANGED
    assert entry.by == by


def test_log_reset_without_employee_writes_nothing() -> None:
    by = User.objects.create_user("rules_by2", password="x-long-pass-123")  # noqa: S106
    user = User.objects.create_user("rules_user2", password="x-long-pass-123")  # noqa: S106
    before = ActivityEntry.objects.count()

    admin_rules.log_reset(user, by)

    assert ActivityEntry.objects.count() == before
