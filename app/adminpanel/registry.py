"""The admin panel's list of models: which models the generic admin shell shows, under which Mongolian labels and in
which groups, and which fields it lists and edits. Rights are not stored here: adminpanel.rights reads each model's
rule in adminpanel/rules.py."""

from dataclasses import dataclass
from typing import Literal

from accounts.models import User
from assistant.models import AssistantSettings, HelpExample, HelpQuestion, SavedTable, VerifiedQuery
from checklists.models import ChecklistTemplate
from django.conf import settings
from django.contrib.auth.models import Group
from django.db.models import Model
from employees.models import (
    ActivityEntry,
    CompanySettings,
    Department,
    JobRecord,
    OrderTemplate,
    Position,
    SalaryRecord,
)
from hr_mcp.models import McpCall, McpToken
from leave.models import AnnualLeaveRule
from macs.models import Employee
from recruitment.models import RecruitmentSettings


@dataclass(frozen=True)
class AdminSpec:
    """One model shown in the admin panel. `fields` are the form fields in order, `columns` the list columns (model
    field names), `singleton` a model with one row (pk=1) that is edited, never listed for many rows."""

    slug: str
    model: type[Model]
    label: str
    group: str
    fields: tuple[str, ...]
    columns: tuple[str, ...]
    search: tuple[str, ...] = ()
    ordering: tuple[str, ...] = ()
    singleton: bool = False
    # Model fields never read from the database by the list or the form (the Django admin deferred them too). A path
    # through a foreign key is allowed ("employee__loginpass"): the related row is selected, its field is deferred.
    defer: tuple[str, ...] = ()
    # The lookup path from the model to the employee it belongs to ("pk" for the employee itself, "employee" for a
    # record about one). The list and the form show only the rows whose employee the user may see (employees.access
    # visible_employees). "" means no person scope.
    employee_scope: str = ""


# The order of the tile groups on the admin home (2026-12-03). Before, the groups were sorted by letter, which put
# «Бүтэц» before «Тохиргоо» for no reason. By task: people and roles first, then settings, then the assistant, then
# the templates and the structure lists; any other group (the Django-only apps, «Хүсэлт») follows by letter.
GROUP_ORDER: tuple[str, ...] = (
    "Хэрэглэгч ба эрх",
    "Тохиргоо",
    "Туслах ба AI холболт",
    "Загвар",
    "Бүтэц",
    "Ажилтны өгөгдөл",
)

# Screens that still open in the Django admin are grouped by their app's name, which says nothing to an admin
# («MACS өгөгдөл», «Ажилтан»). They are put in one group by what they hold.
APP_NAME_GROUP: dict[str, str] = {"MACS өгөгдөл": "Ажилтны өгөгдөл", "Ажилтан": "Ажилтны өгөгдөл"}


def group_rank(label: str) -> tuple[int, str]:
    """Sort key of a tile group: the listed groups in GROUP_ORDER, then the rest by letter."""
    return (GROUP_ORDER.index(label), "") if label in GROUP_ORDER else (len(GROUP_ORDER), label)


SPECS: dict[str, AdminSpec] = {
    "recruitment-settings": AdminSpec(
        slug="recruitment-settings",
        model=RecruitmentSettings,
        label="Ажилд авах тохиргоо",
        group="Тохиргоо",
        fields=("retention_months",),
        columns=("retention_months",),
        singleton=True,
    ),
    "annual-leave-rule": AdminSpec(
        slug="annual-leave-rule",
        model=AnnualLeaveRule,
        label="Ээлжийн амралтын хуулийн тохиргоо",
        group="Тохиргоо",
        fields=(
            "effective_from",
            "base_days",
            "base_days_minor_or_disabled",
            "brackets",
            "min_continuous_part",
            "eligibility_months",
        ),
        columns=("effective_from", "base_days", "min_continuous_part", "eligibility_months"),
        ordering=("-effective_from",),
    ),
    # Read-only: the four models below are written only by services (rules.py gives them no add, change or delete).
    # The employee's login password (loginpass) is never listed, searched or shown in a form.
    "employees": AdminSpec(
        slug="employees",
        model=Employee,
        label="Ажилтан (MACS)",
        group="Ажилтны өгөгдөл",
        fields=("code", "family_name", "given_name", "register_no", "branch", "department", "position", "status"),
        columns=("register_no", "family_name", "given_name", "branch", "department"),
        search=("family_name", "given_name", "register_no"),
        defer=("loginpass",),
        employee_scope="pk",
    ),
    "job-records": AdminSpec(
        slug="job-records",
        model=JobRecord,
        label="Ажлын түүх",
        group="Ажилтны өгөгдөл",
        fields=("employee", "position", "department", "start_date", "end_date", "status", "note"),
        columns=("employee", "position", "department", "start_date", "end_date"),
        ordering=("-start_date", "-pk"),
        defer=("employee__loginpass",),
        employee_scope="employee",
    ),
    "salary-records": AdminSpec(
        slug="salary-records",
        model=SalaryRecord,
        label="Цалингийн түүх",
        group="Ажилтны өгөгдөл",
        fields=("employee", "base_salary", "start_date", "end_date", "change_type", "note"),
        columns=("employee", "base_salary", "start_date", "end_date"),
        ordering=("-start_date", "-pk"),
        defer=("employee__loginpass",),
        employee_scope="employee",
    ),
    "activity-log": AdminSpec(
        slug="activity-log",
        model=ActivityEntry,
        label="Үйл ажиллагааны аудит",
        group="Ажилтны өгөгдөл",
        fields=("at", "by", "kind", "employee", "message", "order"),
        columns=("at", "by", "kind", "employee"),
        ordering=("-at", "-pk"),
        defer=("employee__loginpass",),
        employee_scope="employee",
    ),
}


@dataclass(frozen=True)
class ActionSpec:
    """A bulk action on a review list. `permission` is the right the Django action declares ("change" or "view"; the
    MCP revoke declares none, so it takes the changelist's view right). `confirm` is the question asked first, "" for
    none."""

    name: str
    label: str
    permission: Literal["view", "change"]
    confirm: str = ""


ACTIONS: dict[str, ActionSpec] = {
    "activate": ActionSpec("activate", "Идэвхжүүлэх", "change"),
    "deactivate": ActionSpec("deactivate", "Идэвхгүй болгох", "change"),
    "export": ActionSpec("export", "Экспортлох", "view"),
    "approve": ActionSpec("approve", "Зөвшөөрөх", "change"),
    "reject": ActionSpec("reject", "Татгалзах", "change", "Сонгосон асуултуудыг татгалзах уу?"),
    "revoke": ActionSpec(
        "revoke",
        "Цуцлах",
        "view",
        "Сонгосон токенуудыг цуцлах уу? Цуцалсан токеныг буцааж идэвхжүүлэх боломжгүй.",
    ),
}


@dataclass(frozen=True)
class ReviewSpec:
    """One review list (the assistant's questions and corrections, the MCP screens). Columns, filters, search and
    ordering are copied from the Django list classes as names. `columns` are model field names or the computed names
    read by adminpanel.review. `filters` are model field names (a choice, a boolean, or a text field whose values come
    from the rows) or the computed `state`. `actions` name entries of ACTIONS. `row_link` is the slug of the screen a
    row opens (None for a read-only row). `can_add_slug` is the slug whose add form the list links to (None for none).
    """

    slug: str
    model: type[Model]
    label: str
    group: str
    columns: tuple[str, ...]
    filters: tuple[str, ...] = ()
    search: tuple[str, ...] = ()
    ordering: tuple[str, ...] = ()
    actions: tuple[str, ...] = ()
    row_link: str | None = None
    can_add_slug: str | None = None


REVIEW: dict[str, ReviewSpec] = {
    "help-questions": ReviewSpec(
        slug="help-questions",
        model=HelpQuestion,
        label="Туслахын асуултууд",
        group="Туслах ба AI холболт",
        columns=(
            "asked_at",
            "user",
            "question",
            "name_flag",
            "outcome",
            "error",
            "entry",
            "tool",
            "not_applied",
            "corrected",
            "duration_ms",
            "tokens_in",
            "tokens_out",
            "sql_rows",
            "salary_flag",
        ),
        filters=("outcome", "tool", "entry"),
        search=("question", "query"),
        ordering=("-asked_at",),
        can_add_slug="help-examples",
    ),
    "help-examples": ReviewSpec(
        slug="help-examples",
        model=HelpExample,
        label="Туслахын сургалтын жишээ",
        group="Туслах ба AI холболт",
        columns=("question", "entry_title", "kind", "active", "usage", "created_by", "created_at", "source"),
        filters=("kind", "active", "entry"),
        search=("question",),
        actions=("activate", "deactivate", "export"),
        row_link="help-examples",
        can_add_slug="help-examples",
    ),
    "verified-queries": ReviewSpec(
        slug="verified-queries",
        model=VerifiedQuery,
        label="Баталгаажуулсан асуултууд",
        group="Туслах ба AI холболт",
        columns=("created_at", "question", "status", "views", "proposed_by", "reviewed_by", "reviewed_at"),
        filters=("status",),
        search=("question",),
        actions=("approve", "reject"),
        row_link="verified-queries",
    ),
    "saved-tables": ReviewSpec(
        slug="saved-tables",
        model=SavedTable,
        label="Хадгалсан хүснэгтүүд",
        group="Туслах ба AI холболт",
        columns=("name", "visibility", "author", "updated_at"),
        filters=("visibility",),
        search=("name",),
    ),
    "mcp-tokens": ReviewSpec(
        slug="mcp-tokens",
        model=McpToken,
        label="AI холболтын токенууд",
        group="Туслах ба AI холболт",
        columns=("name", "user", "prefix", "created_at", "last_used_at", "revoked_at"),
        filters=("state",),
        search=("name", "prefix"),
        actions=("revoke",),
        can_add_slug="mcp-tokens",
    ),
    "mcp-calls": ReviewSpec(
        slug="mcp-calls",
        model=McpCall,
        label="AI холболтын дуудлагын түүх",
        group="Туслах ба AI холболт",
        columns=("at", "token", "tool", "ok", "reason", "row_count", "duration_ms"),
        filters=("ok", "tool"),
        ordering=("-at",),
    ),
}


@dataclass(frozen=True)
class BespokeSpec:
    """A model with its own React screen (not the generic AdminSpec form). The screen lives at /admin-app/<slug>/ and
    /admin-app/<slug>/<pk>/; its rights still come from the model's rule in adminpanel/rules.py
    (through adminpanel.rights). `singleton` is a
    model with one row: its screen is /admin-app/<slug>/ alone, and its home tile shows no count."""

    slug: str
    model: type[Model]
    label: str
    group: str
    singleton: bool = False


BESPOKE: dict[str, BespokeSpec] = {
    "users": BespokeSpec(
        slug="users",
        model=User,
        label="Хэрэглэгчид",
        group="Хэрэглэгч ба эрх",
    ),
    "roles": BespokeSpec(
        slug="roles",
        model=Group,
        label="Эрхийн бүлгүүд",
        group="Хэрэглэгч ба эрх",
    ),
    "company": BespokeSpec(
        slug="company",
        model=CompanySettings,
        label="Байгууллагын тохиргоо",
        group="Тохиргоо",
        singleton=True,
    ),
    # The same slug as the REVIEW list above: the list is the review list, the form is this screen.
    "help-examples": BespokeSpec(
        slug="help-examples",
        model=HelpExample,
        label="Туслахын сургалтын жишээ",
        group="Туслах ба AI холболт",
    ),
    "assistant-settings": BespokeSpec(
        slug="assistant-settings",
        model=AssistantSettings,
        label="Туслахын тохиргоо",
        group="Тохиргоо",
        singleton=True,
    ),
    "checklist-templates": BespokeSpec(
        slug="checklist-templates",
        model=ChecklistTemplate,
        label=str(ChecklistTemplate._meta.verbose_name_plural),
        group="Загвар",
    ),
    # The Django tile sat under the employees app's name («Ажилтан»); the screen is its own React page now.
    "order-templates": BespokeSpec(
        slug="order-templates",
        model=OrderTemplate,
        label=str(OrderTemplate._meta.verbose_name_plural),
        group="Загвар",
    ),
    # Production list tables with an HR active flag; the Django admin tiles for them sat under the macs app's name.
    "departments": BespokeSpec(
        slug="departments",
        model=Department,
        label=str(Department._meta.verbose_name_plural),
        group="Бүтэц",
    ),
    "positions": BespokeSpec(
        slug="positions",
        model=Position,
        label=str(Position._meta.verbose_name_plural),
        group="Бүтэц",
    ),
}

# The welcome app is installed only with PUBLIC_WELCOME (config/settings.py); importing its models without it fails.
if "welcome" in settings.INSTALLED_APPS:
    from welcome.models import DemoRequest

    SPECS["demo-request"] = AdminSpec(
        slug="demo-request",
        model=DemoRequest,
        label="Демо хүсэлтүүд",
        group="Хүсэлт",
        fields=(
            "name",
            "email",
            "organisation",
            "phone",
            "size_band",
            "note",
            "ip",
            "created_at",
            "mail_status",
            "mail_error",
        ),
        columns=("created_at", "organisation", "name", "email", "phone", "size_band", "mail_status"),
        search=("organisation", "name", "email"),
    )
