"""adminpanel.rules: the rights table, pinned by expected answers (plan Task 1). The rules replaced the Django
ModelAdmin classes; these tests state the expected booleans directly, so the table cannot drift unnoticed."""

from typing import Any

import pytest
from accounts import roles
from accounts.models import User
from assistant.models import AssistantSettings, HelpExample, HelpQuestion, SavedTable, VerifiedQuery
from checklists.models import ChecklistTemplate
from django.contrib.auth.models import Group, Permission
from django.db.models import Model
from employees.models import (
    ActivityEntry,
    CompanySettings,
    Department,
    OrderTemplate,
    OrderType,
    Position,
    SalaryRecord,
)
from employees.services import macs_writes
from hr_mcp.models import McpCall, McpToken
from leave.models import AnnualLeaveRule
from macs.models import Employee
from recruitment.models import RecruitmentSettings

from adminpanel import rules

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105


def _user(name: str, group: str | None = None, superuser: bool = False, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=staff, is_active=True)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _perm_user(name: str, app_label: str, codename: str) -> User:
    user = _user(name)
    user.user_permissions.add(Permission.objects.get(content_type__app_label=app_label, codename=codename))
    return User.objects.get(pk=user.pk)


def _answers(model: type[Model], user: User, obj: Any = None) -> dict[str, bool]:
    rule = rules.RULES[model]
    return {action: bool(getattr(rule, action)(user, obj)) for action in ("module", "view", "add", "change", "delete")}


def _super() -> User:
    return _user("rules_t_super", superuser=True)


def _all(
    model: type[Model],
    user: User,
    expected: bool,
    obj: Any = None,
    actions: tuple[str, ...] = ("add", "change", "delete"),
) -> None:
    answers = _answers(model, user, obj)
    assert {action: answers[action] for action in actions} == {action: expected for action in actions}, (
        model._meta.label
    )


def test_every_model_with_rules_is_listed_by_admin_models() -> None:
    assert rules.admin_models() == list(rules.RULES)
    assert rules.rules_for(Permission) is None  # no rules were ever written for it: never allowed


def test_user_delete_refuses_the_last_superuser_only() -> None:
    only = _super()
    assert _answers(User, only, only)["delete"] is False
    assert _answers(User, only, None)["delete"] is True  # no row: the default right decides
    _user("rules_t_second", superuser=True)
    assert _answers(User, only, only)["delete"] is True


def test_help_question_is_read_only_except_view() -> None:
    row = HelpQuestion.objects.create(question="Тест асуулт", outcome="sql")
    _all(HelpQuestion, _super(), False, row)


def test_help_example_and_verified_query_delete_and_add_are_refused() -> None:
    superuser = _super()
    example = HelpExample.objects.create(question="Тест", entry="leave.record", kind="example", active=True)
    assert _answers(HelpExample, superuser, example)["delete"] is False
    assert _answers(HelpExample, superuser, example)["change"] is True
    query = VerifiedQuery.objects.create(question="Тест", sql="SELECT 1")
    answers = _answers(VerifiedQuery, superuser, query)
    assert answers["add"] is False
    assert answers["delete"] is False


def test_saved_table_and_assistant_settings_refuse_add_and_some_writes() -> None:
    superuser = _super()
    table = SavedTable.objects.create(name="Тест хүснэгт", sql="SELECT 1")
    saved = _answers(SavedTable, superuser, table)
    assert saved["add"] is False and saved["change"] is False
    settings_answers = _answers(AssistantSettings, superuser, None)
    assert settings_answers["add"] is False and settings_answers["delete"] is False


def test_checklist_template_needs_manage_checklists_for_every_action() -> None:
    template = ChecklistTemplate.objects.create(name="Тест загвар", kind="onboarding")
    assert all(_answers(ChecklistTemplate, _super(), template).values())
    assert not any(_answers(ChecklistTemplate, _user("rules_t_staff"), template).values())


def test_employee_side_records_are_read_only() -> None:
    superuser = _super()
    for model in (Employee, SalaryRecord, ActivityEntry):
        _all(model, superuser, False)


def test_company_settings_add_only_without_a_row_and_never_delete() -> None:
    superuser = _super()
    row = CompanySettings.get()
    assert _answers(CompanySettings, superuser, row)["add"] is False  # the singleton exists
    assert _answers(CompanySettings, superuser, row)["delete"] is False


def test_order_template_add_and_delete_are_refused() -> None:
    row = OrderTemplate.objects.create(order_type=OrderType.HIRED)
    answers = _answers(OrderTemplate, _super(), row)
    assert answers["add"] is False and answers["delete"] is False


def test_annual_leave_rule_follows_the_leave_settings_right() -> None:
    superuser = _super()
    rule = AnnualLeaveRule.objects.create(
        effective_from="2030-01-01", base_days=15, base_days_minor_or_disabled=20, brackets=[]
    )
    answers = _answers(AnnualLeaveRule, superuser, rule)
    assert answers["module"] is True and answers["view"] is True and answers["change"] is True
    assert answers["add"] is True and answers["delete"] is False
    plain = _user("rules_t_plain")
    assert not any(_answers(AnnualLeaveRule, plain, rule).values())


def test_recruitment_settings_is_a_singleton_for_the_admin_group() -> None:
    admin_group = _user("rules_t_admin", roles.ADMIN)
    row = RecruitmentSettings.get()
    answers = _answers(RecruitmentSettings, admin_group, row)
    assert answers["module"] is True and answers["view"] is True and answers["change"] is True
    assert answers["add"] is False  # the singleton exists
    assert answers["delete"] is False
    assert _answers(RecruitmentSettings, _user("rules_t_hr", roles.HR), row)["view"] is False


def test_mcp_token_and_call_are_superuser_only_and_read_only_otherwise() -> None:
    superuser = _super()
    token_answers = _answers(McpToken, superuser)
    assert token_answers["module"] and token_answers["view"] and token_answers["add"]
    assert token_answers["change"] is False and token_answers["delete"] is False
    call_answers = _answers(McpCall, superuser)
    assert call_answers["module"] and call_answers["view"]
    assert call_answers["add"] is False and call_answers["change"] is False and call_answers["delete"] is False
    admin_group = _user("rules_t_mcp_admin", roles.ADMIN)
    assert not any(_answers(McpToken, admin_group).values())
    assert not any(_answers(McpCall, admin_group).values())


def test_department_in_use_cannot_be_deleted() -> None:
    superuser = _user("rules_dept_super", superuser=True)
    row = macs_writes.save_department("Ашиглагдсан хэлтэс")
    rule = rules.RULES[Department].delete
    assert rule(superuser, row) is True
    Employee.objects.create(given_name="Холбоос", department=row)
    assert rule(superuser, row) is False
    assert rule(superuser, None) is False


def test_position_delete_follows_usage() -> None:
    superuser = _super()
    unused = macs_writes.save_position("Хоосон албан тушаал")
    used = macs_writes.save_position("Ашиглагдсан албан тушаал")
    Employee.objects.create(given_name="Холбоос", position=used)
    assert rules.RULES[Position].delete(superuser, unused) is True
    assert rules.RULES[Position].delete(superuser, used) is False


def test_last_admin_cannot_be_deleted() -> None:
    only = _user("rules_only_admin", superuser=True)
    rule = rules.RULES[User].delete
    assert rule(only, only) is False
    second = _user("rules_second_admin_2", superuser=True)
    assert rule(only, only) is True
    assert rule(second, only) is True


def test_salary_and_activity_rules_are_narrower_than_default() -> None:
    """The default view right is not enough for pay or the activity log: the pay right or the admin role decides."""
    default_only = _perm_user("rules_salary_default_only", "employees", "view_salaryrecord")
    assert _answers(SalaryRecord, default_only)["view"] is False
    entry_default_only = _perm_user("rules_activity_default_only", "employees", "view_activityentry")
    assert _answers(ActivityEntry, entry_default_only)["view"] is False


def test_single_permission_group_users_match_the_default_group_rights() -> None:
    group = Group.objects.create(name="rules_t_group_row")
    change_only = _perm_user("rules_change_only", "auth", "change_group")
    view_only = _perm_user("rules_view_only", "auth", "view_group")
    assert _answers(Group, change_only, group) == {
        "module": True,
        "view": True,
        "add": False,
        "change": True,
        "delete": False,
    }
    assert _answers(Group, view_only, group) == {
        "module": True,
        "view": True,
        "add": False,
        "change": False,
        "delete": False,
    }


def test_welcome_rules_present_only_when_installed() -> None:
    from django.conf import settings

    assert ("welcome" in settings.INSTALLED_APPS) == any(model._meta.app_label == "welcome" for model in rules.RULES)
