import ast
from pathlib import Path

import pytest
from django.urls import reverse

from config import paths

PATHS_FILE = Path(__file__).with_name("paths.py")

# (React path from paths.*, Django reverse() result) for every builder that has a Django twin.
EQUIVALENT = [
    (paths.home(), reverse("home")),
    (paths.me(), reverse("me")),
    (paths.employee(7), reverse("employees:detail", args=[7])),
    (paths.employees_today(), reverse("employees:today")),
    (paths.employee_new(), reverse("employees:add")),
    (paths.orders(), reverse("employees:orders")),
    (paths.selfforms(), reverse("employees:selfforms")),
    (paths.selfform(9), reverse("employees:selfform_show", args=[9])),
    (paths.company(), reverse("employees:company")),
    (paths.slots(), reverse("employees:slots")),
    (paths.leave(), reverse("leave:list")),
    (paths.leave_requests(), reverse("leave:requests")),
    (paths.leave_calendar(), reverse("leave:calendar")),
    (paths.leave_settings(), reverse("leave:settings")),
    (paths.recruitment(), reverse("recruitment:vacancies")),
    (paths.reports(), reverse("reports:catalogue")),
    (paths.report("staff-list"), reverse("reports:report", args=["staff-list"])),
    (paths.report_print("staff-list"), reverse("reports:print", args=["staff-list"])),
    (paths.logs_system(), reverse("logs:system")),
    (paths.logs_employee(), reverse("logs:employee")),
    (paths.workspace(), reverse("assistant:workspace")),
    (paths.saved_list(), reverse("assistant:saved_list")),
    (paths.lists_index(), reverse("lists:index")),
    (paths.list_page("bank"), reverse("lists:list", args=["bank"])),
    (paths.lists_meaning(), reverse("lists:meaning")),
    (paths.checklists_mine(), reverse("checklists:mine")),
    (paths.apply("abc123"), reverse("apply:form", args=["abc123"])),
]


@pytest.mark.parametrize(("react_path", "django_path"), EQUIVALENT)
def test_builder_matches_reverse(react_path: str, django_path: str) -> None:
    assert react_path == django_path


def test_login_is_documented_exception() -> None:
    # React serves /login; Django's reverse() gives /login/.
    assert paths.login() == "/login"
    assert reverse("login") == "/login/"


def test_employees_list_is_documented_exception() -> None:
    # The people list is the staff-list report: /employees/ is only a Django redirect there, and the React app serves
    # the same redirect (App.tsx PeopleListRedirect). The link builder points straight at the report.
    assert paths.people_list() == "/reports/staff-list/"
    assert paths.people_list(department="7", state="left", group=True) == (
        "/reports/staff-list/?department=7&state=left&group=department"
    )
    assert reverse("employees:list") == "/employees/"


def test_password_change_is_documented_exception() -> None:
    # React serves /password/change without a trailing slash.
    assert paths.password_change() == "/password/change"
    assert reverse("password_change") == "/password/change/"


def test_report_excel_api_has_no_django_twin() -> None:
    assert paths.report_excel_api("staff-list") == "/api/v1/reports/staff-list/excel"


def test_admin_app_list_and_row_addresses() -> None:
    assert paths.admin_app("users") == "/admin-app/users/"
    assert paths.admin_app("order-templates", 5) == "/admin-app/order-templates/5/"
    assert paths.admin_app("company", None) == "/admin-app/company/"


def test_admin_home_is_the_admin_index() -> None:
    assert paths.admin_home() == "/admin-app/"


def test_builders_without_query_have_no_question_mark_or_hash() -> None:
    samples = [
        paths.home(),
        paths.me(),
        paths.employee(1),
        paths.employees_today(),
        paths.employees_list(),
        paths.employee_new(),
        paths.orders(),
        paths.selfforms(),
        paths.selfform(1),
        paths.company(),
        paths.slots(),
        paths.leave(),
        paths.leave_requests(),
        paths.leave_calendar(),
        paths.leave_settings(),
        paths.recruitment(),
        paths.reports(),
        paths.report("k"),
        paths.report_print("k"),
        paths.logs_system(),
        paths.logs_employee(),
        paths.workspace(),
        paths.saved_list(),
        paths.lists_index(),
        paths.list_page("s"),
        paths.lists_meaning(),
        paths.checklists_mine(),
        paths.apply("t"),
        paths.login(),
        paths.password_change(),
        paths.report_excel_api("k"),
        paths.admin_home(),
        paths.admin_app("k"),
        paths.admin_app("k", 1),
    ]
    for value in samples:
        assert "?" not in value and "#" not in value, value


def test_with_query_encodes_spaces_as_plus() -> None:
    assert paths.with_query("/x/", {"a": "1 2"}) == "/x/?a=1+2"


def test_with_query_list_keeps_order_and_repeats() -> None:
    assert paths.with_query("/x/", [("b", "2"), ("a", "1"), ("b", "3")]) == "/x/?b=2&a=1&b=3"


@pytest.mark.parametrize("params", [{}, []])
def test_with_query_empty_params_returns_path(params: object) -> None:
    assert paths.with_query("/x/", params) == "/x/"  # type: ignore[arg-type]


def test_with_fragment_appends_hash() -> None:
    assert paths.with_fragment("/x/", "top") == "/x/#top"


def test_with_fragment_empty_returns_path() -> None:
    assert paths.with_fragment("/x/", "") == "/x/"


def test_with_query_and_fragment_combine() -> None:
    assert paths.with_fragment(paths.with_query("/x/", {"a": "1"}), "top") == "/x/?a=1#top"


def test_paths_module_imports_only_urllib() -> None:
    tree = ast.parse(PATHS_FILE.read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            roots.add((node.module or "").split(".")[0])
    roots.discard("__future__")  # compiler directive, not a dependency
    assert "django" not in roots
    assert roots == {"urllib"}


def test_people_list_is_the_staff_list_report_with_the_old_filters():
    assert paths.people_list() == "/reports/staff-list/"
    assert paths.people_list(department="7") == "/reports/staff-list/?department=7"
    assert paths.people_list(department="x", state="bogus") == "/reports/staff-list/"
    assert paths.people_list(state="left", group=True) == "/reports/staff-list/?state=left&group=department"
    assert paths.people_list(department="3", state="upcoming") == "/reports/staff-list/?department=3&state=upcoming"
