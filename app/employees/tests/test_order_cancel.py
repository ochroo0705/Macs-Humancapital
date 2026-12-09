"""Cancelling a registered (not yet signed) order on its own, with a reason (D-035): only an order with no change behind
it (the hire order). A change's order is cancelled together with the change; signed orders are not cancelled here."""

from datetime import date

import pytest
from accounts.models import User
from django.test import Client

from employees.models import Employee, EventType, HrOrder
from employees.services import orders

from .test_event_views import promote_data, url
from .test_views import login_as

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n%test\n"


@pytest.fixture
def hr(client: Client) -> Client:
    login_as(client, "HR", "hr1")
    return client


def promoted(hr: Client, hired: Employee, actor: User, number: str = "77") -> tuple[HrOrder, HrOrder]:
    """The hire order (registered as 10) and a promotion order (registered under `number`)."""
    hire = orders.register(
        HrOrder.objects.get(employee=hired, is_hire=True),
        number="10", date=date(2026, 1, 5), summary="", issued_by="", by=actor,
    )  # fmt: skip
    hr.post(url(hired, "promotion"), promote_data(hired, **{"order-number": number, "order-date": "2026-02-01"}))
    return hire, HrOrder.objects.get(employee=hired, event__type=EventType.PROMOTION)


def cancel_url(emp: Employee, order: HrOrder) -> str:
    return f"/employees/{emp.pk}/order/{order.pk}/cancel/"
