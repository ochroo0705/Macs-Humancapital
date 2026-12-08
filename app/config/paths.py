"""Addresses of the React screens and the one API path that downloads go through.

Plain functions only: no Django import, so the React side and the Django side
can both build the same address. Every value ends in "/" except login(),
password_change() and the query/fragment helpers, which follow the React router.
"""

from __future__ import annotations

from urllib.parse import urlencode


def home() -> str:
    return "/"


def me() -> str:
    return "/me/"


def employee(pk: int) -> str:
    return f"/employees/{pk}/"


def employees_today() -> str:
    return "/employees/today/"


def employees_list() -> str:
    return "/employees/"


def people_list(department: str = "", state: str = "", group: bool = False) -> str:
    """The people list is the staff-list report. The filters are the ones the old /employees/ address accepted:
    a department id, a state of "upcoming" or "left", and grouping by department."""
    params: list[tuple[str, str]] = []
    if department.isdigit():
        params.append(("department", department))
    if state in ("upcoming", "left"):
        params.append(("state", state))
    if group:
        params.append(("group", "department"))
    return with_query("/reports/staff-list/", params)


def employee_new() -> str:
    return "/employees/new/"


def orders() -> str:
    return "/employees/orders/"


def selfforms() -> str:
    return "/employees/self-forms/"


def selfform(pk: int) -> str:
    return f"/employees/self-forms/{pk}/"


def company() -> str:
    return "/employees/company/"


def slots() -> str:
    return "/employees/slots/"


def leave() -> str:
    return "/leave/"


def leave_requests() -> str:
    return "/leave/requests/"


def leave_calendar() -> str:
    return "/leave/calendar/"


def leave_settings() -> str:
    return "/leave/settings/"


def recruitment() -> str:
    return "/recruitment/"


def reports() -> str:
    return "/reports/"


def report(key: str) -> str:
    return f"/reports/{key}/"


def report_print(key: str) -> str:
    return f"/reports/{key}/print/"


def logs_system() -> str:
    return "/logs/system/"


def logs_employee() -> str:
    return "/logs/"


def workspace() -> str:
    return "/assistant/workspace/"


def saved_list() -> str:
    return "/assistant/saved/"


def lists_index() -> str:
    return "/lists/"


def list_page(slug: str) -> str:
    return f"/lists/{slug}/"


def lists_meaning() -> str:
    return "/lists/meaning/"


def checklists_mine() -> str:
    return "/checklists/mine/"


def checklists_api() -> str:
    """The API base of the checklist actions (tick, untick, cancel, start). The Django checklist partials post to it."""
    return "/api/v1/checklists/"


def me_api() -> str:
    """The API base of the My page actions (the own-request withdrawal). The Django My page posts to it."""
    return "/api/v1/me/"


def apply(token: str) -> str:
    return f"/apply/{token}/"


def admin_home() -> str:
    return "/admin-app/"


def admin_app(slug: str, pk: int | None = None) -> str:
    """A model's React admin screen: its list (/admin-app/<slug>/) or one row's form (/admin-app/<slug>/<pk>/)."""
    if pk is None:
        return f"/admin-app/{slug}/"
    return f"/admin-app/{slug}/{pk}/"


# Documented exceptions: React serves these without the trailing slash that
# Django's reverse() adds ("/login/", "/password/change/").
def login() -> str:
    return "/login"


def password_change() -> str:
    return "/password/change"


def report_excel_api(key: str) -> str:
    return f"/api/v1/reports/{key}/excel"


def report_selection_api(key: str, action: str) -> str:
    """The API address of one selection action (excel, csv, print, copy, checklist) of a report's selected rows."""
    return f"/api/v1/reports/{key}/selected/{action}"


def list_quick_api(slug: str) -> str:
    """The API address that quick-adds one entry to a list (a form dropdown's «+ нэмэх»)."""
    return f"/api/v1/lists/{slug}/quick"


def leave_balances() -> str:
    return "/leave/balances/"


def leave_holidays() -> str:
    return "/leave/holidays/"


def staff_import() -> str:
    return "/employees/import/"


def orders_print() -> str:
    return "/employees/orders/print/"


# The pop-ups a palette row or an assistant answer can open. The address is the home screen with ?popup=<key> and the
# pop-up's parameters; palette_rows.open_target reads it back into the same key and parameters.
def popup(key: str, **params: str) -> str:
    return with_query("/", [("popup", key), *params.items()])


def with_query(path: str, params: dict[str, str] | list[tuple[str, str]]) -> str:
    items = list(params.items()) if isinstance(params, dict) else list(params)
    if not items:
        return path
    return f"{path}?{urlencode(items)}"


def with_fragment(path: str, fragment: str) -> str:
    if not fragment:
        return path
    return f"{path}#{fragment}"
