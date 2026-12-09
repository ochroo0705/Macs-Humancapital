"""The admin panel's rights as plain rule tables: one ModelRules per model the Django admin used to register. Each rule
takes the user and the row (or None) and returns a bool. The rules were copied from the former Django ModelAdmin
classes (deleted in Task 5 of the admin removal). No django.contrib.admin import here: the admin site is not needed to
ask who may do what.

Default rule (Django's ModelAdmin defaults): view = the view or change permission, add/change/delete = the matching
model permission, module = any permission in the app. Overrides are named below."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, cast

from accounts.admin_rules import is_last_admin
from accounts.models import User
from accounts.roles import ADMIN
from assistant.models import AssistantSettings, HelpExample, HelpQuestion, SavedTable, VerifiedQuery
from checklists.models import ChecklistTemplate
from django.apps import apps
from django.contrib.auth.models import Group
from django.db.models import Model
from employees.access import can_view_salary
from employees.models import (
    ActivityEntry,
    CompanySettings,
    Department,
    DepartmentExt,
    JobRecord,
    OrderTemplate,
    Position,
    PositionExt,
    SalaryRecord,
)
from hr_mcp.models import McpCall, McpToken
from leave.access import can_manage_settings
from leave.models import AnnualLeaveRule
from lists.usage import usage_count
from macs.models import Employee
from recruitment.models import RecruitmentSettings

Rule = Callable[[User, Model | None], bool]


@dataclass(frozen=True)
class ModelRules:
    """The five rights of one model in the admin panel, one rule per action."""

    module: Rule
    view: Rule
    add: Rule
    change: Rule
    delete: Rule


def _default(model: type[Model]) -> ModelRules:
    """Django's ModelAdmin defaults for `model`, built from its app label and model name."""
    app = model._meta.app_label
    name = model._meta.model_name
    return ModelRules(
        module=_module(app),
        view=_default_view(app, name),
        add=_perm(f"{app}.add_{name}"),
        change=_perm(f"{app}.change_{name}"),
        delete=_perm(f"{app}.delete_{name}"),
    )


def _module(app: str) -> Rule:
    return lambda user, obj: user.has_module_perms(app)


def _perm(codename: str) -> Rule:
    return lambda user, obj: user.has_perm(codename)


def _default_view(app: str, name: str) -> Rule:
    return lambda user, obj: user.has_perm(f"{app}.view_{name}") or user.has_perm(f"{app}.change_{name}")


def _never(user: User, obj: Model | None) -> bool:
    return False


def _superuser(user: User, obj: Model | None) -> bool:
    return bool(user.is_superuser)


def _admin_role(user: User, obj: Model | None) -> bool:
    """Superuser, or a member of the Admin role group (RecruitmentSettings)."""
    return bool(user.is_superuser or user.groups.filter(name=ADMIN).exists())


def _manage_checklists(user: User, obj: Model | None) -> bool:
    """The checklist models have no default permissions: the editor is open to the manage_checklists right only."""
    return user.has_perm("checklists.manage_checklists")


def _leave_settings(user: User, obj: Model | None) -> bool:
    return can_manage_settings(user)


def _user_delete(user: User, obj: Model | None) -> bool:
    """The last super admin cannot be deleted (the delete button is hidden; the delete page answers 403)."""
    if obj is not None and is_last_admin(cast(User, obj)):
        return False
    return user.has_perm("accounts.delete_user")


def _reference_delete(model: type[Model], ext_model: type[Model]) -> Rule:
    """A department or position: deletable only when the model permission allows it and no row still points at it."""
    default_delete = _default(model).delete
    table = ext_model._meta.db_table

    def rule(user: User, obj: Model | None) -> bool:
        if obj is None or not default_delete(user, obj):
            return False
        row: Any = obj
        return usage_count(type(row), row.pk, exclude_tables=[table]) == 0

    return rule


def _company_add(user: User, obj: Model | None) -> bool:
    """Company settings are one row: a second cannot be added."""
    return not CompanySettings.objects.exists() and _default(CompanySettings).add(user, obj)


def _recruitment_add(user: User, obj: Model | None) -> bool:
    return _admin_role(user, obj) and not RecruitmentSettings.objects.exists()


def _checklist_rules() -> ModelRules:
    return ModelRules(
        module=_manage_checklists,
        view=_manage_checklists,
        add=_manage_checklists,
        change=_manage_checklists,
        delete=_manage_checklists,
    )


def _pay_right(user: User, obj: Model | None) -> bool:
    """The app's pay right (macs.view_salary, employees.access.can_view_salary). The default Django view permission of
    SalaryRecord is not enough on its own."""
    return can_view_salary(user)


def _and(first: Rule, second: Rule) -> Rule:
    return lambda user, obj: first(user, obj) and second(user, obj)


def _narrowed(rules: ModelRules, gate: Rule) -> ModelRules:
    """Read-only rules with module and view narrowed further: `gate` is AND-ed onto the default module and view rules.
    Narrower than the ModelAdmin on purpose; test_rules_equivalence checks that these rules are never more open."""
    return replace(rules, module=_and(rules.module, gate), view=_and(rules.view, gate))


def _read_only(model: type[Model]) -> ModelRules:
    """A record written only by services: may be viewed, never added, changed or deleted here."""
    return replace(_default(model), add=_never, change=_never, delete=_never)


def _rules_by_model() -> dict[type[Model], ModelRules]:
    table: dict[type[Model], ModelRules] = {
        User: replace(_default(User), delete=_user_delete),
        Group: _default(Group),
        HelpQuestion: _read_only(HelpQuestion),
        HelpExample: replace(_default(HelpExample), delete=_never),
        VerifiedQuery: replace(_default(VerifiedQuery), add=_never, delete=_never),
        SavedTable: replace(_default(SavedTable), add=_never, change=_never),
        AssistantSettings: replace(_default(AssistantSettings), add=_never, delete=_never),
        ChecklistTemplate: _checklist_rules(),
        Department: replace(_default(Department), delete=_reference_delete(Department, DepartmentExt)),
        Position: replace(_default(Position), delete=_reference_delete(Position, PositionExt)),
        Employee: _read_only(Employee),
        JobRecord: _read_only(JobRecord),
        SalaryRecord: _narrowed(_read_only(SalaryRecord), _pay_right),
        ActivityEntry: _narrowed(_read_only(ActivityEntry), _admin_role),
        CompanySettings: replace(_default(CompanySettings), add=_company_add, delete=_never),
        OrderTemplate: replace(_default(OrderTemplate), add=_never, delete=_never),
        AnnualLeaveRule: ModelRules(
            module=_leave_settings,
            view=_leave_settings,
            add=_leave_settings,
            change=_leave_settings,
            delete=_never,
        ),
        RecruitmentSettings: ModelRules(
            module=_admin_role,
            view=_admin_role,
            add=_recruitment_add,
            change=_admin_role,
            delete=_never,
        ),
        McpToken: ModelRules(module=_superuser, view=_superuser, add=_superuser, change=_never, delete=_never),
        McpCall: ModelRules(module=_superuser, view=_superuser, add=_never, change=_never, delete=_never),
    }
    if apps.is_installed("welcome"):
        from welcome.models import DemoRequest

        table[DemoRequest] = replace(_default(DemoRequest), add=_never, change=_never)
    return table


RULES: dict[type[Model], ModelRules] = _rules_by_model()


def rules_for(model: type[Model]) -> ModelRules | None:
    """The rules for `model`, or None when the admin panel has none (such a model is never allowed)."""
    return RULES.get(model)


def admin_models() -> list[type[Model]]:
    """Every model the admin panel covers: the keys of RULES."""
    return list(RULES)
