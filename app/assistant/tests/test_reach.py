"""Reach checks: the role lists match the real users, every entry opens, and every label is on a screen."""

from collections.abc import Callable
from datetime import date, timedelta

import pytest
from accounts.models import User
from checklists.models import ChecklistKind, ChecklistTemplate
from checklists.services import lifecycle
from django.contrib.auth.models import Permission
from django.test import Client
from django.utils import timezone
from employees.models import (
    CompanySettings,
    Employee,
    Event,
    EventType,
    HrOrder,
    JobRecord,
    SalaryRecord,
)
from employees.services import orders, personal_writes
from leave.models import LeaveSettings
from macs.models import FamilyRelation

from assistant.entries import ENTRIES, ENTRY_BY_KEY, allowed_entries
from assistant.evalset import ROLE_ENTRIES, ROLES
from assistant.tests.conftest import PASSWORD, ROLE_SETUP, TODAY
from assistant.tests.helpers import (
    hire_one,
    left,
    on_long_leave,
    on_screen,
    scheduled_salary_change,
    scheduled_transfer,
)

pytestmark = pytest.mark.django_db

PAIRS = [(entry.key, role) for role in ROLES for entry in ENTRIES]


def _skip_unless_offered(key: str, role: str) -> None:
    """The role lists are built from the real rules (ROLE_ENTRIES), so a pair the role is not offered is skipped."""
    if key not in ROLE_ENTRIES[role]:
        pytest.skip(f"{key} is not offered to {role}")


def _skip_react_screen(url: str) -> None:
    """A React screen (/admin-app/..., the Lists pages /lists/..., the logs pages /logs/..., /checklists/...,
    /recruitment/..., /leave/..., /reports/..., /password/change): Django has no route for it, so the test client cannot read its
    page. Its offer rules are still checked where the test asks for them; its labels are not checked server-side any
    more. A pop-up
    address (/?popup=...) is the React home screen's pop-up, not a Django form, so the labels of leave.record,
    leave.request and recruit.vacancy_add are not checked server-side either."""
    if url.startswith("/employees/"):
        # Every employee screen is React now: the staff import, self-forms and position-slot pages went with P5 stage 11b.
        pytest.skip(f"{url} is a React screen; Django serves no page for it")
    if url.startswith(
        (
            "/admin-app/",  # React admin screens
            "/me/",  # React My page (P5 stage 11b removed the Django one)
            "/lists/",  # React Lists pages
            "/logs/",  # React logs pages: /logs/ and /logs/system/
            "/checklists/",  # React My tasks page: /checklists/mine/
            "/recruitment/",  # React Recruitment pages: /recruitment/, vacancies, candidates, purge
            "/leave/",  # React leave pages: /leave/, balances, calendar, holidays, settings, requests
            "/reports/",  # React report pages: the catalogue, each report, its print page and Excel file
            "/?popup=",  # React pop-ups on the home screen: leave_add, leave_request, vacancy_add
            "/password/change",  # React change form (P5 Task 12 removed the Django page)
        )
    ):
        pytest.skip(f"{url} is a React screen; Django serves no page for it")


def _set_approval(on: bool) -> None:
    LeaveSettings.objects.update_or_create(pk=1, defaults={"approval1_manager": on})


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _employees_url(*args: object) -> str:
    """The address of an employee screen. Those screens are React now, so Django has no route to reverse; the address
    only has to start with /employees/ for `_skip_react_screen` to skip it."""
    return "/employees/" + "".join(f"{arg}/" for arg in args)


def _page(client: Client, url: str, modal: bool) -> str:
    _skip_react_screen(url)
    headers = {"HX-Request": "true"} if modal else {}
    resp = client.get(url, headers=headers, follow=True)  # a one-row settings list redirects to its form
    assert resp.status_code == 200, url
    return resp.content.decode()


# Extra pages for a label that is not on the entry's own page: a person's page in the needed state, or a pop-up.
# Each returns the bodies to search (the entry's page itself is always searched).
ExtraPages = Callable[[Client, Callable[[str], User]], list[str]]


def _attention_today(client: Client, role_user: Callable[[str], User]) -> list[str]:
    """A new hire is in onboarding with no emergency contact: the «Анхаарах» box lists them for HR-date users. A
    second hire's contract ends in 10 days: a dated item, which shows the visible «Мэдлээ» button (the name chips
    of undated items show only «×», with «Мэдлээ» in an aria-label)."""
    actor = role_user("hr")
    hire_one(actor)
    dated = hire_one(actor)
    JobRecord.objects.filter(employee=dated).update(contract_end=timezone.localdate() + timedelta(days=10))
    return [_page(client, "/employees/today/", False)]


def _person_page(client: Client, role_user: Callable[[str], User]) -> list[str]:
    """A new hire's employee page (onboarding not done, no login yet)."""
    person = hire_one(role_user("hr"))
    return [_page(client, _employees_url(person.pk), False)]


def _login_popup(client: Client, role_user: Callable[[str], User]) -> list[str]:
    """A new hire's page and the «Нэвтрэх эрх үүсгэх» pop-up (the page's button opens it with HX-Request)."""
    person = hire_one(role_user("hr"))
    return [
        _page(client, _employees_url(person.pk), False),
        _page(client, _employees_url(person.pk), True),
    ]


def _personal_row_pages(client: Client, role_user: Callable[[str], User]) -> list[str]:
    """A family row of a new hire: the person's page (the «Гэр бүл» list and «+ нэмэх») and that row open for editing,
    which is where «Устгах» is."""
    actor = role_user("hr")
    person = hire_one(actor)
    relation = FamilyRelation.objects.create(name="Хүү", fm_type="son")
    values = {"relation_id": relation.pk, "given_name": "Болд", "surname": "Бат", "job": "Багш"}
    key = personal_writes.add("family", person, values, {}, actor)
    return [
        _page(client, _employees_url(person.pk), False),
        _page(client, _employees_url(person.pk, "family", key) + "?inline=1", False),
        # A pop-up list's add form (the «Хамаатан садан» pop-up) shows the visible «Хадгалах» and «Болих» buttons.
        _page(client, _employees_url(person.pk, "relative"), True),
    ]


def _nothing(actor: User, person: Employee) -> None:
    """Nothing to arrange: a working employee, the state a new hire is in."""


def _change_pages(event_type: str, arrange: Callable[[User, Employee], None] = _nothing) -> ExtraPages:
    """A person in the needed state: the employee page (the «Өөрчлөлт бүртгэх» menu is on it) and the pop-up of one
    change, which the menu item opens with HX-Request."""

    def pages(client: Client, role_user: Callable[[str], User]) -> list[str]:
        actor = role_user("hr")
        person = hire_one(actor)
        arrange(actor, person)
        return [
            _page(client, _employees_url(person.pk), False),
            _page(client, _employees_url(person.pk, event_type), True),
        ]

    return pages


def _first_salary_pages(client: Client, role_user: Callable[[str], User]) -> list[str]:
    """A person with no salary yet: the salary tab offers «Цалин тогтоох», whose pop-up is the first-salary form."""
    person = hire_one(role_user("hr"), salary=None)
    return [
        _page(client, _employees_url(person.pk), False),
        _page(client, _employees_url(person.pk), True),
    ]


def _correct_job_pages(client: Client, role_user: Callable[[str], User]) -> list[str]:
    """The hire row of a new hire: the Ажил tab's «Засвар» pop-up."""
    person = hire_one(role_user("hr"))
    record = JobRecord.objects.get(employee=person)
    return [
        _page(client, _employees_url(person.pk), False),
        _page(client, _employees_url(person.pk, record.pk), True),
    ]


def _correct_salary_pages(client: Client, role_user: Callable[[str], User]) -> list[str]:
    """The hire salary row of a new hire: the salary tab's «Засвар» pop-up."""
    person = hire_one(role_user("hr"))
    record = SalaryRecord.objects.get(employee=person)
    return [
        _page(client, _employees_url(person.pk), False),
        _page(client, _employees_url(person.pk, record.pk), True),
    ]


def _cancel_pages(client: Client, role_user: Callable[[str], User]) -> list[str]:
    """A scheduled job change and a scheduled salary change. The Ажил tab shows the job change's «Цуцлах» and its
    pop-up; the salary change is cancelled on the «Цалин, даатгал» tab, which only a user with salary rights sees, so
    that page is fetched as the Accountant."""
    actor = role_user("hr")
    person = hire_one(actor)
    scheduled_transfer(actor, person)
    scheduled_salary_change(actor, person)
    event = Event.objects.get(employee=person, type=EventType.TRANSFER)
    return [
        _page(client, _employees_url(person.pk), False),
        _page(_client(role_user("accountant")), _employees_url(person.pk), False),
        _page(client, _employees_url(person.pk, event.pk), True),
    ]


def _hire_order(actor: User, *, registered: bool) -> tuple[Employee, HrOrder]:
    """A new hire and the hire order the hire made: pending (no number yet), or registered with number 15."""
    person = hire_one(actor)
    order = HrOrder.objects.get(employee=person, is_hire=True)
    if registered:
        order = orders.register(order, number="15", date=date(2026, 1, 5), summary="Ажилд авав", issued_by="", by=actor)
    return person, order


def _order_popups(registered: bool, *names: str) -> ExtraPages:
    """The pop-up of a hire order (`employees:order_detail`) and the pop-ups of the actions named here. All of them
    take the same (employee, order) arguments and open with HX-Request, as the register's rows and buttons do."""

    def pages(client: Client, role_user: Callable[[str], User]) -> list[str]:
        person, order = _hire_order(role_user("hr"), registered=registered)
        urls = [_employees_url(person.pk, order.pk) for _ in ("order_detail", *names)]
        return [_page(client, url, True) for url in urls]

    return pages


def _offboarding_on() -> None:
    """Switch the offboarding template on (the test settings switch every template off, as the employee tests do)."""
    ChecklistTemplate.objects.filter(kind=ChecklistKind.OFFBOARDING).update(active=True)


def _start_pages(client: Client, role_user: Callable[[str], User]) -> list[str]:
    """A working employee with no offboarding list yet: the Ажил tab's start panel with its «Ажлаас гарах жагсаалт эхлүүлэх» form."""
    _offboarding_on()
    person = hire_one(role_user("hr"))
    return [_page(client, _employees_url(person.pk), False)]


def _open_offboarding_pages(client: Client, role_user: Callable[[str], User]) -> list[str]:
    """An open offboarding list with one task ticked: the ticked row's «Буцаах» and the panel's «Цуцлах»."""
    actor = role_user("hr")
    _offboarding_on()
    person = hire_one(actor)
    checklist = lifecycle.start(person, ChecklistKind.OFFBOARDING, reason=None, anchor_day=TODAY, by=actor)
    assert checklist is not None
    task = checklist.tasks.first()
    assert task is not None
    lifecycle.tick(task, by=actor)
    return [_page(client, _employees_url(person.pk), False)]


EXTRA_PAGES: dict[str, ExtraPages] = {
    "today.attention": _attention_today,
    "employee.work_fields": _person_page,
    "employee.note": _person_page,
    "employee.login": _login_popup,
    "employee.setup": _person_page,
    "employee.placement": _change_pages("transfer"),
    "employee.contract": _change_pages("contract"),
    "employee.salary_change": _change_pages("salary_change"),
    "employee.leave_start": _change_pages("leave_start"),
    "employee.leave_return": _change_pages("leave_return", on_long_leave),
    "employee.termination": _change_pages("termination"),
    "employee.rehire": _change_pages("rehire", left),
    "employee.cancel_change": _cancel_pages,
    "employee.correct_job": _correct_job_pages,
    "employee.correct_salary": _correct_salary_pages,
    "employee.first_salary": _first_salary_pages,
    "employee.bank_insurance": _person_page,
    "employee.personal_sections": _person_page,
    "employee.personal_lists": _personal_row_pages,
    "order.edit": _order_popups(False, "employees:order_edit"),
    "order.upload": _order_popups(True, "employees:order_upload"),
    "order.cancel": _order_popups(True, "employees:order_cancel"),
    "order.document": _order_popups(False),
    "checklist.undo": _open_offboarding_pages,
    "checklist.start": _start_pages,
}


def test_label_match_is_whole_word() -> None:
    assert not on_screen("Ажил", "<a>Ажилтнууд</a>")
    assert on_screen("Ажил", "<a>Ажил</a>")
    assert on_screen("Ажилтан нэмэх", "<a>+ Ажилтан нэмэх</a>")
    assert not on_screen("Хадгалах", "Хадгалахад устгагдана")


@pytest.mark.parametrize(("key", "role"), PAIRS)
def test_every_entry_opens_for_its_user(role_user: Callable[[str], User], key: str, role: str) -> None:
    _skip_unless_offered(key, role)
    entry = ENTRY_BY_KEY[key]
    _skip_react_screen(entry.url())
    kind, approval = ROLE_SETUP[role]
    _set_approval(approval)
    client = _client(role_user(kind))
    _page(client, entry.url(), entry.modal)


# The hire and import buttons sit on the people list, which is the React staff-list report now.
LABELS_ON_REACT_LIST = ("employee.hire", "employee.import")


@pytest.mark.parametrize(("key", "role"), PAIRS)
def test_every_label_is_on_screen(role_user: Callable[[str], User], key: str, role: str) -> None:
    _skip_unless_offered(key, role)
    entry = ENTRY_BY_KEY[key]
    _skip_react_screen(entry.url())
    if key in LABELS_ON_REACT_LIST:
        pytest.skip(f"{key}: its buttons are on the React staff-list report, not a Django page")
    kind, approval = ROLE_SETUP[role]
    _set_approval(approval)
    client = _client(role_user(kind))
    bodies = [_page(client, entry.url(), entry.modal)]
    extra = EXTRA_PAGES.get(key)
    if extra is not None:
        bodies.extend(extra(client, role_user))
    missing = [label for label in entry.labels if not any(on_screen(label, body) for body in bodies)]
    assert not missing, f"{key} as {role}: not on screen: {missing}"


ADMIN_ONLY_KEYS = (
    "settings.users",
    "settings.roles",
    "settings.company",
    "settings.order_templates",
    "settings.departments",
)


@pytest.mark.parametrize("key", ADMIN_ONLY_KEYS)
def test_admin_only_entry_for_a_superuser(key: str) -> None:
    """No role of the test set holds these admin rights by default, so the entry is checked as a superuser (who holds
    every right): it is offered, and its labels are on the admin page and its pop-ups."""
    root = User.objects.create_superuser("help_root", password=PASSWORD)
    entry = ENTRY_BY_KEY[key]
    _skip_react_screen(entry.url())
    client = _client(root)
    bodies = [_page(client, entry.url(), entry.modal)]
    bodies.extend(EXTRA_PAGES[key](client, lambda kind: root))
    assert key in [e.key for e in allowed_entries(root, TODAY)]
    missing = [label for label in entry.labels if not any(on_screen(label, body) for body in bodies)]
    assert not missing, f"{key} as a superuser: not on screen: {missing}"


def test_slot_override_only_when_limit_is_on(role_user: Callable[[str], User]) -> None:
    """The slot-limit entry is offered only while «Орон тоогоор хязгаарлах» is switched on, and its labels are on the
    position-slot plan then."""
    user = role_user("hr")
    entry = ENTRY_BY_KEY["settings.slot_override"]
    assert entry.key not in [e.key for e in allowed_entries(user, TODAY)]
    CompanySettings.objects.update_or_create(pk=1, defaults={"enforce_position_slots": True})
    assert entry.key in [e.key for e in allowed_entries(user, TODAY)]
    body = _page(_client(user), entry.url(), False)
    missing = [label for label in entry.labels if not on_screen(label, body)]
    assert not missing, f"settings.slot_override as hr: not on screen: {missing}"


@pytest.mark.parametrize(
    ("key", "perm", "offered"),
    [
        ("settings.assistant", "assistant.view_helpexample", False),
        ("settings.assistant", "assistant.view_helpquestion", True),
        ("settings.departments", "macs.view_position", False),
        ("settings.departments", "macs.view_department", True),
    ],
)
def test_admin_entry_needs_the_right_of_its_page(
    role_user: Callable[[str], User], key: str, perm: str, offered: bool
) -> None:
    """A staff user is offered an admin entry only with the right of the page the entry opens, not with a right on
    another page the entry mentions; the page answers 200 exactly when the entry is offered."""
    user = role_user("none")
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    app_label, codename = perm.split(".")
    user.user_permissions.add(Permission.objects.get(codename=codename, content_type__app_label=app_label))
    user = User.objects.get(pk=user.pk)  # a fresh instance, so the permission cache is empty
    entry = ENTRY_BY_KEY[key]
    assert (key in [e.key for e in allowed_entries(user, TODAY)]) is offered
    if entry.url().startswith("/admin-app/"):
        return  # a React screen: Django answers its shell or 404, not the page; the offer rule above is the check
    status = _client(user).get(entry.url()).status_code
    assert (status == 200) is offered, f"{key} with {perm}: page answered {status}"


def test_hr_gets_no_admin_settings_entry(role_user: Callable[[str], User]) -> None:
    """HR holds no admin rights: of the settings entries only the position-slot plan is offered to HR."""
    keys = [e.key for e in allowed_entries(role_user("hr"), TODAY) if e.key.startswith("settings.")]
    assert keys == ["settings.slots", "settings.slot_edit"]
