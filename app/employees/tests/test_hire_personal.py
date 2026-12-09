"""The hire form's optional first address and emergency contact (production rows, written in the hire transaction)."""

from datetime import date
from typing import Any

import pytest
from django.test import Client
from macs.models import AddressRow, City, ContactRow, ContactType, District

from employees.models import ActivityEntry, Department, Employee, Position
from employees.services import history
from employees.services import personal_writes as pw
from employees.tests.helpers import next_order_number

from .conftest import hire_values
from .test_views import login_as

pytestmark = pytest.mark.django_db


@pytest.fixture
def place() -> dict[str, Any]:
    city = City.objects.create(name="Улаанбаатар")
    district = District.objects.create(name="Баянгол", city=city)
    return {"city": city, "district": district, "contact_type": ContactType.objects.create(name="Утас")}


@pytest.fixture
def hr_client(client: Client) -> Client:
    login_as(client, "HR", "hr1")
    return client


def hire_post(place: dict[str, Any], **extra: str) -> dict[str, str]:
    position = Position.objects.create(name="Нягтлан")
    department = Department.objects.create(name="Санхүү")
    return {
        "family_name": "Батын",
        "given_name": "Сараа",
        "register_no": "уб 99112233",
        "birth_date": "1999-11-22",
        "gender": "F",
        "work_phone": "99112233",
        "first_hire_date": "2026-01-05",
        "work_conditions": "1",
        "prior_service_years": "0",
        "prior_service_months": "0",
        "start": "2026-01-05",
        "position": str(position.pk),
        "department": str(department.pk),
        "employee_type": "full_time",
        "status": "active",
        "contract_type": "open_ended",
        "order-number": next_order_number(),
        **extra,
    }


def test_hire_writes_first_address_and_contact(actor: Any, job_values: dict[str, Any], place: dict[str, Any]) -> None:
    address = {"city_id": place["city"].pk, "district_id": place["district"].pk, "street": "Peace ave 1"}
    contact = {
        "contact_type_id": place["contact_type"].pk,
        "name": "Болд",
        "relative": "Ах",
        "value": "99001122",
    }
    employee = history.hire(
        hire_values(),
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=None,
        by=actor,
        address=address,
        contact=contact,
        order_number=next_order_number(),
    )
    row = AddressRow.objects.get(employee=employee)
    assert (row.city_id, row.district_id, row.street) == (place["city"].pk, place["district"].pk, "Peace ave 1")
    crow = ContactRow.objects.get(employee=employee)
    assert (crow.name, crow.relative, crow.value) == ("Болд", "Ах", "99001122")
    assert ActivityEntry.objects.filter(employee=employee, personal=True).count() == 2


def test_hire_without_address_ok(actor: Any, job_values: dict[str, Any]) -> None:
    employee = history.hire(
        hire_values(),
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=None,
        by=actor,
        order_number=next_order_number(),
    )
    assert not AddressRow.objects.filter(employee=employee).exists()
    assert not ContactRow.objects.filter(employee=employee).exists()


def test_hire_personal_conflict_rolls_back_the_hire(
    actor: Any, job_values: dict[str, Any], place: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(kind: str, *args: Any, **kwargs: Any) -> None:
        raise pw.PersonalConflict("refused")

    monkeypatch.setattr(pw, "add", refuse)
    with pytest.raises(pw.PersonalConflict):
        history.hire(
            hire_values(),
            {},
            start=date(2026, 1, 5),
            job=job_values,
            salary=None,
            by=actor,
            address={"city_id": place["city"].pk, "district_id": place["district"].pk, "street": None},
            order_number=next_order_number(),
        )
    assert not Employee.objects.exists()
