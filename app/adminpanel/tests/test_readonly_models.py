"""Read-only admin lists for the four models that only services write: macs.Employee, employees.JobRecord,
employees.SalaryRecord and employees.ActivityEntry. Their rights come from adminpanel.rules (add, change and delete are
always refused, even for a superuser); the salary list needs the view right on SalaryRecord. The login password
(loginpass) is never listed, searched or shown."""

from datetime import date
from decimal import Decimal

import pytest
from accounts import roles
from accounts.models import AccessScope, User
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.http import Http404
from django.test.utils import CaptureQueriesContext
from employees import history_range
from employees.models import ActivityEntry, ActivityKind, ChangeType, Department, JobRecord, Position, SalaryRecord
from macs.models import Branch, Employee

from adminpanel import rules
from adminpanel.registry import SPECS
from adminpanel.rights import spec_for
from adminpanel.service import base_queryset, list_page, load_form, save_form

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
SLUGS = ("employees", "job-records", "salary-records", "activity-log")


def _user(name: str, perms: tuple[str, ...] = (), superuser: bool = False, group: str | None = None) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=True)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    for right in perms:
        app, codename = right.split(".")
        user.user_permissions.add(Permission.objects.get(content_type__app_label=app, codename=codename))
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture
def hr_user() -> User:
    # HR holds the view rights of the employee and job lists only: not the activity log (admin role only) and not the
    # salary list (the pay right is needed too).
    return _user("readonly_models_hr", perms=("macs.view_employee", "macs.view_employees", "employees.view_jobrecord"))


@pytest.fixture
def salary_user() -> User:
    return _user(
        "readonly_models_salary",
        perms=("employees.view_salaryrecord", "macs.view_salary", "macs.view_employees"),
    )


@pytest.fixture
def admin_user() -> User:
    return _user(
        "readonly_models_admin",
        perms=("employees.view_activityentry", "macs.view_employees"),
        group=roles.ADMIN,
    )


@pytest.fixture
def superuser() -> User:
    return _user("readonly_models_super", superuser=True)


@pytest.fixture
def employee() -> Employee:
    branch = Branch.objects.create(name="Төв салбар")
    return Employee.objects.create(
        family_name="Батын",
        given_name="Сараа",
        register_no="УБ11223344",
        birth_date=date(1999, 11, 22),
        branch=branch,
        department=Department.objects.create(name="Санхүү"),
        loginpass="old-program-secret",
    )


def _job(employee: Employee, start: date, end: date | None = None) -> JobRecord:
    return JobRecord.objects.create(
        employee=employee,
        **history_range.span_kwargs(start, end),
        position=Position.objects.get_or_create(name="Нягтлан")[0],
        department=Department.objects.get_or_create(name="Санхүү")[0],
        employee_type="full_time",
        status="active",
        contract_type="open_ended",
        change_type=ChangeType.HIRE,
    )


def test_slugs_registered() -> None:
    for slug in SLUGS:
        assert slug in SPECS
    assert SPECS["employees"].group == SPECS["job-records"].group == "Ажилтны өгөгдөл"
    assert SPECS["salary-records"].group == SPECS["activity-log"].group == "Ажилтны өгөгдөл"


def test_list_page_loads_for_hr(hr_user: User, admin_user: User, employee: Employee) -> None:
    _job(employee, date(2020, 1, 1))
    ActivityEntry.objects.create(employee=employee, kind=ActivityKind.NOTE, message="Тэмдэглэл")

    people = list_page(hr_user, "employees")
    assert people["total"] == 1
    assert people["rows"][0]["cells"][1] == "Батын"  # family name
    assert people["searchable"] is True
    assert list_page(hr_user, "employees", q="Сараа")["total"] == 1

    jobs = list_page(hr_user, "job-records")
    assert jobs["total"] == 1
    assert jobs["rows"][0]["cells"][0] == str(employee)  # a foreign key shows the employee, not its id

    log = list_page(admin_user, "activity-log")
    assert log["total"] == 1
    assert log["rows"][0]["cells"][2] == ActivityKind.NOTE.label  # the action shows its label


def test_list_rows_are_newest_first(hr_user: User, employee: Employee) -> None:
    _job(employee, date(2019, 1, 1), date(2019, 12, 31))
    newest = _job(employee, date(2024, 1, 1))
    assert list_page(hr_user, "job-records")["rows"][0]["id"] == newest.pk


def test_salary_records_hidden_without_permission(hr_user: User) -> None:
    with pytest.raises(Http404):
        spec_for(hr_user, "salary-records", "view")
    with pytest.raises(Http404):
        list_page(hr_user, "salary-records")


def test_salary_records_listed_with_permission(salary_user: User, employee: Employee) -> None:
    SalaryRecord.objects.create(
        employee=employee,
        start_date=date(2021, 1, 1),
        base_salary=Decimal("1500000.00"),
        change_type=ChangeType.HIRE,
    )
    body = list_page(salary_user, "salary-records")
    assert body["total"] == 1
    assert "1500000" in body["rows"][0]["cells"][1]
    assert body["rows"][0]["cells"][0] == str(employee)


def test_no_loginpass_exposed(hr_user: User, employee: Employee) -> None:
    for slug in SLUGS:
        spec = SPECS[slug]
        assert "loginpass" not in spec.fields
        assert "loginpass" not in spec.columns
        assert "loginpass" not in spec.search
    out = load_form(hr_user, "employees", employee.pk)
    assert "loginpass" not in [field["name"] for field in out["fields"]]
    assert "old-program-secret" not in str(out)
    assert "loginpass" not in [column["name"] for column in list_page(hr_user, "employees")["columns"]]
    assert "old-program-secret" not in str(list_page(hr_user, "employees"))


def test_read_only_row_shows_text_and_no_save(hr_user: User, employee: Employee) -> None:
    job = _job(employee, date(2020, 1, 1))
    out = load_form(hr_user, "job-records", job.pk)
    assert out["can_change"] is False
    assert out["can_delete"] is False
    fields = {field["name"]: field for field in out["fields"]}
    assert all(field["readonly"] for field in out["fields"])
    assert fields["employee"]["value"] == str(employee)


def test_change_is_refused(superuser: User, employee: Employee) -> None:
    job = _job(employee, date(2020, 1, 1))
    salary = SalaryRecord.objects.create(
        employee=employee, start_date=date(2021, 1, 1), base_salary=Decimal("10.00"), change_type=ChangeType.HIRE
    )
    entry = ActivityEntry.objects.create(employee=employee, kind=ActivityKind.NOTE, message="Текст")
    targets = {
        "employees": employee.pk,
        "job-records": job.pk,
        "salary-records": salary.pk,
        "activity-log": entry.pk,
    }
    for slug, pk in targets.items():
        assert load_form(superuser, slug, pk)["can_change"] is False
        with pytest.raises(PermissionDenied):
            save_form(superuser, slug, pk, {})
        with pytest.raises(PermissionDenied):
            save_form(superuser, slug, None, {})
        with pytest.raises(PermissionDenied):
            load_form(superuser, slug, None)


def test_salary_needs_the_pay_right_as_well_as_the_model_permission() -> None:
    """The default Django view permission alone is refused; the pay right (macs.view_salary) alone is refused too."""
    default_only = _user("readonly_models_default_only", perms=("employees.view_salaryrecord",))
    pay_only = _user("readonly_models_pay_only", perms=("macs.view_salary",))
    both = _user("readonly_models_both", perms=("employees.view_salaryrecord", "macs.view_salary"))
    rule = rules.RULES[SalaryRecord]
    assert rule.view(default_only, None) is False
    assert rule.module(default_only, None) is False
    with pytest.raises(Http404):
        spec_for(default_only, "salary-records", "view")
    with pytest.raises(Http404):
        list_page(default_only, "salary-records")
    assert rule.view(pay_only, None) is False
    assert rule.view(both, None) is True
    assert rule.module(both, None) is True
    assert spec_for(both, "salary-records", "view") is SPECS["salary-records"]


def test_activity_log_needs_the_admin_role(admin_user: User) -> None:
    """A user holding the default view permission of ActivityEntry is refused unless he is an admin (superuser or the
    Admin group). An HR-group user with the permission is refused: the rows are personal and sensitive."""
    hr_with_perm = _user("readonly_models_hr_activity", perms=("employees.view_activityentry",), group=roles.HR)
    rule = rules.RULES[ActivityEntry]
    assert rule.view(hr_with_perm, None) is False
    assert rule.module(hr_with_perm, None) is False
    with pytest.raises(Http404):
        spec_for(hr_with_perm, "activity-log", "view")
    with pytest.raises(Http404):
        list_page(hr_with_perm, "activity-log")
    assert rule.view(admin_user, None) is True
    assert spec_for(admin_user, "activity-log", "view") is SPECS["activity-log"]


def test_loginpass_is_never_read_from_the_database(
    hr_user: User, salary_user: User, admin_user: User, employee: Employee
) -> None:
    """No SQL statement of the list or of the form of any of the four models selects loginpass: the employee row is
    read with its foreign key, and the field is deferred (directly for the employees list, through employee__ for the
    three records)."""
    job = _job(employee, date(2020, 1, 1))
    salary = SalaryRecord.objects.create(
        employee=employee, start_date=date(2021, 1, 1), base_salary=Decimal("10.00"), change_type=ChangeType.HIRE
    )
    entry = ActivityEntry.objects.create(employee=employee, kind=ActivityKind.NOTE, message="Текст")
    cases = [
        (hr_user, "employees", employee.pk),
        (hr_user, "job-records", job.pk),
        (salary_user, "salary-records", salary.pk),
        (admin_user, "activity-log", entry.pk),
    ]
    for user, slug, pk in cases:
        with CaptureQueriesContext(connection) as listing:
            list_page(user, slug)
        with CaptureQueriesContext(connection) as form:
            load_form(user, slug, pk)
        assert listing.captured_queries and form.captured_queries, f"{slug}: the check must see its queries"
        statements = [query["sql"] for query in listing.captured_queries + form.captured_queries]
        assert not [sql for sql in statements if "loginpass" in sql], slug


@pytest.fixture
def two_branches() -> tuple[Branch, Branch]:
    return Branch.objects.create(name="Хойд салбар"), Branch.objects.create(name="Өмнөд салбар")


def test_person_scope_limits_the_four_lists_and_forms(two_branches: tuple[Branch, Branch]) -> None:
    """An HR user limited to the north branch sees only the north people's rows, and a row about a south person is a
    404 in the form. The admin role is never limited, so the admin sees both branches."""
    north, south = two_branches
    emp_north = Employee.objects.create(family_name="Хойд", given_name="Ажилтан", branch=north)
    emp_south = Employee.objects.create(family_name="Өмнөд", given_name="Ажилтан", branch=south)
    job_north, job_south = _job(emp_north, date(2020, 1, 1)), _job(emp_south, date(2020, 1, 1))
    sal_north = SalaryRecord.objects.create(
        employee=emp_north, start_date=date(2021, 1, 1), base_salary=Decimal("1.00"), change_type=ChangeType.HIRE
    )
    sal_south = SalaryRecord.objects.create(
        employee=emp_south, start_date=date(2021, 1, 1), base_salary=Decimal("2.00"), change_type=ChangeType.HIRE
    )
    entry_north = ActivityEntry.objects.create(employee=emp_north, kind=ActivityKind.NOTE, message="Хойд")
    entry_south = ActivityEntry.objects.create(employee=emp_south, kind=ActivityKind.NOTE, message="Өмнөд")

    hr = _user(
        "readonly_scope_hr",
        perms=(
            "macs.view_employee",
            "macs.view_employees",
            "employees.view_jobrecord",
            "employees.view_salaryrecord",
            "macs.view_salary",
        ),
        group=roles.HR,
    )
    AccessScope.objects.create(user=hr, limited=True, branch_ids=[north.pk])
    hr = User.objects.get(pk=hr.pk)  # fresh scope cache

    assert [row["id"] for row in list_page(hr, "employees")["rows"]] == [emp_north.pk]
    assert [row["id"] for row in list_page(hr, "job-records")["rows"]] == [job_north.pk]
    assert [row["id"] for row in list_page(hr, "salary-records")["rows"]] == [sal_north.pk]
    # The activity log is admin only, so the HR user is refused there; the scope filter itself is checked directly.
    with pytest.raises(Http404):
        list_page(hr, "activity-log")
    scoped_log = base_queryset(SPECS["activity-log"], hr)
    assert list(scoped_log.values_list("pk", flat=True)) == [entry_north.pk]
    assert entry_south.pk not in scoped_log.values_list("pk", flat=True)

    assert load_form(hr, "employees", emp_north.pk)["id"] == emp_north.pk
    with pytest.raises(Http404):
        load_form(hr, "employees", emp_south.pk)
    with pytest.raises(Http404):
        load_form(hr, "job-records", job_south.pk)
    with pytest.raises(Http404):
        load_form(hr, "salary-records", sal_south.pk)

    admin = _user(
        "readonly_scope_admin",
        perms=(
            "macs.view_employee",
            "macs.view_employees",
            "employees.view_jobrecord",
            "employees.view_activityentry",
        ),
        group=roles.ADMIN,
    )
    assert len(list_page(admin, "employees")["rows"]) == 2
    assert len(list_page(admin, "job-records")["rows"]) == 2
    assert len(list_page(admin, "activity-log")["rows"]) == 2
    assert load_form(admin, "job-records", job_south.pk)["id"] == job_south.pk
