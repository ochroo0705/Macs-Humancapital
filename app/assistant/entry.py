"""One help entry: a screen or action of the system the assistant can point to.

`url()` opens the screen. For a person-bound entry (`person_tab` is not None), `person_url(pk)` opens that employee's
page at the right tab.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from accounts.models import User
from config import paths
from django.urls import reverse

# The URL names the catalogue uses that have a config/paths.py twin, each mapped to its builder. A name not listed here
# (the admin pages, the leave pages the React side does not serve yet, password change) still goes through reverse().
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
}


@dataclass(frozen=True)
class HelpEntry:
    key: str
    title: str
    steps: tuple[str, ...]
    url_name: str  # a URL name for URL_BUILDERS or reverse(); "" when `path` holds the address
    modal: bool
    need: Callable[[User, date], bool]
    labels: tuple[str, ...]  # every «…» label quoted in steps/note; the screens must show them
    words: tuple[str, ...] = ()
    examples: tuple[str, ...] = ()
    note: str = ""
    learned: tuple[str, ...] = ()  # learned questions for this entry, filled per request; shipped entries keep it empty
    url_args: tuple[str, ...] = ()  # fixed reverse() args, e.g. ("staff-list",) for reports:report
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
            builder = URL_BUILDERS.get(self.url_name)
            url = builder(*self.url_args) if builder else reverse(self.url_name, args=self.url_args)
        return f"{url}?{self.url_query}" if self.url_query else url

    def person_url(self, pk: int) -> str:
        url = paths.employee(pk)
        return url + ("#" + self.person_tab if self.person_tab else "")

    @property
    def person(self) -> bool:
        return self.person_tab is not None
