"""An imported person with no register number (a foreign worker, passport only) can be edited on the Work tab and in
the identity section. A register number is still required for a new hire, and a typed one is still checked."""

from datetime import date
from typing import Any

import pytest
from accounts.models import User

from employees.forms import EmployeeForm
from employees.models import Employee
from employees.services import history

pytestmark = pytest.mark.django_db


@pytest.fixture
def passport_only(actor: User, job_values: dict[str, Any]) -> Employee:
    return history.hire(
        {
            "family_name": "Smith",
            "given_name": "John",
            "passport_no": "AB1234567",
            "birth_date": date(1980, 1, 1),
            "gender": "M",
            "first_hire_date": date(2026, 1, 5),
        },
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=None,
        by=actor,
        with_order=False,
    )


def test_a_new_hire_still_requires_register_phone_and_work_conditions() -> None:
    form = EmployeeForm({"family_name": "Бат", "given_name": "Дорж"}, employee=None)
    assert not form.is_valid()
    assert {"register_no", "work_phone", "work_conditions", "birth_date", "gender"} <= set(form.errors)


def test_an_existing_employee_with_a_register_still_requires_it(hired: Employee) -> None:
    """Relaxed only when the stored value is empty: a stored register number stays required."""
    form = EmployeeForm({"register_no": ""}, employee=hired)
    form.is_valid()
    assert "register_no" in form.errors
