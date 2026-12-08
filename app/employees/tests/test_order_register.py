"""The order register (Тушаалын бүртгэл) and its print view."""

from datetime import date
from typing import Any

import pytest
from accounts.models import User
from django.test import Client
from macs.models import Command, Employee

from employees.models import HrOrder, OrderState, OrderType
from employees.services import history, macs_writes
from employees.services.order_register import register_page, register_rows

from .conftest import hire_values
from .test_views import login_as

pytestmark = pytest.mark.django_db


@pytest.fixture
def hr(client: Client) -> Client:
    login_as(client, "HR", "hr1")
    return client


@pytest.fixture
def bare(actor: User, job_values: dict[str, Any]) -> Employee:
    """An employee hired without an order, so the register holds only the orders a test makes itself."""
    return history.hire(
        hire_values("УБ99112290"),
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=None,
        by=actor,
        with_order=False,
    )


def make_order(emp: Employee, number: str, day: date, order_type: int = OrderType.POSITION, **extra: Any) -> HrOrder:
    return HrOrder.objects.create(
        employee=emp,
        is_hire=True,
        order_type=order_type,
        state=extra.pop("state", OrderState.REGISTERED),
        number=number,
        date=day,
        summary=extra.pop("summary", "Тушаал " + number),
        **extra,
    )


def test_linked_command_not_listed_twice(hr: Client, bare: Employee) -> None:
    cmd = Command.objects.create(employee_id=bare.pk, number="7", date=date(2026, 1, 1), summary="x")
    make_order(bare, "7", date(2026, 1, 1), command_id=cmd.pk)
    from employees.services.order_register import register_rows

    user = User.objects.get(username="hr1")
    assert len(register_rows(user, year=None, order_type=None, department_id=None, state=None)) == 1


def _numbers(sort: str) -> list[str]:
    user = User.objects.get(username="hr1")
    return [
        r.number for r in register_rows(user, year=None, order_type=None, department_id=None, state=None, sort=sort)
    ]


def test_register_sort_by_date_oldest_first_and_default_newest_first(hr: Client, bare: Employee) -> None:
    make_order(bare, "1", date(2026, 1, 1))
    make_order(bare, "2", date(2026, 3, 1))
    assert _numbers("date") == ["1", "2"]
    assert _numbers("-date") == ["2", "1"]
    assert _numbers("bogus") == ["2", "1"]  # an unknown value is the default
    user = User.objects.get(username="hr1")
    page, more = register_page(
        user, year=None, order_type=None, department_id=None, state=None, offset=0, size=1, sort="date"
    )
    assert [r.number for r in page] == ["1"] and more


def test_register_sort_by_employee_name_ascending(hr: Client, bare: Employee, actor: User) -> None:
    other = macs_writes.create_employee(
        {"family_name": "Ааа", "given_name": "Дорж", "register_no": "УБ55667788"}, {}, code="E10", by=actor
    )
    make_order(bare, "1", date(2026, 1, 1))
    make_order(other, "2", date(2026, 1, 2))
    user = User.objects.get(username="hr1")
    names = [
        r.employee_name
        for r in register_rows(user, year=None, order_type=None, department_id=None, state=None, sort="employee")
    ]
    assert len(set(names)) == 2 and names == sorted(names)
    desc = [
        r.employee_name
        for r in register_rows(user, year=None, order_type=None, department_id=None, state=None, sort="-employee")
    ]
    assert desc == names[::-1]


@pytest.mark.parametrize("sort", ["number", "-number", "employee", "-employee", "date", "-date"])
def test_register_batches_join_up_to_the_whole_register_in_every_sort(
    hr: Client, bare: Employee, actor: User, sort: str
) -> None:
    # «Цааш харуулах» batches must neither drop nor repeat a row, whatever the column: mixed-case and Cyrillic
    # names, an empty number and equal numbers included.
    other = macs_writes.create_employee(
        {"family_name": "өлзий", "given_name": "Бат", "register_no": "УБ55667789"}, {}, code="E11", by=actor
    )
    for i, (who, number) in enumerate([(bare, "10"), (other, "2"), (bare, ""), (other, "2"), (bare, "b7")]):
        make_order(who, number, date(2026, 1, 1 + i))
    user = User.objects.get(username="hr1")
    filters: dict[str, Any] = {"year": None, "order_type": None, "department_id": None, "state": None, "sort": sort}
    whole = register_rows(user, **filters)
    joined, offset, more = [], 0, True
    while more:
        batch, more = register_page(user, **filters, offset=offset, size=2)
        joined += batch
        offset += 2
    assert [(r.order_id, r.command_id) for r in joined] == [(r.order_id, r.command_id) for r in whole]


def test_number_sort_reads_digits_as_numbers_and_ignores_case() -> None:
    from employees.services.order_register import _natural

    numbers = ["10/2026", "2/2026", "Б/9", "б/10", ""]
    assert sorted(numbers, key=_natural) == ["", "2/2026", "10/2026", "Б/9", "б/10"]
