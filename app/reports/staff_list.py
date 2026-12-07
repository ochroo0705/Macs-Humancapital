"""The staff list («Ажилчдын жагсаалт»): everyone who has worked here, with the columns the user may see."""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Any

from accounts.models import User
from config import paths
from django.db.models import QuerySet
from django.utils import timezone
from employees import access, listing
from employees.models import JobStatus, ext_of
from employees.services.order_register import age_on
from macs.models import AddressRow, BirthPlace, ContactRow, Department, Employee, Position

from reports.column_filters import COLUMN_FILTERS
from reports.filters import NO_WORKING_STATE, Filters
from reports.rules import Group, Rule, dump_rules
from reports.starter import rule_template, soon_template, view_template
from reports.table import usable_filters
from reports.types import Column, Report

PERSONAL = "macs.view_personal"  # register number, birth date, phones, address and family facts
SALARY = "macs.view_salary"  # salary, insurance and bank

GROUP_NAME = "Нэр, үнэмлэх"
GROUP_JOB = "Ажил"
GROUP_CONTRACT = "Гэрээ"
GROUP_INSURANCE = "Даатгал, банк"
GROUP_CONTACT = "Холбоо барих"
GROUP_PERSONAL = "Хувийн"
GROUP_SALARY = "Цалин"

DEFAULT_COLUMNS = ("code", "name", "department", "position", "first_hire_date", "work_phone")

# Every foreign key the columns read, so one query loads the rows (`ext` is the HR row).
EMPLOYEE_FKS = (
    "branch",
    "department",
    "position",
    "ext",
    "nationality",
    "citizenship",
    "social_origin",
    "marital_status",
    "housing_condition",
    "car_ownership",
    "clothing_size",
    "shoe_size",
    "elected_position",
    "education_level",
    "academic_degree",
    "bank",
    "insured_category",
)


@dataclass(frozen=True)
class StaffRow:
    row: listing.Row  # the job and state on the day (listing.row_for)
    address: str  # "" unless the address column is shown
    birthplace: str  # "" unless the birthplace column is shown
    salary: Decimal | None  # today's base salary; read only when the salary column is shown
    as_of: date  # the day the row is read for; ages and years count to it
    contacts: str = ""  # "" unless the contacts column is shown: the emergency contacts joined with «; »


def _detail_url(s: StaffRow) -> str:
    return paths.employee(s.row.employee.pk)


def _name(obj: Any) -> str | None:
    """The name of a code-list value (a nationality, a bank…); None when the employee has none."""
    return obj.name if obj is not None else None


def _job_department(s: StaffRow) -> str | None:
    job = s.row.job
    return job.department.name if job is not None and job.department_id is not None else None


def _job_pk(s: StaffRow) -> int | None:
    """The id of the job record the row shows: the department and position cells correct that record."""
    return s.row.job.pk if s.row.job is not None else None


def _job_position(s: StaffRow) -> str | None:
    job = s.row.job
    return job.position.name if job is not None and job.position_id is not None else None


def _probation_end(s: StaffRow) -> date | None:
    ext = ext_of(s.row.employee)
    return ext.probation_end if ext is not None else None


def _bracket(age: int | None) -> str | None:
    from reports.survey_common import bracket  # survey_common imports this module

    return bracket(age)


def _contact_text(c: ContactRow) -> str:
    """One emergency contact as «<type>: <value> (<name>, <relative>)». Empty parts are left out."""
    kind: Any = c.contact_type
    head = ": ".join(part for part in (kind.name, c.value) if part)
    who = ", ".join(part for part in (c.name, c.relative) if part)
    return " ".join(part for part in (head, f"({who})" if who else "") if part)


COLUMNS: tuple[Column, ...] = (
    Column(key="code", label="Код", value=lambda s: s.row.employee.code, group=GROUP_NAME),
    Column(
        key="name",
        label="Ажилтан",
        value=lambda s: s.row.employee.full_name,
        group=GROUP_NAME,
        href=_detail_url,
    ),
    Column(
        key="clan_name",
        edit="clan_name",
        label="Ургийн овог",
        value=lambda s: s.row.employee.clan_name,
        group=GROUP_NAME,
        needs=PERSONAL,
    ),
    Column(
        key="register_no",
        edit="register_no",
        label="Регистрийн дугаар",
        value=lambda s: s.row.employee.register_no,
        group=GROUP_NAME,
        needs=PERSONAL,
    ),
    Column(
        key="passport_no",
        edit="passport_no",
        label="Иргэний үнэмлэх / паспорт",
        value=lambda s: s.row.employee.passport_no,
        group=GROUP_NAME,
        needs=PERSONAL,
    ),
    Column(
        key="birth_date",
        edit="birth_date",
        label="Төрсөн огноо",
        value=lambda s: s.row.employee.birth_date,
        group=GROUP_NAME,
        needs=PERSONAL,
        kind="date",
    ),
    Column(
        key="bracket",
        label="Насны бүлэг",
        value=lambda s: _bracket(age_on(s.row.employee.birth_date, s.as_of)),
        group=GROUP_NAME,
        needs=PERSONAL,
    ),
    Column(
        key="age",
        label="Нас",
        value=lambda s: age_on(s.row.employee.birth_date, s.as_of),
        group=GROUP_NAME,
        needs=PERSONAL,
        numeric=True,
        kind="number",
    ),
    Column(
        key="gender",
        edit="gender",
        label="Хүйс",
        value=lambda s: s.row.employee.get_gender_display(),
        group=GROUP_NAME,
        needs=PERSONAL,
    ),
    Column(
        key="nationality",
        edit="nationality",
        label="Үндэс угсаа",
        value=lambda s: _name(s.row.employee.nationality),
        group=GROUP_NAME,
        needs=PERSONAL,
    ),
    Column(
        key="citizenship",
        edit="citizenship",
        label="Иргэншил",
        value=lambda s: _name(s.row.employee.citizenship),
        group=GROUP_NAME,
        needs=PERSONAL,
    ),
    Column(key="birthplace", label="Төрсөн газар", value=lambda s: s.birthplace, group=GROUP_NAME, needs=PERSONAL),
    Column(
        key="social_origin",
        edit="social_origin",
        label="Нийгмийн гарал",
        value=lambda s: _name(s.row.employee.social_origin),
        group=GROUP_NAME,
        needs=PERSONAL,
    ),
    Column(
        key="state",
        label="Төлөв",
        value=lambda s: listing.STATE_LABELS.get(s.row.state, ""),
        group=GROUP_JOB,
    ),
    Column(key="branch", label="Салбар", value=lambda s: _name(s.row.employee.branch), group=GROUP_JOB),
    Column(
        key="department",
        label="Хэлтэс",
        value=_job_department,
        group=GROUP_JOB,
        correct="department",
        correct_record=_job_pk,
    ),
    Column(
        key="position",
        label="Албан тушаал",
        value=_job_position,
        group=GROUP_JOB,
        correct="position",
        correct_record=_job_pk,
    ),
    Column(
        key="first_hire_date",
        label="Ажилд орсон",
        value=lambda s: s.row.employee.first_hire_date,
        group=GROUP_JOB,
        kind="date",
    ),
    Column(
        key="years_worked",
        label="Ажилласан жил",
        value=lambda s: age_on(s.row.employee.first_hire_date, s.as_of),
        group=GROUP_JOB,
        numeric=True,
        kind="number",
    ),
    Column(
        key="work_conditions",
        label="Ажлын нөхцөл",
        value=lambda s: s.row.employee.get_work_conditions_display(),
        group=GROUP_JOB,
    ),
    Column(
        key="elected_position",
        edit="elected_position",
        label="Сонгуульт ажил",
        value=lambda s: _name(s.row.employee.elected_position),
        group=GROUP_JOB,
        needs=PERSONAL,
    ),
    Column(
        key="contract_no",
        label="Гэрээний дугаар",
        value=lambda s: s.row.job.contract_no if s.row.job is not None else None,
        group=GROUP_CONTRACT,
    ),
    Column(
        key="contract_start",
        label="Гэрээ байгуулсан",
        value=lambda s: s.row.job.contract_start if s.row.job is not None else None,
        group=GROUP_CONTRACT,
        kind="date",
    ),
    Column(
        key="contract_end",
        label="Гэрээ дуусах",
        value=lambda s: s.row.job.contract_end if s.row.job is not None else None,
        group=GROUP_CONTRACT,
        kind="date",
    ),
    Column(key="probation_end", label="Туршилт дуусах", value=_probation_end, group=GROUP_CONTRACT, kind="date"),
    Column(
        key="insured_category",
        edit="insured_category",
        label="Даатгуулагчийн төрөл",
        value=lambda s: _name(s.row.employee.insured_category),
        group=GROUP_INSURANCE,
        needs=SALARY,
    ),
    Column(
        key="social_insurance_no",
        edit="social_insurance_no",
        label="НДД-ийн дугаар",
        value=lambda s: s.row.employee.social_insurance_no,
        group=GROUP_INSURANCE,
        needs=SALARY,
    ),
    Column(
        key="health_insurance_no",
        edit="health_insurance_no",
        label="ЭМДД-ийн дугаар",
        value=lambda s: s.row.employee.health_insurance_no,
        group=GROUP_INSURANCE,
        needs=SALARY,
    ),
    Column(
        key="bank",
        edit="bank",
        label="Банк",
        value=lambda s: _name(s.row.employee.bank),
        group=GROUP_INSURANCE,
        needs=SALARY,
    ),
    Column(
        key="account_no",
        edit="account_no",
        label="Дансны дугаар",
        value=lambda s: s.row.employee.account_no,
        group=GROUP_INSURANCE,
        needs=SALARY,
    ),
    Column(
        key="work_phone",
        edit="work_phone",
        label="Ажлын утас",
        value=lambda s: s.row.employee.work_phone,
        group=GROUP_CONTACT,
        action="tel",
    ),
    Column(
        key="private_phone",
        edit="private_phone",
        label="Хувийн утас",
        value=lambda s: s.row.employee.private_phone,
        group=GROUP_CONTACT,
        needs=PERSONAL,
        action="tel",
    ),
    Column(
        key="email",
        edit="email",
        label="И-мэйл",
        value=lambda s: s.row.employee.email,
        group=GROUP_CONTACT,
        action="mailto",
    ),
    Column(
        key="contacts",
        label="Яаралтай үед холбогдох",
        value=lambda s: s.contacts,
        group=GROUP_CONTACT,
        needs=PERSONAL,
    ),
    Column(key="address", label="Гэрийн хаяг", value=lambda s: s.address, group=GROUP_CONTACT, needs=PERSONAL),
    Column(
        key="education_level",
        edit="education_level",
        label="Боловсрол",
        value=lambda s: _name(s.row.employee.education_level),
        group=GROUP_PERSONAL,
        needs=PERSONAL,
    ),
    Column(
        key="academic_degree",
        edit="academic_degree",
        label="Эрдмийн зэрэг",
        value=lambda s: _name(s.row.employee.academic_degree),
        group=GROUP_PERSONAL,
        needs=PERSONAL,
    ),
    Column(
        key="marital_status",
        edit="marital_status",
        label="Гэрлэлтийн байдал",
        value=lambda s: _name(s.row.employee.marital_status),
        group=GROUP_PERSONAL,
        needs=PERSONAL,
    ),
    Column(
        key="housing_condition",
        edit="housing_condition",
        label="Орон байрны нөхцөл",
        value=lambda s: _name(s.row.employee.housing_condition),
        group=GROUP_PERSONAL,
        needs=PERSONAL,
    ),
    Column(
        key="car_ownership",
        edit="car_ownership",
        label="Автомашин эзэмшил",
        value=lambda s: _name(s.row.employee.car_ownership),
        group=GROUP_PERSONAL,
        needs=PERSONAL,
    ),
    Column(
        key="clothing_size",
        edit="clothing_size",
        label="Хувцасны хэмжээ",
        value=lambda s: _name(s.row.employee.clothing_size),
        group=GROUP_PERSONAL,
        needs=PERSONAL,
    ),
    Column(
        key="shoe_size",
        edit="shoe_size",
        label="Гутлын хэмжээ",
        value=lambda s: _name(s.row.employee.shoe_size),
        group=GROUP_PERSONAL,
        needs=PERSONAL,
    ),
    Column(
        key="salary",
        label="Үндсэн цалин",
        value=lambda s: s.salary,
        group=GROUP_SALARY,
        needs=SALARY,
        correct="salary",
        numeric=True,
        kind="number",
        money=True,
    ),
)


def _place(parts: Iterable[str | None]) -> str:
    """Address parts joined with commas; empty parts are skipped."""
    return ", ".join(part for part in parts if part)


def address_text(address: Any) -> str:
    """An address row as «аймаг/хот, сум/дүүрэг, хаяг»."""
    return _place(
        [
            address.city.name if address.city_id else None,
            address.district.name if address.district_id else None,
            address.street,
        ]
    )


def _birthplace_text(birthplace: Any) -> str:
    """A birth place as «аймаг/хот, сум/дүүрэг, тайлбар»."""
    return _place(
        [
            birthplace.city.name if birthplace.city_id else None,
            birthplace.district.name if birthplace.district_id else None,
            birthplace.description,
        ]
    )


def first_per_employee(qs: QuerySet[Any]) -> dict[int, Any]:
    """The first row of each employee (lowest id), so an employee with two rows shows one."""
    first: dict[int, Any] = {}
    for item in qs.order_by("id"):
        first.setdefault(item.employee_id, item)
    return first


def row_emptype(r: listing.Row, day: date | None = None) -> int | None:
    """The employee type of a row. A saved job that holds on `day` (when given) gives it: a LEFT job is 6 for a pension
    exit and 3 otherwise, the same rule as macs_writes.emptype_for (a left job's stored type is only a copy of the
    previous one); any other job gives its stored type. Else the MACS row's type."""
    job = r.job
    if job is not None and not r.legacy and (day is None or day in job.period):
        if job.status == JobStatus.LEFT:
            event = job.event  # None without a query when there is no event
            return 6 if event is not None and event.pension else 3
        if job.emptype is not None:
            return int(job.emptype)
    return r.employee.emptype


def _kept(r: listing.Row, f: Filters, day: date, today: date, *, by_type: bool = False) -> bool:
    """Whether a row passes the state, department, position, branch and gender filters (and, with `by_type`, the
    employee type filter)."""
    if by_type:
        typ = row_emptype(r, day)
        if typ == 6 and f.emptype is None:
            return False  # type 6 is hidden from the default list; it shows only when chosen
        if f.emptype is not None and typ != f.emptype:
            return False
    no_state = by_type and f.emptype in NO_WORKING_STATE  # these types have no working state: the state is ignored
    if not no_state and f.state == "working" and not listing.is_working(r):
        return False  # not working on `day`: left, or hired after `day` (those are under the «upcoming» filter)
    if not no_state and f.state == "upcoming" and r.state != "upcoming":
        return False
    if day != today and r.legacy and r.employee.first_hire_date is not None and r.employee.first_hire_date > day:
        return False  # no MACS Human Capital job history: the first hire date is the only record of when they started
    if not no_state and f.state == "left" and r.state != "left":
        return False
    job = r.job
    if f.department is not None and (job is None or job.department_id != f.department):
        return False
    if f.position is not None and (job is None or job.position_id != f.position):
        return False
    if f.branch is not None and r.employee.branch_id != f.branch:
        return False
    return not f.gender or r.employee.gender == f.gender


Test = Callable[[listing.Row], bool]


def _parse(text: str | None, parse: Callable[[str], Any]) -> Any | None:
    """`text` read by `parse`, or None when it is missing or not valid. A bad filter value is ignored, never raised."""
    if text is None:
        return None
    try:
        return parse(text)
    except (ValueError, ArithmeticError):
        return None


def _ordered(low: Any, high: Any) -> tuple[Any, Any] | None:
    """The bounds of a range, a reversed pair swapped. None when neither bound is set: the filter is off."""
    if low is None and high is None:
        return None
    if low is not None and high is not None and low > high:
        return high, low
    return low, high


def _range_of(given: dict[str, str], name: str, parse: Callable[[str], Any]) -> tuple[Any, Any] | None:
    """The bounds of the range filter `name` (`name_from` and `name_to`); see _ordered."""
    return _ordered(_parse(given.get(f"{name}_from"), parse), _parse(given.get(f"{name}_to"), parse))


def _range_test(bounds: tuple[Any, Any] | None, value_of: Callable[[listing.Row], Any]) -> Test | None:
    """A row test: the value lies in the bounds, both included; a blank value never matches. None: the filter is off."""
    if bounds is None:
        return None
    low, high = bounds

    def test(r: listing.Row) -> bool:
        value = value_of(r)
        return value is not None and (low is None or value >= low) and (high is None or value <= high)

    return test


def _equals(attr: str, number: int) -> Test:
    """A row test: the employee's attribute is this code."""
    return lambda r: getattr(r.employee, attr) == number


def _contract_end(r: listing.Row) -> date | None:
    return r.job.contract_end if r.job is not None else None


def _base_salary(record: Any) -> Decimal | None:
    return record.base_salary if record is not None else None


def matches_extra(rows: list[listing.Row], f: Filters, day: date, today: date) -> list[listing.Row]:
    """The rows that pass the column filters in `f.extra` and the age range in `f`, all together. Ages count to `day`;
    the salary is today's. A bad value is ignored; a range never matches a person with no value."""
    given = dict(f.extra)
    tests: list[Test | None] = []
    for cf in COLUMN_FILTERS.values():
        if cf.kind in ("code", "choice") and cf.name in given:
            number = _parse(given[cf.name], int)
            if number is not None:
                tests.append(_equals(f"{cf.name}_id" if cf.kind == "code" else cf.name, number))
    tests.append(_range_test(_range_of(given, "hired", date.fromisoformat), lambda r: r.employee.first_hire_date))
    tests.append(_range_test(_range_of(given, "contract_end", date.fromisoformat), _contract_end))
    salary = _range_of(given, "salary", Decimal)
    if salary is not None:
        salaries = listing.current_salaries((r.employee for r in rows), today)
        tests.append(_range_test(salary, lambda r: _base_salary(salaries.get(r.employee.pk))))
    tests.append(_range_test(_ordered(f.age_from, f.age_to), lambda r: age_on(r.employee.birth_date, day)))
    active = [test for test in tests if test is not None]
    return [r for r in rows if all(test(r) for test in active)]


def load_job_names(jobs: Sequence[Any]) -> None:
    """Sets the department and position objects on each job whose name is not loaded yet. A legacy job
    (listing.legacy_job) holds only the ids, so without this each cell would load its own department and position."""
    dept_ids = {j.department_id for j in jobs if j.department_id is not None and not type(j).department.is_cached(j)}
    pos_ids = {j.position_id for j in jobs if j.position_id is not None and not type(j).position.is_cached(j)}
    depts = Department.objects.in_bulk(dept_ids)
    poss = Position.objects.in_bulk(pos_ids)
    for job in jobs:
        if job.department_id in depts and not type(job).department.is_cached(job):
            job.department = depts[job.department_id]
        if job.position_id in poss and not type(job).position.is_cached(job):
            job.position = poss[job.position_id]


def kept_rows(
    user: User, f: Filters, select_related: tuple[str, ...] = EMPLOYEE_FKS, *, by_type: bool = False
) -> tuple[list[listing.Row], date]:
    """The job rows of the people the user may see that pass the filters, and the day they are read on (today when
    none). Shared by the staff list and the survey reports, so both count the same people. `by_type` (the staff
    list only) adds the employee type rules; the survey reports keep the default selection."""
    today = timezone.localdate()
    day = f.as_of or today
    if not user.has_perm(PERSONAL):
        f = replace(f, gender="")  # the gender filter reads a personal field
    shown = set(f.columns or DEFAULT_COLUMNS)
    wants_salary = "salary" in shown and user.has_perm(SALARY)
    staff = access.visible_employees(user)
    if not (by_type and f.emptype in (2, 4)):  # chosen never-worked types are listed on purpose
        staff = staff.exclude(emptype__in=listing.NEVER_WORKED)
    staff = staff.select_related(*select_related)
    if by_type:
        staff = staff.prefetch_related("job_records__event")  # row_emptype reads a LEFT job's event: no query per row
    if wants_salary:
        staff = staff.prefetch_related("salary_records")
    kept = [r for r in listing.employee_rows(staff, day) if _kept(r, f, day, today, by_type=by_type)]
    if by_type:  # the page's own rule for which filters apply (table.usable_filters)
        kept = matches_extra(kept, usable_filters(REPORT, user, f), day, today)
    return kept, day


def rows(user: User, f: Filters) -> list[StaffRow]:
    """The staff rows for these filters, read on the chosen day (today when none). Only people the user may see."""
    kept, day = kept_rows(user, f, by_type=True)
    today = timezone.localdate()
    shown = set(f.columns or DEFAULT_COLUMNS)
    wants_address = "address" in shown and user.has_perm(PERSONAL)
    wants_salary = "salary" in shown and user.has_perm(SALARY)
    ids = [r.employee.pk for r in kept]

    addresses: dict[int, Any] = {}
    if wants_address:
        addresses = first_per_employee(
            AddressRow.objects.filter(employee_id__in=ids).select_related("city", "district")
        )
    contacts: dict[int, list[str]] = {}
    if "contacts" in shown and user.has_perm(PERSONAL):
        for c in ContactRow.objects.select_related("contact_type").filter(employee_id__in=ids).order_by("id"):
            contacts.setdefault(c.employee_id, []).append(_contact_text(c))
    birthplaces: dict[int, Any] = {}
    if "birthplace" in shown:
        birthplaces = first_per_employee(
            BirthPlace.objects.filter(employee_id__in=ids).select_related("city", "district")
        )

    salaries = listing.current_salaries((r.employee for r in kept), today) if wants_salary else {}
    result: list[StaffRow] = []
    for r in kept:
        emp = r.employee
        address = addresses.get(emp.pk)
        birthplace = birthplaces.get(emp.pk)
        salary = salaries.get(emp.pk)
        result.append(
            StaffRow(
                row=r,
                address=address_text(address) if address is not None else "",
                birthplace=_birthplace_text(birthplace) if birthplace is not None else "",
                salary=salary.base_salary if salary is not None else None,
                as_of=day,
                contacts="; ".join(contacts.get(emp.pk, [])),
            )
        )
    return result


def _note(f: Filters) -> str:
    """The grey line on another day: state, department and position are that day's, the other columns today's."""
    if f.as_of is None or f.as_of == timezone.localdate():
        return ""
    return (
        f"{f.as_of.isoformat()} өдрийн байдлаар: төлөв, хэлтэс, албан тушаал, гэрээ тухайн өдрийнх "
        "(MACS Human Capital-д ажлын түүхгүй ажилтных өнөөдрийнх); нас, ажилласан жил тухайн өдрөөр; бусад багана өнөөдрийнх."
    )


REPORT = Report(
    key="staff-list",
    title="Ажилтны хүснэгт",
    filters=("state", "as_of", "branch", "department", "position", "emptype", "gender", "age_range"),
    filter_needs={"gender": PERSONAL, "age_range": PERSONAL},
    columns=COLUMNS,
    column_filters=tuple(COLUMN_FILTERS),
    default_columns=DEFAULT_COLUMNS,
    rows=rows,
    needs=("macs.view_employees",),
    source=Employee,
    # every code-list column can group the board, chart and pivot: with these a user builds the counts of the old
    # surveys (by age bracket, gender, education, shoe size…) themselves
    group_options=(
        "department",
        "branch",
        "position",
        "gender",
        "bracket",
        "state",
        "education_level",
        "academic_degree",
        "marital_status",
        "nationality",
        "citizenship",
        "social_origin",
        "housing_condition",
        "car_ownership",
        "clothing_size",
        "shoe_size",
        "bank",
        "insured_category",
        "work_conditions",
        "elected_position",
    ),
    picks_columns=True,
    saved_views=True,
    note=_note,
    person=lambda s: s.row.employee.pk,
    photo=lambda s: s.row.employee,
    layouts=("board", "calendar", "timeline", "cards", "chart", "pivot"),
    layout_date="first_hire_date",  # the employment start; filled for everyone hired (birth date is never a default)
    layout_date2="contract_end",  # blank for open-ended contracts: then the timeline shows a one-day marker
    layout_repeat=("birth_date", "first_hire_date"),  # the calendar repeats them each year (birthdays, anniversaries)
    templates=(
        soon_template("Гэрээ дуусах дөхсөн", "contract_end"),
        soon_template("Туршилтын хугацаа дуусах дөхсөн", "probation_end"),
        rule_template("Нас 55+", Rule("age", "gte", "55")),
        # the retired surveys, now plain setups of this report (the counts are the pivot view)
        view_template(
            "Өндөр настнууд (60+), холбоо барих",
            columns=(
                "code",
                "name",
                "department",
                "position",
                "birth_date",
                "age",
                "years_worked",
                "private_phone",
                "contacts",
                "address",
            ),
            rules=dump_rules(Group("and", (Rule("age", "gte", "60"),))),
            sort="-age",
        ),
        view_template("Насны бүлэг, хүйсээр", layout="pivot", lby="bracket", lby2="gender"),
        view_template("Хүйс, боловсролоор", layout="pivot", lby="gender", lby2="education_level"),
        view_template("Гутлын хэмжээ, хүйсээр", layout="pivot", lby="shoe_size", lby2="gender"),
        view_template("Хувцасны хэмжээ, хүйсээр", layout="pivot", lby="clothing_size", lby2="gender"),
    ),
)
