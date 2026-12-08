"""Register search (order number, employee name or code) and the order detail pop-up."""

from datetime import date
from typing import Any

import pytest
from accounts.models import User
from django.test import Client
from macs.models import Command, Employee

from employees.services import history

from .conftest import hire_values
from .test_order_register import make_order
from .test_views import login_as

pytestmark = pytest.mark.django_db

REGISTER = "/employees/orders/"


@pytest.fixture
def hr(client: Client) -> Client:
    login_as(client, "HR", "hr1")
    return client


def numbers(client: Client, **query: str) -> list[str]:
    body = client.get(REGISTER, query).content.decode()
    return [n for n in ("181", "182", "А/7", "L-9") if f"№ {n}" in body]


@pytest.fixture
def three(actor: User, job_values: dict[str, Any]) -> Employee:
    # hired without an order: orders are never deleted (D-083), so the fixture must not create one to delete
    hired = history.hire(
        hire_values("УБ99112244"),
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=None,
        by=actor,
        with_order=False,
    )
    make_order(hired, "181", date(2026, 3, 1))
    make_order(hired, "182", date(2026, 3, 2))
    make_order(hired, "А/7", date(2026, 3, 3))
    Command.objects.create(employee_id=hired.pk, number="L-9", date=date(2026, 3, 4), summary="Хуучин")
    return hired
