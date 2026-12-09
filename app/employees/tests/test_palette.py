import re
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from accounts.models import User
from config import paths
from django.contrib.auth.models import Group, Permission
from django.db import connection
from django.db.models import F
from django.test.utils import CaptureQueriesContext
from leave.models import LeaveSettings
from lists.registry import LISTS
from macs.models import FiredReason
from pytest_django.fixtures import SettingsWrapper
from reports.catalogue import CATALOGUE
from reports.models import SavedView
from reports.registry import REPORTS, can_open

from employees import listing, palette
from employees.models import Employee, EmployeeExt, HrOrder, OrderState, OrderType, ensure_ext
from employees.services import history, macs_writes
from employees.tests.helpers import next_order_number

from .conftest import hire_values, link_login, named
from .helpers import record_signed

pytestmark = pytest.mark.django_db
TODAY = date(2026, 10, 14)


def _user(role: str, name: str = "t1") -> User:
    u = User.objects.create_user(name, password="x-long-pass-123")  # noqa: S106
    u.groups.add(Group.objects.get(name=role))
    return u


@pytest.fixture
def listed(hired: Employee) -> Employee:
    """The hired employee with an HR row, so the palette (like the employee list) can find them."""
    ensure_ext(hired)
    return hired


def _hire(actor: User, job_values: dict[str, Any], register_no: str, family: str, given: str) -> Employee:
    values = hire_values(register_no) | {"family_name": family, "given_name": given}
    emp = history.hire(
        values,
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=Decimal("2500000"),
        by=actor,
        order_number=next_order_number(),
    )
    ensure_ext(emp)
    return emp


def test_screens_with_empty_query_list_every_allowed_screen(listed: Employee) -> None:
    hr = _user("HR", "pal_hr")
    titles = [s.title for s in palette.screens(hr, "")]
    expected = [
        "Өнөөдөр",
        "Миний даалгавар",
        "Тушаалын бүртгэл",
        "Чөлөө, амралт",
        "Багийн хуанли",
        "Амралтын үлдэгдэл",
        "Ажилд авах",
        "Тайлан",
        "Ажилтны аудит",
    ]
    if hr.has_perm("lists.manage_lists"):
        expected.append("Жагсаалтууд")
    if hr.has_perm("employees.manage_position_slots"):
        expected.append("Орон тооны төлөвлөгөө")
    assert titles == expected
    assert ("Жагсаалтууд" in titles) == hr.has_perm("lists.manage_lists")


def test_screens_hide_what_the_user_may_not_open(listed: Employee) -> None:
    emp = _user("Employee", "pal_emp")
    titles = [s.title for s in palette.screens(emp, "")]
    assert "Миний даалгавар" in titles
    assert "Өнөөдөр" not in titles  # as the top bar: Today is for those who see the staff
    assert "Ажилтны аудит" not in titles
    assert "Тушаалын бүртгэл" not in titles
    assert "Жагсаалтууд" not in titles
    assert "Тайлан" not in titles


def test_screens_match_typed_words_case_insensitively(listed: Employee) -> None:
    hr = _user("HR", "pal_hr2")
    assert palette.screens(hr, "ХУАНЛИ") == [palette.Screen("Багийн хуанли", paths.leave_calendar())]
    assert palette.screens(hr, "багийн ХУАНЛИ") == [palette.Screen("Багийн хуанли", paths.leave_calendar())]
    assert palette.screens(hr, "хуанли чөлөө") == []  # every word must match


def test_reports_are_found_by_a_word_of_their_title(listed: Employee) -> None:
    hr = _user("HR", "pal_rep1")
    found = palette.screens(hr, "хүснэгт")
    assert [s for s in found if s.title.startswith("Тайлан · ")] == [
        palette.Screen("Тайлан · Ажилтны хүснэгт", paths.report("staff-list"))
    ]
    assert paths.report("staff-list") == "/reports/staff-list/"


def test_reports_are_not_listed_for_an_empty_query(listed: Employee) -> None:
    hr = _user("HR", "pal_rep2")
    titles = [s.title for s in palette.screens(hr, "")]
    assert not any(t.startswith("Тайлан · ") for t in titles)
    fixed = [need for _, _, need in palette._CATALOGUE if palette._allowed(hr, need)]
    assert len(titles) == len(fixed)  # only the short menu of fixed screens


def test_typing_tailan_finds_the_catalogue_and_only_reports_with_the_word_in_their_title(listed: Employee) -> None:
    hr = _user("HR", "pal_rep3")
    found = palette.screens(hr, "тайлан")
    assert palette.Screen("Тайлан", paths.reports()) in found
    reports = [s.title for s in found if s.title.startswith("Тайлан · ")]
    assert reports  # some report titles end in «тайлан», so they are found by their own title
    former = {f"Тайлан · {r.title}": " ".join(e.aliases) for e in CATALOGUE if (r := REPORTS.get(e.key))}
    assert all(  # the current title, or the report's former name, has the word
        "тайлан" in (t.removeprefix("Тайлан · ") + " " + former.get(t, "")).casefold() for t in reports
    )
    assert "Тайлан · Ажилтны товч анкет" not in reports  # the «Тайлан · » prefix is not searched


def test_a_renamed_report_is_still_found_by_its_former_name(listed: Employee) -> None:
    hr = _user("HR", "pal_rep8")
    found = [s.title for s in palette.screens(hr, "хүүхдийн судалгаа")]
    assert "Тайлан · Ажилтнуудын хүүхдүүд" in found


def test_a_user_without_report_access_finds_no_reports(listed: Employee) -> None:
    emp = _user("Employee", "pal_rep4")
    assert palette.screens(emp, "мэдээлэл") == []


def test_a_report_needing_a_permission_the_user_lacks_is_not_found(listed: Employee) -> None:
    hr = _user("HR", "pal_rep5")  # HR has no macs.view_salary
    accountant = _user("Accountant", "pal_rep6")  # the Accountant role has it
    assert REPORTS["household-income"].needs == ("macs.view_employees", "macs.view_salary")
    title = "Тайлан · Өрхийн амьжиргааны баталгаажих түвшний тайлан"
    assert title not in [s.title for s in palette.screens(hr, "амьжиргааны")]
    assert title in [s.title for s in palette.screens(accountant, "амьжиргааны")]


def test_at_most_eight_reports_are_listed(listed: Employee) -> None:
    hr = _user("HR", "pal_rep7")
    matching = [r for r in REPORTS.values() if "а" in r.title.casefold() and can_open(hr, r)]
    assert len(matching) > 8  # the letter really matches more reports than the limit
    found = palette.screens(hr, "а")
    assert sum(1 for s in found if s.title.startswith("Тайлан · ")) == 8


def test_lists_are_found_by_a_word_of_their_label(listed: Employee) -> None:
    hr = _user("HR", "pal_list1")
    found = palette.screens(hr, "боловсрол")
    assert palette.Screen("Жагсаалт · Боловсрол", paths.list_page("education")) in found
    assert paths.list_page("education") == "/lists/education/"


def test_lists_are_not_found_by_a_user_without_list_access(listed: Employee) -> None:
    accountant = _user("Accountant", "pal_list2")  # the Accountant role lacks lists.manage_lists
    assert not accountant.has_perm("lists.manage_lists")
    found = palette.screens(accountant, "боловсрол")
    assert not [s for s in found if s.title.startswith("Жагсаалт · ")]


def test_lists_and_deep_pages_are_not_listed_for_an_empty_query(listed: Employee) -> None:
    hr = _user("HR", "pal_list3")
    titles = [s.title for s in palette.screens(hr, "")]
    assert not any(t.startswith(("Жагсаалт · ", "Тайлан · ")) for t in titles)
    assert not {"Ажилтан нэмэх", "Баярын өдрүүд", "Амралтын төрөл, тохиргоо"} & set(titles)
    fixed = [need for _, _, need in palette._CATALOGUE if palette._allowed(hr, need)]
    assert len(titles) == len(fixed)  # only the short menu of fixed screens


def test_at_most_eight_lists_are_listed(listed: Employee) -> None:
    hr = _user("HR", "pal_list4")
    matching = [s for s in LISTS.values() if "а" in s.label.casefold()]
    assert len(matching) > 8  # the letter really matches more lists than the limit
    found = palette.screens(hr, "а")
    assert sum(1 for s in found if s.title.startswith("Жагсаалт · ")) == 8


def test_add_employee_is_found_by_a_word_only_for_those_who_may_add(listed: Employee) -> None:
    hr = _user("HR", "pal_deep1")
    accountant = _user("Accountant", "pal_deep2")  # the Accountant role lacks macs.manage_employees
    assert paths.employee_new() == "/employees/new/"
    assert palette.Action("Ажилтан нэмэх", paths.employee_new(), False) in palette.actions(hr, "нэмэх")
    assert "Ажилтан нэмэх" not in [a.title for a in palette.actions(accountant, "нэмэх")]
    assert "Ажилтан нэмэх" not in [s.title for s in palette.screens(hr, "нэмэх")]  # a quick action, not a deep page


def test_actions_with_empty_query_list_both_in_order(listed: Employee) -> None:
    hr = _user("HR", "pal_act1")
    assert hr.has_perm("leave.record_leave") and hr.has_perm("leave.view_leave")
    assert hr.has_perm("macs.manage_employees")
    expected = [
        palette.Action("Чөлөө бүртгэх", "/?popup=leave_add", True),
        palette.Action("Ажилтан нэмэх", "/employees/new/", False),
        palette.Action("Ажилтан импортлох", paths.staff_import(), False),
        palette.Action("Тушаалын бүртгэл хэвлэх", paths.orders_print(), False),
    ]
    if hr.has_perm("recruitment.manage_recruitment"):
        expected.append(palette.Action("Ажлын байр нээх", "/?popup=vacancy_add", True))
    if hr.has_perm("employees.manage_position_slots"):
        expected.append(palette.Action("Орон тоо нэмэх", "/?popup=slot_add", True))
    expected.append(palette.Action("Нууц үг солих", "/password/change", False))
    assert palette.actions(hr, "") == expected


def test_vacancy_and_slot_actions_follow_their_rights(listed: Employee) -> None:
    plain = _user("Employee", "pal_act7")
    assert not {"Ажлын байр нээх", "Орон тоо нэмэх"} & {a.title for a in palette.actions(plain, "")}
    manager = User.objects.create_user("pal_act8", password="x-long-pass-123")  # noqa: S106
    for app, codename in (("recruitment", "manage_recruitment"), ("employees", "manage_position_slots")):
        manager.user_permissions.add(Permission.objects.get(codename=codename, content_type__app_label=app))
    manager = User.objects.get(pk=manager.pk)  # drop the cached permissions
    assert palette.actions(manager, "ажлын") == [palette.Action("Ажлын байр нээх", "/?popup=vacancy_add", True)]
    assert palette.actions(manager, "тоо") == [palette.Action("Орон тоо нэмэх", "/?popup=slot_add", True)]


def test_my_tasks_screen_is_listed_for_everyone_signed_in(listed: Employee) -> None:
    emp = _user("Employee", "pal_tasks")
    assert palette.Screen("Миний даалгавар", paths.checklists_mine()) in palette.screens(emp, "даалгавар")


def test_actions_hide_what_the_user_may_not_use(listed: Employee) -> None:
    accountant = _user("Accountant", "pal_act2")  # no record_leave and no manage_employees
    employee = _user("Employee", "pal_act3")  # no rights at all
    # The password change needs only a login, so it is listed for everyone who is signed in.
    assert [a.title for a in palette.actions(accountant, "")] == ["Тушаалын бүртгэл хэвлэх", "Нууц үг солих"]
    assert [a.title for a in palette.actions(employee, "")] == ["Нууц үг солих"]  # no order register for Employee


def test_leave_action_needs_both_record_and_view_leave(listed: Employee) -> None:
    """Record without view is not enough: the leave form itself asks for both (leave/access.py can_record)."""
    lonely = User.objects.create_user("pal_act4", password="x-long-pass-123")  # noqa: S106
    lonely.user_permissions.add(Permission.objects.get(codename="record_leave", content_type__app_label="leave"))
    assert lonely.has_perm("leave.record_leave") and not lonely.has_perm("leave.view_leave")
    assert "Чөлөө бүртгэх" not in [a.title for a in palette.actions(lonely, "")]
    assert [a.title for a in palette.actions(lonely, "")] == ["Нууц үг солих"]


def test_actions_match_typed_words(listed: Employee) -> None:
    hr = _user("HR", "pal_act5")
    assert palette.actions(hr, "бүртгэх") == [palette.Action("Чөлөө бүртгэх", "/?popup=leave_add", True)]
    assert palette.actions(hr, "АЖИЛТАН НЭМЭХ") == [palette.Action("Ажилтан нэмэх", paths.employee_new(), False)]
    assert palette.actions(hr, "zzzz") == []
    assert palette.actions(hr, "бүртгэх нэмэх") == []  # every word must match


def test_inactive_user_gets_no_actions(listed: Employee) -> None:
    hr = _user("HR", "pal_act6")
    hr.is_active = False
    hr.save(update_fields=["is_active"])
    assert palette.actions(hr, "") == []
    assert palette.actions(hr, "нэмэх") == []


def test_leave_setup_pages_are_found_by_a_word_only_for_admin(listed: Employee) -> None:
    admin = _user("Admin", "pal_deep3")
    hr = _user("HR", "pal_deep4")  # leave settings and holidays are Admin only
    assert palette.Screen("Амралтын төрөл, тохиргоо", paths.leave_settings()) in palette.screens(admin, "тохиргоо")
    assert palette.Screen("Баярын өдрүүд", paths.leave_holidays()) in palette.screens(admin, "баярын")
    assert "Амралтын төрөл, тохиргоо" not in [s.title for s in palette.screens(hr, "тохиргоо")]
    assert "Баярын өдрүүд" not in [s.title for s in palette.screens(hr, "баярын")]


def test_the_list_prefix_is_not_searched(listed: Employee) -> None:
    hr = _user("HR", "pal_list5")
    found = palette.screens(hr, "жагсаалт")
    assert not [s for s in found if s.title.startswith("Жагсаалт · ")]
    assert palette.Screen("Жагсаалтууд", paths.lists_index()) in found  # the fixed screen still matches


def test_people_empty_query_returns_nothing(listed: Employee) -> None:
    hr = _user("HR", "pal_hr3")
    assert palette.people(hr, "  ", TODAY) == []
    assert palette.people(hr, "", TODAY) == []
    assert [h.employee.pk for h in palette.people(hr, "Батын", TODAY)] == [listed.pk]  # the control query works


def test_people_match_every_word_on_name_or_code(listed: Employee) -> None:
    hr = _user("HR", "pal_hr4")
    assert listed.code
    for query in ("Батын", "Сараа", "Сараа Батын", "Батын Сараа", listed.code):
        assert [h.employee.pk for h in palette.people(hr, query, TODAY)] == [listed.pk], query
    assert palette.people(hr, "Батын Ганзориг", TODAY) == []
    assert palette.people(hr, "Ганзориг", TODAY) == []


def test_people_match_in_other_letter_case(listed: Employee) -> None:
    hr = _user("HR", "pal_hr5")
    assert listed.family_name and listed.given_name  # the model allows None; the fixture always sets both
    assert [h.employee.pk for h in palette.people(hr, listed.family_name.upper(), TODAY)] == [listed.pk]
    assert [h.employee.pk for h in palette.people(hr, listed.given_name.lower(), TODAY)] == [listed.pk]


def test_people_wildcards_are_literal(listed: Employee) -> None:
    hr = _user("HR", "pal_hr6")
    assert [h.employee.pk for h in palette.people(hr, "Батын", TODAY)] == [listed.pk]  # the control query works
    assert palette.people(hr, "%", TODAY) == []
    assert palette.people(hr, "_", TODAY) == []
    assert palette.people(hr, "Бат%", TODAY) == []


def test_people_query_is_cut_to_100_chars(listed: Employee) -> None:
    hr = _user("HR", "pal_hr7")
    assert palette.people(hr, "а" * 5000, TODAY) == []
    # "Батын" then 99 spaces then "zzz": the cut at 100 characters drops "zzz", so the family name alone matches
    assert [h.employee.pk for h in palette.people(hr, "Батын" + " " * 99 + "zzz", TODAY)] == [listed.pk]


def test_a_code_as_long_as_the_code_column_is_found(actor: User, job_values: dict[str, Any]) -> None:
    """The code column holds 10 characters. A typed 9-character part of a code, or the whole 10-character code, is
    still found: on Firebird the search word is cast to its own length, so the LIKE pattern (the word with % at both
    ends) is not cut to the column length (which raises -303)."""
    other = _hire(actor, job_values, "УБ99112233", "Ганбат", "Бат")
    Employee.objects.filter(pk=other.pk).update(code="УБ99112234")  # the code column holds 10 characters
    hr = _user("HR", "pal_hr12")
    assert [h.employee.pk for h in palette.people(hr, "Б99112234", TODAY)] == [other.pk]
    assert [h.employee.pk for h in palette.people(hr, "УБ99112234", TODAY)] == [other.pk]


def test_people_only_include_employees_hr_has_touched(actor: User, job_values: dict[str, Any]) -> None:
    """Like the employee list: a person with no HR row is not searched, even by an HR user."""
    emp = history.hire(
        hire_values("УБ99112255") | {"family_name": "Нуудэл"},
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=Decimal("2500000"),
        by=actor,
        order_number=next_order_number(),
    )
    EmployeeExt.objects.filter(employee=emp).delete()  # history.hire writes the HR row; drop it to model "not touched"
    hr = _user("HR", "pal_hr11")
    assert palette.people(hr, "Нуудэл", TODAY) == []
    ensure_ext(emp)
    assert [h.employee.pk for h in palette.people(hr, "Нуудэл", TODAY)] == [emp.pk]


def test_people_respect_access(listed: Employee, actor: User, job_values: dict[str, Any]) -> None:
    other = _hire(actor, job_values, "УБ99112234", "Ганбат", "Бат")
    hr = _user("HR", "pal_hr8")
    assert [h.employee.pk for h in palette.people(hr, "Ганбат", TODAY)] == [other.pk]  # HR can find them

    emp = _user("Employee", "pal_emp2")
    link_login(listed, emp)
    assert [h.employee.pk for h in palette.people(emp, "Батын", TODAY)] == [listed.pk]
    assert palette.people(emp, "Ганбат", TODAY) == []


def test_people_mark_leavers(listed: Employee, actor: User, job_values: dict[str, Any]) -> None:
    leaver = _hire(actor, job_values, "УБ99112244", "Цэвэг", "Нараа")
    record_signed(
        leaver,
        type="termination",
        effective=date(2026, 3, 1),
        changes={},
        salary=None,
        reason="",
        note="",
        by=actor,
        fired_reason=named(FiredReason, "Өөрийн хүсэлтээр"),
        order_number=next_order_number(),
    )
    hr = _user("HR", "pal_hr9")
    (gone,) = palette.people(hr, "Цэвэг", TODAY)
    assert gone.employee.pk == leaver.pk
    assert gone.left is True
    (here,) = palette.people(hr, "Батын", TODAY)
    assert here.left is False


def test_people_are_limited_to_eight(actor: User, job_values: dict[str, Any]) -> None:
    for i in range(9):
        _hire(actor, job_values, f"УБ{99130000 + i:08d}", "Олон", f"Нэр{i}")
    assert Employee.objects.filter(family_name="Олон").count() == 9
    hr = _user("HR", "pal_hr10")
    assert len(palette.people(hr, "Олон", TODAY)) == palette.PEOPLE_LIMIT == 8


def test_people_do_not_match_phone_or_register_no(actor: User, job_values: dict[str, Any]) -> None:
    """Deliberate difference from the employee list, which also matches phone and register number."""
    emp = history.hire(
        hire_values("УБ99887766") | {"family_name": "Тэмүүлэн", "work_phone": "97775544"},
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=Decimal("2500000"),
        by=actor,
        order_number=next_order_number(),
    )
    ensure_ext(emp)
    emp.refresh_from_db()
    assert emp.work_phone and emp.register_no  # the digits really are stored, so the negatives mean something
    hr = _user("HR", "pal_hr12")
    assert [h.employee.pk for h in palette.people(hr, "Тэмүүлэн", TODAY)] == [emp.pk]  # control
    assert palette.people(hr, emp.work_phone, TODAY) == []
    assert palette.people(hr, emp.register_no, TODAY) == []
    assert palette.people(hr, "99887766", TODAY) == []


def test_people_order_by_name_and_limit_to_eight_together(actor: User, job_values: dict[str, Any]) -> None:
    """Created in reverse, so insertion order differs from name order: the first eight by pk would be wrong."""
    for i in reversed(range(9)):
        _hire(actor, job_values, f"УБ{99140000 + i:08d}", "Дараалал", f"Нэр{i}")
    hr = _user("HR", "pal_hr13")
    names = [h.employee.given_name for h in palette.people(hr, "Дараалал", TODAY)]
    assert names == [f"Нэр{i}" for i in range(8)]


def test_people_order_by_family_name_then_given_name(actor: User, job_values: dict[str, Any]) -> None:
    """Created in an order that differs from the expected result, so a missing order_by shows."""
    _hire(actor, job_values, "УБ99150001", "Баяр", "Жишээ Алтан")
    _hire(actor, job_values, "УБ99150002", "Аюуш", "Жишээ Цэцэг")
    _hire(actor, job_values, "УБ99150003", "Аюуш", "Жишээ Болд")
    hr = _user("HR", "pal_hr14")
    found = [(h.employee.family_name, h.employee.given_name) for h in palette.people(hr, "Жишээ", TODAY)]
    assert found == [("Аюуш", "Жишээ Болд"), ("Аюуш", "Жишээ Цэцэг"), ("Баяр", "Жишээ Алтан")]


def test_inactive_user_gets_nothing(listed: Employee) -> None:
    hr = _user("HR", "pal_hr15")
    hr.is_active = False
    hr.save(update_fields=["is_active"])
    assert palette.screens(hr, "") == []
    assert palette.people(hr, "Батын", TODAY) == []


# --- Folding: ө is read as о and ү as у, in typed words and in every title and name searched ---


def test_people_fold_mongolian_o_and_u(actor: User, job_values: dict[str, Any]) -> None:
    emp = _hire(actor, job_values, "УБ99160001", "Өнөрболд", "Түмэн")
    hr = _user("HR", "pal_fold1")
    assert [h.employee.pk for h in palette.people(hr, "Өнөрболд", TODAY)] == [emp.pk]  # control
    assert [h.employee.pk for h in palette.people(hr, "онорболд", TODAY)] == [emp.pk]  # ө typed as о
    assert [h.employee.pk for h in palette.people(hr, "тумэн", TODAY)] == [emp.pk]  # ү typed as у
    assert [h.employee.pk for h in palette.people(hr, "ТҮМЭН ОНӨРБОЛД", TODAY)] == [emp.pk]  # both, two words


def test_titles_fold_mongolian_o_and_u(listed: Employee) -> None:
    admin = _user("Admin", "pal_fold2")
    hr = _user("HR", "pal_fold3")
    balances = palette.Screen("Амралтын үлдэгдэл", paths.leave_balances())
    assert balances in palette.screens(hr, "үлдэгдэл")  # the title's ү, typed as ү
    assert balances in palette.screens(hr, "улдэгдэл")  # typed as у
    holidays = palette.Screen("Баярын өдрүүд", paths.leave_holidays())
    assert holidays in palette.screens(admin, "баярын одрүүд")  # typed as о
    action = palette.Action("Нууц үг солих", "/password/change", False)
    assert action in palette.actions(hr, "уу уг")  # the action title's ү and ө, typed as у and о


# --- Ranking: better matches first, inside each group; the old order breaks ties ---


def test_screens_rank_a_title_that_starts_with_the_word_before_one_that_contains_it(listed: Employee) -> None:
    hr = _user("HR", "pal_rank1")
    titles = [s.title for s in palette.screens(hr, "амрал")]
    assert titles[:2] == ["Амралтын үлдэгдэл", "Чөлөө, амралт"]  # same group: starts-with first


def test_people_rank_starts_with_before_contains_then_name_order(actor: User, job_values: dict[str, Any]) -> None:
    _hire(actor, job_values, "УБ99161001", "Абатай", "Нэр")  # «бат» inside the family name
    _hire(actor, job_values, "УБ99161002", "Батбаяр", "Нэр")  # starts with «бат»
    hr = _user("HR", "pal_rank2")
    families = [h.employee.family_name for h in palette.people(hr, "бат", TODAY)]
    assert families == ["Батбаяр", "Абатай"]  # the plain name order would put Абатай first


def test_people_rank_exact_code_first(actor: User, job_values: dict[str, Any]) -> None:
    starts = _hire(actor, job_values, "УБ99161003", "ZX100X", "Нэр")  # family starts with the code
    exact = _hire(actor, job_values, "УБ99161004", "Яс", "Нэр")
    Employee.objects.filter(pk=exact.pk).update(code="ZX100")
    hr = _user("HR", "pal_rank3")
    found = [h.employee.pk for h in palette.people(hr, "zx100", TODAY)]
    assert found == [exact.pk, starts.pk]  # the code match first, even though its name sorts later


def test_people_query_count_does_not_grow_with_more_candidates(actor: User, job_values: dict[str, Any]) -> None:
    """Candidates past the limit cost nothing: the same eight people are shown, so the same queries run."""
    for i in range(8):
        _hire(actor, job_values, f"УБ{99170000 + i:08d}", "Тоолол", f"Нэр{i}")
    hr = _user("HR", "pal_rank4")
    palette.people(hr, "Тоолол", TODAY)  # warm-up: the user's permissions are loaded once, on first use
    with CaptureQueriesContext(connection) as few:
        assert len(palette.people(hr, "Тоолол", TODAY)) == 8
    for i in range(8, 12):
        _hire(actor, job_values, f"УБ{99170000 + i:08d}", "Тоолол", f"Нэр{i}")
    with CaptureQueriesContext(connection) as many:
        assert len(palette.people(hr, "Тоолол", TODAY)) == 8
    assert len(many.captured_queries) == len(few.captured_queries)


def test_people_total_counts_every_match_past_the_limit(actor: User, job_values: dict[str, Any]) -> None:
    """Eight shown, twelve counted. The Firebird twin is test_palette_search_on_firebird."""
    hr = _user("HR", "pal_total1")
    baseline = palette.find_people(hr, "бат", TODAY, limit=1000)[1]  # whatever already matches counts too
    for i in range(12):
        _hire(actor, job_values, f"УБ{99180000 + i:08d}", "Батбаяр", f"Нэр{i}")
    hits, total = palette.find_people(hr, "бат", TODAY, limit=8)
    assert len(hits) == 8
    assert total == baseline + 12
    assert palette.find_people(hr, "zzqx", TODAY) == ([], 0)


def test_sql_fold_is_translate_on_postgres_and_replace_on_firebird(settings: SettingsWrapper) -> None:
    """Compile only, no rows: PostgreSQL keeps translate(); Firebird (no translate) gets nested REPLACE() calls."""
    settings.DB_ENGINE = "postgres"  # the mode is read when the expression is built, so build it per mode
    pg_sql = str(Employee.objects.annotate(folded=palette._sql_fold(F("family_name"))).query).lower()
    assert "translate(" in pg_sql
    assert "replace(" not in pg_sql
    settings.DB_ENGINE = "firebird"
    fb_sql = str(Employee.objects.annotate(folded=palette._sql_fold(F("family_name"))).query).lower()
    assert "translate(" not in fb_sql
    changed = sum(1 for src, dst in zip(palette._FOLD_FROM, palette._FOLD_TO, strict=True) if src != dst)
    assert fb_sql.count("replace(") == changed  # one REPLACE per letter whose folded form differs


# --- The two new quick actions ---


def test_password_change_and_print_orders_are_found_by_a_word(listed: Employee) -> None:
    hr = _user("HR", "pal_act7")
    assert palette.actions(hr, "нууц") == [palette.Action("Нууц үг солих", "/password/change", False)]
    assert palette.actions(hr, "хэвлэх") == [palette.Action("Тушаалын бүртгэл хэвлэх", paths.orders_print(), False)]
    assert paths.orders_print() == "/employees/orders/print/"


# --- The HTTP endpoint: GET /employees/palette/?q=… (the fragment the palette script fetches) ---


def _anchor(body: str, href: str) -> str:
    """The opening <a> tag of the palette answer that links to href ("" when there is none)."""
    tags = [tag for tag in re.findall(r"<a [^>]*>", body) if f'href="{href}"' in tag]
    return tags[0] if tags else ""


# --- Rows show the position and department; a typed word matches them too (folded, ranked last) ---


def test_person_rows_carry_position_and_department(listed: Employee) -> None:
    hr = _user("HR", "pal_row1")
    (hit,) = palette.people(hr, "Батын", TODAY)
    assert hit.position == "Нягтлан"  # the job the list shows: job_values in conftest
    assert hit.department == "Санхүү"


def test_position_and_department_are_searched_folded(listed: Employee) -> None:
    hr = _user("HR", "pal_row2")
    for query in ("нягтлан", "Нягтлан", "санхүү", "санхуу", "нягтлан батын", "батын санхүү"):
        assert [h.employee.pk for h in palette.people(hr, query, TODAY)] == [listed.pk], query
    assert palette.people(hr, "нягтлан хүний", TODAY) == []  # every word must match somewhere


def test_position_match_ranks_after_a_name_match(listed: Employee, actor: User, job_values: dict[str, Any]) -> None:
    _hire(actor, job_values, "УБ99180001", "Нягтланов", "Болд")  # family name starts with the typed word
    hr = _user("HR", "pal_row3")
    found = [h.employee.family_name for h in palette.people(hr, "нягтлан", TODAY)]
    assert found == ["Нягтланов", "Батын"]  # Батын matches only by position: it ranks last


def test_position_match_finds_only_people_the_user_may_see(
    listed: Employee, actor: User, job_values: dict[str, Any]
) -> None:
    _hire(actor, job_values, "УБ99180002", "Ганбат", "Бат")  # also a Нягтлан, but not the user's own record
    emp = _user("Employee", "pal_row4")
    link_login(listed, emp)
    assert [h.employee.pk for h in palette.people(emp, "нягтлан", TODAY)] == [listed.pk]


def test_position_hits_do_not_add_queries(listed: Employee, actor: User, job_values: dict[str, Any]) -> None:
    """The same queries whether one person or several are shown: the names are read in bulk, not per person."""
    hr = _user("HR", "pal_row5")
    palette.people(hr, "санхүү", TODAY)  # warm-up: permissions are loaded once
    with CaptureQueriesContext(connection) as few:
        one = palette.people(hr, "санхүү", TODAY)
    for i in range(3):
        _hire(actor, job_values, f"УБ{99181000 + i:08d}", "Нэмэх", f"Нэр{i}")
    with CaptureQueriesContext(connection) as many:
        several = palette.people(hr, "санхүү", TODAY)
    assert len(one) == 1 and len(several) == 4
    assert len(many.captured_queries) == len(few.captured_queries)


# --- Person actions: only for a single match, only with the rights, never for a person who has left ---


def _perm(codename: str, app: str) -> Permission:
    return Permission.objects.get(codename=codename, content_type__app_label=app)


def test_single_match_offers_leave_and_contract_actions(listed: Employee) -> None:
    hr = _user("HR", "pal_pa1")
    (hit,) = palette.people(hr, "Батын", TODAY)
    assert palette.person_actions(hr, hit) == [
        palette.Action("Чөлөө бүртгэх", f"/?popup=leave_add&employee={listed.pk}", True),
        palette.Action("Гэрээ сунгах / өөрчлөх", f"/?popup=event&employee={listed.pk}&event_type=contract", True),
    ]


def test_person_actions_follow_the_rights(listed: Employee) -> None:
    (hit,) = palette.people(_user("HR", "pal_pa2"), "Батын", TODAY)
    leave_only = _user("Employee", "pal_pa3")
    leave_only.user_permissions.add(_perm("record_leave", "leave"), _perm("view_leave", "leave"))
    contract_only = _user("Employee", "pal_pa4")
    contract_only.user_permissions.add(_perm("manage_employees", "macs"))
    nobody = _user("Employee", "pal_pa5")
    assert [a.title for a in palette.person_actions(leave_only, hit)] == ["Чөлөө бүртгэх"]
    assert [a.title for a in palette.person_actions(contract_only, hit)] == ["Гэрээ сунгах / өөрчлөх"]
    assert palette.person_actions(nobody, hit) == []


def test_no_person_actions_for_a_left_person(actor: User, job_values: dict[str, Any]) -> None:
    leaver = _hire(actor, job_values, "УБ99112288", "Цэвэг", "Нараа")
    record_signed(
        leaver,
        type="termination",
        effective=date(2026, 3, 1),
        changes={},
        salary=None,
        reason="",
        note="",
        by=actor,
        fired_reason=named(FiredReason, "Өөрийн хүсэлтээр"),
        order_number=next_order_number(),
    )
    hr = _user("HR", "pal_pa6")
    (hit,) = palette.people(hr, "Цэвэг", TODAY)
    assert palette.person_actions(hr, hit) == []


# The leave add pop-up with the employee chosen is a React pop-up now (`/?popup=leave_add&employee=<pk>`); the Django
# fragment test went with leave/views.py.


# --- Recent items: the empty box shows what the user opened last (the browser sends short refs, the server checks) ---


def test_recent_resolves_people_and_pages_in_the_sent_order(listed: Employee) -> None:
    hr = _user("HR", "pal_rec1")
    refs = [f"s:{paths.employees_today()}", f"p:{listed.pk}"]
    found = palette.recent(hr, refs, TODAY)
    assert [r.ref for r in found] == refs
    assert found[0].title == "Өнөөдөр" and found[0].url == paths.employees_today()
    assert found[0].person is None
    assert found[1].title == listed.full_name and found[1].url == f"/employees/{listed.pk}/"
    assert found[1].person is not None and found[1].person.employee.pk == listed.pk
    assert palette.recent(hr, [f"p:{listed.pk}", refs[0]], TODAY)[0].ref == f"p:{listed.pk}"  # order kept


def test_recent_drops_a_person_the_user_may_not_see(listed: Employee, actor: User, job_values: dict[str, Any]) -> None:
    other = _hire(actor, job_values, "УБ99200001", "Хориотой", "Бат")
    emp = _user("Employee", "pal_rec2")
    link_login(listed, emp)
    assert [r.ref for r in palette.recent(emp, [f"p:{other.pk}", f"p:{listed.pk}"], TODAY)] == [f"p:{listed.pk}"]


def test_recent_drops_a_page_the_user_lacks_the_right_for(listed: Employee) -> None:
    emp = _user("Employee", "pal_rec3")
    assert palette.recent(emp, [f"s:{paths.orders()}"], TODAY) == []  # needs macs.view_employees
    assert palette.recent(emp, ["s:/no/such/page/"], TODAY) == []  # not a screen at all


def test_recent_drops_a_person_with_no_hr_row(actor: User, job_values: dict[str, Any]) -> None:
    emp = history.hire(
        hire_values("УБ99200002") | {"family_name": "Нуудэлгүй"},
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=Decimal("2500000"),
        by=actor,
        order_number=next_order_number(),
    )
    EmployeeExt.objects.filter(employee=emp).delete()
    hr = _user("HR", "pal_rec4")
    assert palette.recent(hr, [f"p:{emp.pk}"], TODAY) == []


def test_recent_refs_drop_garbage_and_duplicates() -> None:
    assert palette.parse_refs("p:abc,x:1,,s:,p:-1,p:,s:nopath,p:7") == ["p:7"]
    assert palette.parse_refs("p:7,p:7,s:/leave/,s:/leave/") == ["p:7", "s:/leave/"]
    assert palette.parse_refs("p:" + "9" * 40) == []  # too long a number is not a pk
    assert palette.parse_refs("s:/" + "a" * 500) == []  # too long a path is not read


def test_recent_list_is_capped_at_five(listed: Employee) -> None:
    hr = _user("HR", "pal_rec5")
    screens_now = [f"s:{s.url}" for s in palette.screens(hr, "")]
    assert len(screens_now) >= 6  # the user really has more pages than the cap
    assert len(palette.parse_refs(",".join(screens_now))) == palette.RECENT_LIMIT == 5
    assert [r.ref for r in palette.recent(hr, screens_now[:5], TODAY)] == screens_now[:5]
    assert len(palette.recent(hr, screens_now[:6], TODAY)) == 6  # recent() itself does not cut; the parser does


def test_recent_query_count_does_not_grow_with_more_people(actor: User, job_values: dict[str, Any]) -> None:
    first = _hire(actor, job_values, "УБ99201001", "Олноор", "Нэр1")
    hr = _user("HR", "pal_rec12")
    palette.recent(hr, [f"p:{first.pk}"], TODAY)  # warm-up
    with CaptureQueriesContext(connection) as few:
        assert len(palette.recent(hr, [f"p:{first.pk}"], TODAY)) == 1
    others = [_hire(actor, job_values, f"УБ{99201010 + i:08d}", "Олноор", f"Нэр{i}") for i in range(4)]
    refs = [f"p:{first.pk}"] + [f"p:{e.pk}" for e in others]
    with CaptureQueriesContext(connection) as many:
        assert len(palette.recent(hr, refs, TODAY)) == 5
    assert len(many.captured_queries) == len(few.captured_queries)


# --- Context group: on an employee's page the empty box starts with that person's actions (the `from` path) ---


def test_current_is_the_visible_person_with_an_hr_row(
    listed: Employee, actor: User, job_values: dict[str, Any]
) -> None:
    hr = _user("HR", "pal_ctx9")
    hit = palette.current(hr, listed.pk, TODAY)
    assert hit is not None and hit.employee.pk == listed.pk and hit.left is False
    assert palette.current(hr, 999999, TODAY) is None  # no such person
    assert palette.current(_user("Employee", "pal_ctx10"), listed.pk, TODAY) is None  # not visible
    inactive = _user("HR", "pal_ctx11")
    inactive.is_active = False
    assert palette.current(inactive, listed.pk, TODAY) is None
    no_row = _hire(actor, job_values, "УБ99301400", "Нуудэлгүй", "Бат")
    EmployeeExt.objects.filter(employee=no_row).delete()
    assert palette.current(hr, no_row.pk, TODAY) is None  # no HR row, as the list shows it


def test_current_query_count_does_not_grow_with_more_people(actor: User, job_values: dict[str, Any]) -> None:
    first = _hire(actor, job_values, "УБ99301500", "Олноор", "Нэр1")
    hr = _user("HR", "pal_ctx12")
    palette.current(hr, first.pk, TODAY)  # warm-up
    with CaptureQueriesContext(connection) as few:
        assert palette.current(hr, first.pk, TODAY) is not None
    for i in range(4):
        _hire(actor, job_values, f"УБ{99301510 + i:08d}", "Олноор", f"Нэр{i}")
    with CaptureQueriesContext(connection) as many:
        assert palette.current(hr, first.pk, TODAY) is not None
    assert len(many.captured_queries) == len(few.captured_queries)


# --- Orders by number, and the date jump ---


def _numbered(emp: Employee, number: str, day: date | None) -> HrOrder:
    """Give the employee's hire order a number and a date (a hire makes it with neither)."""
    HrOrder.objects.filter(employee=emp).update(
        number=number, number_key=number.casefold(), date=day, state=OrderState.REGISTERED
    )
    return HrOrder.objects.get(employee=emp)


def test_order_is_found_by_its_number_with_or_without_the_sign(listed: Employee) -> None:
    hr = _user("HR", "pal_ord1")
    order = _numbered(listed, "12", date(2026, 3, 1))
    expected = palette.OrderHit(
        order.pk,
        f"№ 12 · {listed.full_name} · {OrderType.HIRED.label}",
        "2026-03-01",
        f"/?popup=order_detail&employee={listed.pk}&order={order.pk}",
    )
    for query in ("12", "№12", "№ 12", "№ 12 "):
        assert palette.orders(hr, query) == [expected], query
    assert palette.orders(hr, "№") == []  # the sign alone is no number
    assert palette.orders(hr, "13") == []


def test_order_is_not_found_without_the_register_right(listed: Employee) -> None:
    _numbered(listed, "12", date(2026, 3, 1))
    assert palette.orders(_user("Employee", "pal_ord2"), "12") == []
    linked = _user("Employee", "pal_ord3")
    link_login(listed, linked)  # the own order too: the register right decides, as on the register screen
    assert palette.orders(linked, "12") == []


def test_orders_are_newest_first_and_an_undated_one_is_last(
    listed: Employee, actor: User, job_values: dict[str, Any]
) -> None:
    hr = _user("HR", "pal_ord4")
    old = _numbered(listed, "5", date(2026, 1, 9))
    new = _numbered(_hire(actor, job_values, "УБ99300001", "Тушаалын", "Нэг"), "5", date(2026, 6, 1))
    undated = _numbered(_hire(actor, job_values, "УБ99300002", "Тушаалын", "Хоёр"), "5", None)
    assert [h.pk for h in palette.orders(hr, "5")] == [new.pk, old.pk, undated.pk]


def test_at_most_five_orders_are_listed(actor: User, job_values: dict[str, Any]) -> None:
    hr = _user("HR", "pal_ord5")
    orders = [
        _numbered(_hire(actor, job_values, f"УБ{99310000 + i:08d}", "Тоо", f"Нэр{i}"), "7", date(2026, 1, 1 + i))
        for i in range(7)
    ]
    found = palette.orders(hr, "7")
    assert len(found) == palette.ORDER_LIMIT == 5
    assert [h.pk for h in found] == [o.pk for o in reversed(orders[2:])]  # the five newest


def test_order_query_count_does_not_grow_with_more_orders(
    listed: Employee, actor: User, job_values: dict[str, Any]
) -> None:
    hr = _user("HR", "pal_ord6")
    _numbered(listed, "8", date(2026, 2, 2))
    palette.orders(hr, "8")  # warm-up: the user's permissions are loaded once, on first use
    with CaptureQueriesContext(connection) as few:
        assert len(palette.orders(hr, "8")) == 1
    for i in range(6):
        _numbered(_hire(actor, job_values, f"УБ{99320000 + i:08d}", "Тоо", f"Нэр{i}"), "8", date(2026, 3, 1 + i))
    with CaptureQueriesContext(connection) as many:
        assert len(palette.orders(hr, "8")) == palette.ORDER_LIMIT
    assert len(many.captured_queries) == len(few.captured_queries)


def test_a_typed_date_or_month_offers_that_months_calendar(listed: Employee) -> None:
    hr = _user("HR", "pal_dt1")
    link = palette.Screen("Багийн хуанли · 2026-03", f"{paths.leave_calendar()}?month=2026-03")
    assert palette.screens(hr, "2026-03-05") == [link]
    assert palette.screens(hr, "2026-03") == [link]
    assert palette.screens(hr, "2026-03-05 2026-03") == [link]  # one row per month


@pytest.mark.parametrize("query", ["2026-13-40", "2026-13", "2026-00", "2026-02-30", "1899-12", "2101-01", "2026-3"])
def test_an_invalid_date_or_month_offers_nothing(listed: Employee, query: str) -> None:
    assert palette.screens(_user("HR", "pal_dt2"), query) == []


def test_the_date_jump_needs_the_leave_right(listed: Employee) -> None:
    assert palette.screens(_user("Employee", "pal_dt3"), "2026-03-05") == []


# --- Highlight: the typed letters inside a row's text (folded like the search, positions kept) ---


def test_highlight_plain_text_marks_the_typed_word() -> None:
    assert palette.highlight("Батын Сараа", ["сараа"]) == [("Батын ", False), ("Сараа", True)]


def test_highlight_reads_folded_letters_and_keeps_the_original_text() -> None:
    assert palette.highlight("Өнөрболд", ["онорболд"]) == [("Өнөрболд", True)]  # ө typed as о
    assert palette.highlight("Өнөрболд", ["нор"]) == [("Ө", False), ("нөр", True), ("болд", False)]  # ө in the text


def test_highlight_ignores_case() -> None:
    assert palette.highlight("ANNA", ["nna"]) == [("A", False), ("NNA", True)]


def test_highlight_marks_every_typed_word() -> None:
    assert palette.highlight("Батын Сараа", ["бат", "сар"]) == [
        ("Бат", True),
        ("ын ", False),
        ("Сар", True),
        ("аа", False),
    ]


def test_highlight_merges_overlapping_matches() -> None:
    assert palette.highlight("abcd", ["ab", "bc"]) == [("abc", True), ("d", False)]


def test_highlight_merges_adjacent_matches() -> None:
    assert palette.highlight("abcd", ["ab", "cd"]) == [("abcd", True)]


def test_highlight_with_no_words_or_no_text() -> None:
    assert palette.highlight("Батын", []) == [("Батын", False)]
    assert palette.highlight("Батын", [""]) == [("Батын", False)]
    assert palette.highlight("", ["бат"]) == []


def test_highlight_pieces_always_join_back_to_the_text() -> None:
    text = "Өнөрболд Түмэн-Очир <b>x</b>"
    for words in (["он"], ["тум", "очир"], ["ө", "у", "б"], ["zz"]):
        pieces = palette.highlight(text, words)
        assert "".join(segment for segment, _ in pieces) == text
        assert all(segment for segment, _ in pieces)  # no empty pieces


def test_highlight_never_misaligns_after_a_letter_whose_fold_changes_length() -> None:
    """ß folds to two letters, so it is never matched and the letters after it still line up."""
    assert palette.highlight("ßa", ["ss"]) == [("ßa", False)]
    assert palette.highlight("ßab", ["ab"]) == [("ß", False), ("ab", True)]


# --- Icons, initials and the selected-row marker ---


def test_initials_are_the_first_letters_of_family_and_given_name() -> None:
    assert palette.PersonHit(Employee(family_name="батын", given_name="сараа"), False, "", "").initials == "БС"
    assert palette.PersonHit(Employee(family_name=None, given_name=""), False, "", "").initials == ""


def test_screen_kind_is_calendar_only_for_the_team_calendar(listed: Employee) -> None:
    hr = _user("HR", "pal_icon1")
    (calendar,) = palette.screens(hr, "хуанли")
    assert calendar.kind == "calendar"
    (leave,) = [s for s in palette.screens(hr, "чөлөө") if s.title == "Чөлөө, амралт"]
    assert leave.kind == "page"
    (month,) = palette.screens(hr, "2026-03")
    assert month.kind == "calendar"


# --- The pop-up's look (2026-10-27): shell, footer hint, group headers, empty state, phone rows ---


# --- Scale: people are filtered in the database first; the true total and «show all» (up to PEOPLE_MORE_LIMIT) ---


def _rows_built(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Records how many employees `people` builds list rows for (the expensive Python step)."""
    sizes: list[int] = []
    real = listing.employee_rows

    def counting(qs: Any, today: date) -> Any:
        rows = real(qs, today)
        sizes.append(len(rows))
        return rows

    monkeypatch.setattr("employees.palette.employee_rows", counting)
    return sizes


def test_people_build_rows_only_for_database_candidates(
    actor: User, job_values: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = _hire(actor, job_values, "УБ99190001", "Өлзийсайхан", "Нэр")
    for i in range(4):
        _hire(actor, job_values, f"УБ{99190100 + i:08d}", "Бусад", f"Нэр{i}")
    hr = _user("HR", "pal_scale1")
    sizes = _rows_built(monkeypatch)
    assert [h.employee.pk for h in palette.people(hr, "олзийсайхан", TODAY)] == [target.pk]  # folded in SQL too
    assert sizes == [1]  # the four others were never loaded
    assert palette.people(hr, "zzzqq", TODAY) == []
    assert sizes[-1] == 0


def test_people_sql_filter_folds_capitals_and_mongolian_letters(actor: User, job_values: dict[str, Any]) -> None:
    emp = _hire(actor, job_values, "УБ99190002", "ӨНӨРБАЯР", "ҮҮРЦАЙХ")
    Employee.objects.filter(pk=emp.pk).update(code="AB-7")
    hr = _user("HR", "pal_scale2")
    for query in ("онорбаяр", "Өнөрбаяр", "уурцайх", "ҮҮРЦАЙХ", "ab-7", "AB-7"):
        assert [h.employee.pk for h in palette.people(hr, query, TODAY)] == [emp.pk], query


def test_people_sql_filter_keeps_wildcards_literal(actor: User, job_values: dict[str, Any]) -> None:
    emp = _hire(actor, job_values, "УБ99190003", "Хувь%нэр", "Нэр")
    _hire(actor, job_values, "УБ99190004", "Хувьнэр", "Нэр")
    hr = _user("HR", "pal_scale3")
    assert [h.employee.pk for h in palette.people(hr, "хувь%", TODAY)] == [emp.pk]
    assert palette.people(hr, "х_вь", TODAY) == []


def test_people_match_a_legacy_row_by_its_macs_position(actor: User) -> None:
    """A person with no HR job history shows the MACS position; the database filter must not drop them."""
    position = macs_writes.save_position("Зөөгч")
    emp = Employee.objects.create(given_name="Легаси", family_name="Хуучин", position=position)
    ensure_ext(emp)
    hr = _user("HR", "pal_scale4")
    hits = palette.people(hr, "зоогч", TODAY)
    assert [h.employee.pk for h in hits] == [emp.pk] and hits[0].position == "Зөөгч"


def test_people_do_not_match_a_past_position(actor: User, job_values: dict[str, Any]) -> None:
    """A word that matches only an old job (not the one the list shows) finds nothing: the Python check still runs."""
    emp = _hire(actor, job_values, "УБ99190005", "Шилжсэн", "Нэр")
    manager = macs_writes.save_position("Менежер")
    history.change_job(
        emp, effective=date(2026, 6, 1), changes={"position": manager}, change_type="correction", note="", by=actor
    )
    hr = _user("HR", "pal_scale5")
    assert [h.employee.pk for h in palette.people(hr, "менежер", TODAY)] == [emp.pk]  # control: today's job
    assert palette.people(hr, "нягтлан шилжсэн", TODAY) == []


def test_find_people_returns_the_true_total(actor: User, job_values: dict[str, Any]) -> None:
    for i in range(10):
        _hire(actor, job_values, f"УБ{99191000 + i:08d}", "Нийт", f"Нэр{i}")
    hr = _user("HR", "pal_scale6")
    hits, total = palette.find_people(hr, "нийт", TODAY)
    assert (len(hits), total) == (palette.PEOPLE_LIMIT, 10)
    hits, total = palette.find_people(hr, "нийт", TODAY, limit=palette.PEOPLE_MORE_LIMIT)
    assert (len(hits), total) == (10, 10)
    assert [h.employee.given_name for h in hits] == [f"Нэр{i}" for i in range(10)]


# --- Entries for the features added after the palette: My page, leave requests, logs, import, admin, saved views ---


def _approval_on() -> None:
    LeaveSettings.objects.update_or_create(pk=1, defaults={"approval1_manager": True})  # one step: approval is on


def _fresh(user: User) -> User:
    """The same login read again: rights and palette rules are kept on the user object for one request."""
    return User.objects.get(pk=user.pk)


def test_my_page_is_offered_only_to_a_user_with_an_own_record(listed: Employee) -> None:
    staff = _user("Employee", "pal_new1")
    assert "Миний хуудас" not in [s.title for s in palette.screens(staff, "")]
    link_login(listed, staff)
    staff = _fresh(staff)
    screens = palette.screens(staff, "")
    assert screens[0] == palette.Screen("Миний хуудас", paths.me())  # their home page comes first
    assert palette.screens(staff, "миний хуудас") == [palette.Screen("Миний хуудас", paths.me())]
    hr = _user("HR", "pal_new1b")
    link_login(_hire_simple(), hr)
    titles = [s.title for s in palette.screens(_fresh(hr), "")]
    assert titles[:2] == ["Өнөөдөр", "Миний хуудас"]  # HR's home page stays first


def test_requests_screen_follows_the_top_bar_rule(listed: Employee) -> None:
    hr = _user("HR", "pal_new2")
    staff = _user("Employee", "pal_new3")
    requests = palette.Screen("Хүсэлт", paths.leave_requests())
    assert requests not in palette.screens(hr, "")  # approval is off and nothing waits
    _approval_on()
    hr, staff = _fresh(hr), _fresh(staff)
    assert requests in palette.screens(hr, "")  # may view leave
    titles = [s.title for s in palette.screens(hr, "")]
    assert titles.index("Чөлөө, амралт") < titles.index("Хүсэлт") < titles.index("Багийн хуанли")
    assert requests not in palette.screens(staff, "")  # nothing to decide and may not view leave


def test_request_leave_action_needs_own_record_right_and_approval(listed: Employee) -> None:
    staff = _user("Employee", "pal_new4")
    link_login(listed, staff)
    ask = palette.Action("Чөлөө хүсэх", "/?popup=leave_request", True)
    assert ask not in palette.actions(staff, "")  # approval off
    _approval_on()
    staff = _fresh(staff)
    assert ask in palette.actions(staff, "")
    assert palette.actions(staff, "хүсэх") == [ask]
    no_record = _user("Employee", "pal_new5")
    assert ask not in palette.actions(no_record, "")
    hr = _user("HR", "pal_new6")
    link_login(_hire_simple(), hr)
    assert hr.has_perm("leave.request_own_leave") == (ask in palette.actions(hr, ""))


def _hire_simple() -> Employee:
    emp = Employee.objects.create(given_name="Өөр", family_name="Хүн")
    ensure_ext(emp)
    return emp


def test_logs_are_offered_by_their_own_rights(listed: Employee) -> None:
    hr = _user("HR", "pal_new7")
    auditor = _user("Auditor", "pal_new8")
    employee_log = palette.Screen("Ажилтны аудит", paths.logs_employee())
    system_log = palette.Screen("Системийн аудит", paths.logs_system())
    assert employee_log in palette.screens(hr, "")
    assert (system_log in palette.screens(hr, "")) == hr.has_perm("accounts.view_audit")
    # The employees screen is the staff-list report: only who may open that report is offered it.
    assert palette.screens(auditor, "") == [
        palette.Screen("Миний даалгавар", paths.checklists_mine()),
        system_log,
    ]
    assert palette.screens(auditor, "аудит") == [system_log]


def test_import_and_admin_need_their_rights(listed: Employee) -> None:
    hr = _user("HR", "pal_new9")
    accountant = _user("Accountant", "pal_new10")
    assert [a.title for a in palette.actions(hr, "импорт")] == ["Ажилтан импортлох"]
    assert palette.actions(accountant, "импорт") == []
    admin_page = palette.Screen("Админ хэсэг", "/admin-app/")
    assert admin_page not in palette.screens(hr, "админ")
    hr.is_staff = True
    hr.save(update_fields=["is_staff"])
    assert admin_page in palette.screens(hr, "админ")
    assert admin_page not in palette.screens(hr, "")  # found by a typed word only


def test_list_meanings_page_is_a_deep_page(listed: Employee) -> None:
    admin = _user("Admin", "pal_new11")
    hr = _user("HR", "pal_new12")
    meaning = palette.Screen("Утгын холбоо", paths.lists_meaning())
    assert (meaning in palette.screens(admin, "утгын")) == admin.has_perm("lists.manage_lists")
    assert (meaning in palette.screens(hr, "утгын")) == hr.has_perm("lists.manage_lists")
    assert meaning not in palette.screens(admin, "")


def test_saved_report_views_are_found_by_name_or_report_title(listed: Employee) -> None:
    hr = _user("HR", "pal_new13")
    report = next(r for r in REPORTS.values() if r.saved_views and can_open(hr, r))
    SavedView.objects.create(report=report.key, name="Санхүүгийнхэн", query="department=1")
    SavedView.objects.create(report=report.key, name="Хоосон", query="")
    base = paths.report(report.key)
    first = palette.Screen(f"Тайлан · {report.title} · Санхүүгийнхэн", f"{base}?department=1")
    assert first in palette.screens(hr, "санхуугийнхэн")  # folded
    # an empty query must open the plain view; the bare address would open the report's default view instead
    assert palette.Screen(f"Тайлан · {report.title} · Хоосон", f"{base}?view=plain") in palette.screens(hr, "хоосон")
    assert first not in palette.screens(hr, "")


def test_saved_views_of_a_report_the_user_may_not_open_are_hidden(listed: Employee) -> None:
    staff = _user("Employee", "pal_new14")
    report = next(r for r in REPORTS.values() if r.saved_views)
    assert not can_open(staff, report)
    SavedView.objects.create(report=report.key, name="Нууцхан", query="")
    assert palette.screens(staff, "нууцхан") == []


# --- Guard: an entry is offered only when its page opens for that user ---


def _offered(user: User) -> list[tuple[str, str, bool]]:
    """Every page and quick action the palette can offer the user, typed-word entries included: (title, URL, pop-up)."""
    entries = [(s.title, s.url, False) for s in palette._matching(user, [], palette._CATALOGUE + palette._DEEP)]
    entries += [(s.title, s.url, False) for s in palette._report_screens(user, [])]
    entries += [(s.title, s.url, False) for s in palette._list_screens(user, [])]
    entries += [(s.title, s.url, False) for s in palette._saved_view_screens(user, [])]
    entries += [(a.title, a.url, a.modal) for a in palette.actions(user, "")]
    return entries
