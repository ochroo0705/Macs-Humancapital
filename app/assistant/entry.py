"""One help entry: a screen or action of the system the assistant can point to.

`url()` opens the screen. For a person-bound entry (`person_tab` is not None), `person_url(pk)` opens that employee's
page at the right tab.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from accounts.models import User
from config import paths

# The URL names the catalogue uses, each mapped to its config/paths.py builder (a pop-up is a paths.popup address).
URL_BUILDERS: dict[str, Callable[..., str]] = {
    "employees:detail": paths.employee,
    "employees:today": paths.employees_today,
    "employees:list": paths.people_list,
    "employees:add": paths.employee_new,
    "employees:orders": paths.orders,
    "employees:selfforms": paths.selfforms,
    "employees:slots": paths.slots,
    "leave:list": paths.leave,
    "leave:requests": paths.leave_requests,
    "leave:calendar": paths.leave_calendar,
    "leave:settings": paths.leave_settings,
    "recruitment:vacancies": paths.recruitment,
    "reports:catalogue": paths.reports,
    "reports:report": paths.report,
    "logs:system": paths.logs_system,
    "logs:employee": paths.logs_employee,
    "lists:index": paths.lists_index,
    "lists:meaning": paths.lists_meaning,
    "checklists:mine": paths.checklists_mine,
    "me": paths.me,
    "leave:add": lambda: paths.popup("leave_add"),
    "leave:request_new": lambda: paths.popup("leave_request"),
    "leave:balances": paths.leave_balances,
    "leave:holidays": paths.leave_holidays,
    "recruitment:vacancy_add": lambda: paths.popup("vacancy_add"),
    "employees:import": paths.staff_import,
    "password_change": paths.password_change,
}


@dataclass(frozen=True)
class HelpEntry:
    key: str
    title: str
    steps: tuple[str, ...]
    url_name: str  # a key of URL_BUILDERS; "" when `path` holds the address
    modal: bool
    need: Callable[[User, date], bool]
    labels: tuple[str, ...]  # every «…» label quoted in steps/note; the screens must show them
    words: tuple[str, ...] = ()
    examples: tuple[str, ...] = ()
    note: str = ""
    learned: tuple[str, ...] = ()  # learned questions for this entry, filled per request; shipped entries keep it empty
    url_args: tuple[str, ...] = ()  # fixed builder args, e.g. ("staff-list",) for reports:report
    # None = not person-bound; "" = the employee page; otherwise the #tab of the employee page. Tab ids in
    # app/employees/templates/employees/detail.html: "work" (the default tab, no hash needed for ""),
    # "salary" (tab-salary, shown with can_view_salary), "personal" (tab-personal, shown with can_view_personal).
    person_tab: str | None = None
    url_query: str = ""  # a query string for the address (a saved report view), without the "?"
    # A ready address from config/paths.py (the React admin screens, /admin-app/...). Used instead of url_name when set.
    path: str = ""

    def url(self) -> str:
        if self.path:
            url = self.path
        else:
            url = URL_BUILDERS[self.url_name](*self.url_args)
        return f"{url}?{self.url_query}" if self.url_query else url

    def person_url(self, pk: int) -> str:
        url = paths.employee(pk)
        return url + ("#" + self.person_tab if self.person_tab else "")

    @property
    def person(self) -> bool:
        return self.person_tab is not None
