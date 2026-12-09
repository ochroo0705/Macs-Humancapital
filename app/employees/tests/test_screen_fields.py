"""Old employee screen fields on production columns (macs 0005): second phone, job type and form,
second position, office, section, and the birth place table."""

from datetime import date
from typing import Any

import pytest
from accounts.models import User
from django.test import Client
from macs.models import BirthPlace, City, District

from employees.forms import EmployeeForm
from employees.models import Employee
from employees.services import history, macs_writes
from employees.tests.helpers import next_order_number

from .conftest import hire_values


@pytest.fixture
def place(db: None) -> tuple[City, District]:
    city = macs_writes.save_list_entry(City, {"name": "Дархан-Уул"})
    district = macs_writes.save_list_entry(District, {"name": "Дархан", "city": city})
    return city, district


def _edit_post(employee: Employee, **extra: Any) -> dict[str, Any]:
    """The edit form's current values plus changes, as the browser would post them."""
    form = EmployeeForm(employee=employee)
    data = {n: form.initial.get(n) for n in form.fields if n not in ("photo", "photo_clear")}
    data = {k: ("" if v is None else getattr(v, "pk", v)) for k, v in data.items()}
    data["birth_date"] = employee.birth_date.isoformat() if employee.birth_date else ""
    data["first_hire_date"] = employee.first_hire_date.isoformat() if employee.first_hire_date else ""
    return {**data, **extra, "tab": "work"}


def test_hire_writes_job_figure_default_and_birth_place(
    client: Client, actor: User, place: tuple[City, District]
) -> None:
    emp = history.hire(
        hire_values(), {}, start=date(2026, 1, 5), job=_job(), salary=None, by=actor, order_number=next_order_number()
    )
    assert Employee.objects.get(pk=emp.pk).job_figure == "Main"  # production default, written on insert
    city, district = place
    from employees.services import records

    records.set_birth_place(emp, city, district, "Сумын төв", actor)
    stored = BirthPlace.objects.get(employee=emp)
    assert (stored.city_id, stored.district_id, stored.description) == (city.pk, district.pk, "Сумын төв")
    records.set_birth_place(emp, city, district, "Өөр газар", actor)
    assert BirthPlace.objects.filter(employee=emp).count() == 1  # replaced, not added
    # Read in Python: JSON containment is not a Firebird query (the same test as `changes__contains` on PostgreSQL).
    assert sum(any(c.get("field") == "Төрсөн газар" for c in e.changes) for e in emp.activity.all()) == 2
    records.set_birth_place(emp, None, None, "", actor)
    assert not BirthPlace.objects.filter(employee=emp).exists()


def _job() -> dict[str, Any]:
    return {
        "position": macs_writes.save_position("Нягтлан"),
        "department": macs_writes.save_department("Санхүү"),
        "employee_type": "full_time",
        "status": "active",
        "contract_type": "open_ended",
    }


def test_birth_place_city_needs_district_of_that_city(hired: Employee, place: tuple[City, District]) -> None:
    city, district = place
    other = macs_writes.save_list_entry(City, {"name": "Орхон"})
    base = _edit_post(hired)
    assert "birth_district" in EmployeeForm({**base, "birth_city": city.pk}, employee=hired).errors
    form = EmployeeForm({**base, "birth_city": other.pk, "birth_district": district.pk}, employee=hired)
    assert "birth_district" in form.errors
    assert "birth_city" in EmployeeForm({**base, "birth_place_text": "x"}, employee=hired).errors
    form = EmployeeForm({**base, "birth_city": city.pk, "birth_district": district.pk}, employee=hired)
    assert form.is_valid(), form.errors
    assert form.birth_place() == (city, district, "")


def test_legacy_row_without_job_figure_edits_without_error(hired: Employee) -> None:
    Employee.objects.filter(pk=hired.pk).update(job_figure=None)
    hired.refresh_from_db()
    form = EmployeeForm(_edit_post(hired), employee=hired)
    assert form.is_valid(), form.errors
    assert form.initial["job_figure"] == "Main"


def test_office_and_section_dropdowns_are_addable(hired: Employee) -> None:
    form = EmployeeForm(employee=hired)
    for name in ("office", "section", "second_position", "birth_city"):
        assert "data-add-url" in form.fields[name].widget.attrs, name
