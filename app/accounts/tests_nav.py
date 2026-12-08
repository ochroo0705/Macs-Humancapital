"""The top bar menu groups (accounts/nav.py): which links each role sees, and which one is marked as open."""

from datetime import date
from typing import Any

import pytest
from config import paths
from config.spa_match import match_spa_path
from django.contrib.auth.models import Group
from django.test import RequestFactory

from accounts.models import User
from accounts.nav import STAFF_TYPE_SHORTCUTS, NavGroup, top_nav

PASSWORD = "nav-test-pass"  # noqa: S105
NO_REQUESTS: dict[str, Any] = {"show": False, "count": 0}


def _user(name: str, *roles: str, is_staff: bool = False) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_staff=is_staff)  # noqa: S106
    user.groups.set([Group.objects.get(name=role) for role in roles])  # replaces the default Employee role
    return User.objects.get(pk=user.pk)  # fresh object: no cached permissions


def _nav(
    user: User, path: str = "/reports/staff-list/", own_record: bool = False, requests: Any = None
) -> list[NavGroup]:
    request = RequestFactory().get(path)
    request.user = user
    request.resolver_match = match_spa_path(path)  # the React path table; None when no page has the address
    return top_nav(request, own_record, requests or NO_REQUESTS)


def _active(groups: list[NavGroup]) -> set[tuple[str, str]]:
    """The (group key, item label) of every link marked as open."""
    return {(g.key, i.label) for g in groups for i in g.items if i.active}


STAFF_TYPES = [label for _code, label in STAFF_TYPE_SHORTCUTS]  # the compact shortcuts after the three main links


def _shape(groups: list[NavGroup]) -> dict[str, list[str]]:
    return {g.key: [item.label for item in g.items] for g in groups}


@pytest.mark.django_db
def test_hr_gets_six_groups_with_menus() -> None:
    assert _shape(_nav(_user("nav_hr", "HR"), own_record=True)) == {
        "today": ["Өнөөдөр"],
        "employees": ["Ажилтнууд", "Тушаалын бүртгэл", "Өөрөө бөглөх анкет", *STAFF_TYPES],
        "leave": ["Чөлөө, амралт"],
        "recruitment": ["Ажилд авах"],
        "reports": ["Тайлан", "Компанийн байдал", "Аудит"],
        "settings": ["Жагсаалтууд", "Орон тооны төлөвлөгөө"],
    }


@pytest.mark.django_db
def test_staff_start_with_my_page_and_see_no_hr_screens() -> None:
    groups = _nav(_user("nav_staff", "Employee"), own_record=True)
    assert _shape(groups) == {"me": ["Миний хуудас"]}
    assert all(g.single for g in groups)  # one link each: plain links, no drop-down menus


@pytest.mark.django_db
def test_my_page_is_not_a_top_link_for_hr() -> None:
    assert "me" not in _shape(_nav(_user("nav_hr2", "HR"), own_record=True))


@pytest.mark.django_db
def test_auditor_sees_only_the_system_log_as_a_plain_link() -> None:
    reports = {g.key: g for g in _nav(_user("nav_audit", "Auditor"))}["reports"]
    assert reports.single is not None
    assert reports.single.label == "Аудит"
    assert reports.single.url == paths.logs_system()


@pytest.mark.django_db
def test_waiting_requests_count_shows_on_the_leave_group() -> None:
    leave = {g.key: g for g in _nav(_user("nav_hr3", "HR"), requests={"show": True, "count": 3})}["leave"]
    assert [item.label for item in leave.items] == ["Чөлөө, амралт", "Хүсэлт"]
    assert leave.badge == 3


@pytest.mark.django_db
def test_manager_without_leave_right_gets_requests_as_a_plain_link() -> None:
    leave = {g.key: g for g in _nav(_user("nav_boss", "Employee"), requests={"show": True, "count": 2})}["leave"]
    assert leave.single is not None
    assert leave.single.url == paths.leave_requests()


# The requests page is a React page now: there is no Django route for the nav to mark active, and the leave
# active state of accounts/nav.py only applied to the deleted leave pages. The test that checked it went.


@pytest.mark.django_db
def test_admin_site_link_only_for_staff_accounts() -> None:
    assert "Админ хэсэг" in _shape(_nav(_user("nav_admin", "Admin", is_staff=True)))["settings"]
    assert "Админ хэсэг" not in _shape(_nav(_user("nav_admin2", "Admin")))["settings"]


@pytest.mark.django_db
def test_admin_link_opens_the_admin_frame_not_django_admin() -> None:
    settings = {g.key: g for g in _nav(_user("nav_admin3", "Admin", is_staff=True))}["settings"]
    (link,) = [item for item in settings.items if item.label == "Админ хэсэг"]
    assert link.url == "/admin-app/"


@pytest.mark.django_db
def test_recruitment_link_shows_for_hr_and_hiring_managers_only() -> None:
    from employees.tests.conftest import hire_values
    from recruitment.models import Vacancy

    hr = _user("nav_rec_hr", "HR")
    assert "recruitment" in _shape(_nav(hr))
    stranger = _user("nav_rec_stranger", "Employee")
    assert "recruitment" not in _shape(_nav(stranger, own_record=True))
    # A hiring manager (an employee linked to the login, named on a vacancy) gets the link; before that, none.
    from employees.services import history, macs_writes

    position, department = macs_writes.save_position("Нягтлан"), macs_writes.save_department("Санхүү")
    job = {
        "position": position,
        "department": department,
        "employee_type": "full_time",
        "status": "active",
        "contract_type": "open_ended",
    }
    employee = history.hire(
        hire_values("УБ99887766"), {}, start=date(2026, 1, 5), job=job, salary=None, by=hr, order_number="Э/8"
    )
    employee.ext.user = stranger
    employee.ext.save()
    assert "recruitment" not in _shape(_nav(stranger, own_record=True))
    Vacancy.objects.create(
        title="V",
        position=position,
        department=department,
        hiring_manager=employee,
    )
    groups = {g.key: g for g in _nav(User.objects.get(pk=stranger.pk), own_record=True)}
    assert groups["recruitment"].single is not None
    assert groups["recruitment"].single.url == paths.recruitment()


@pytest.mark.django_db
def test_recruitment_check_runs_once_per_request(django_assert_num_queries: Any) -> None:
    stranger = _user("nav_rec_once", "Employee")
    request = RequestFactory().get("/reports/staff-list/")
    request.user = stranger
    request.resolver_match = None  # reports are React screens: no Django route to resolve
    top_nav(request, False, NO_REQUESTS)
    with django_assert_num_queries(0):
        top_nav(request, False, NO_REQUESTS)


@pytest.mark.django_db
def test_staff_type_shortcuts_open_the_staff_list_filtered_and_mark_the_current_one() -> None:
    items = {g.key: g for g in _nav(_user("nav_hr7", "HR"))}["employees"].items
    elder = next(i for i in items if i.label == "Өндөр настан")
    assert elder.url == paths.report("staff-list") + "?emptype=6"
    assert elder.compact and elder.section  # the first shortcut carries the small heading
    assert [i.section for i in items if i.compact][1:] == [""] * (len(STAFF_TYPES) - 1)
    # The «current shortcut» mark comes from the React path table (config/spa_match.py), see the next test.


@pytest.mark.django_db
def test_staff_type_shortcut_marks_the_current_one() -> None:
    groups = _nav(_user("nav_hr8", "HR"), "/reports/staff-list/?emptype=6")
    items = {g.key: g for g in groups}["employees"].items
    assert [i.label for i in items if i.active and i.compact] == ["Өндөр настан"]
    assert ("employees", "Ажилтнууд") not in _active(groups)  # a filtered list is not the plain staff list


@pytest.mark.django_db
def test_react_pages_mark_their_group_and_link_as_open() -> None:
    hr = _user("nav_active_hr", "HR")
    assert ("leave", "Чөлөө, амралт") in _active(_nav(hr, "/leave/calendar/"))
    staff_list = _active(_nav(hr, "/reports/staff-list/?state=working"))
    assert {("employees", "Ажилтнууд"), ("reports", "Тайлан")} <= staff_list
    assert ("employees", "Ажилтнууд") in _active(_nav(hr, "/employees/7/"))
    assert _active(_nav(hr, "/no-such-page/")) == set()


@pytest.mark.django_db
def test_nav_has_company_item() -> None:
    hr = _user("nav_company_hr", "HR")
    reports = {g.key: g for g in _nav(hr)}["reports"]
    company = [item for item in reports.items if item.label == "Компанийн байдал"]
    assert len(company) == 1 and company[0].url == paths.company()
    auditor = _user("nav_company_aud", "Auditor")
    assert "Компанийн байдал" not in [i.label for i in {g.key: g for g in _nav(auditor)}["reports"].items]
