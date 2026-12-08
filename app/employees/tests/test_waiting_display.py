"""A change that waits for its signed order is shown to the user (signed-order plan, Task 7b): the Work tab block,
the order pop-up's chip and note, the attention group (overdue when its date has passed) and the order register's chip.
An applied change shows none of it."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from accounts.models import User
from django.contrib.auth.models import Group
from django.test import Client
from django.utils import timezone
from macs.models import FiredReason

from employees import attention
from employees.listing import employee_rows
from employees.models import Employee, Event, Position
from employees.services import events, macs_writes
from employees.tests.conftest import named
from employees.tests.helpers import next_order_number, record_signed
from employees.tests.test_views import login_as

pytestmark = pytest.mark.django_db

BLOCK = "Гарын үсэг хүлээж буй өөрчлөлт"
DUE_HEADING = "Гарын үсэг хүлээж буй өөрчлөлт"
OVERDUE_HEADING = "Гарын үсэг хүлээж буй өөрчлөлт — хугацаа нь болсон"
CHIP = "Гарын үсэг хүлээж байна"
NOTE = "Тушаал гарын үсэгтэй болмогц хүчин төгөлдөр болно"
OVERDUE = "хугацаа нь болсон"
ORDER_NUMBER = "дугаар оруулаагүй"
AMOUNT = "3123456"
AMOUNT_GROUPED = "3,123,456"


@pytest.fixture
def today() -> date:
    return timezone.localdate()


@pytest.fixture
def hr(client: Client) -> Client:
    login_as(client, "HR", "hr_display")
    return client


def _kwargs(actor: User, effective: date, salary: Decimal | None = None) -> dict[str, Any]:
    """A job-only promotion by default; `events.record` makes it wait for its signed order."""
    new = Position.objects.create(name=f"Ахлах {effective.isoformat()}")
    return {
        "type": "promotion",
        "effective": effective,
        "changes": {"position": new},
        "salary": salary,
        "reason": "",
        "note": "",
        "by": actor,
        "order_number": next_order_number(),
    }


def _waiting(emp: Employee, actor: User, effective: date, salary: Decimal | None = None) -> Event:
    ev = events.record(emp, **_kwargs(actor, effective, salary))
    assert ev.applied_at is None
    return ev


def _texts(user: User, today: date) -> list[str]:
    rows = employee_rows(Employee.objects.all(), today)
    return [a.text for a in attention.items(user, rows, today)]


def test_attention_waiting_item_is_added_and_other_items_stay(hired: Employee, actor: User, today: date) -> None:
    hr_user = User.objects.create_user("hr_att_display", password="x-long-pass-123")  # noqa: S106
    hr_user.groups.add(Group.objects.get(name="HR"))
    before = _texts(hr_user, today)
    _waiting(hired, actor, today - timedelta(days=2))
    after = _texts(hr_user, today)
    waiting = [t for t in after if "гарын үсэг хүлээж байна" in t]
    assert len(waiting) == 1 and waiting[0].endswith(OVERDUE)
    # Everything except the waiting item itself is unchanged.
    others = [t for t in after if t not in waiting and ORDER_NUMBER not in t]
    assert others == [t for t in before if ORDER_NUMBER not in t]


def test_attention_includes_a_waiting_rehire_of_a_left_employee(hired: Employee, actor: User, today: date) -> None:
    """A rehire waits for its order; the employee is left meanwhile, and the attention box must still show it."""
    record_signed(
        hired,
        type="termination",
        effective=today - timedelta(days=60),
        changes={},
        salary=None,
        reason="",
        note="",
        order_number=next_order_number(),
        by=actor,
        fired_reason=named(FiredReason, "Өөрийн хүсэлтээр"),
    )
    rehire = events.record(
        hired,
        type="rehire",
        effective=today + timedelta(days=10),
        changes={"position": macs_writes.save_position("Программист")},
        salary=None,
        reason="",
        note="",
        order_number=next_order_number(),
        by=actor,
    )
    assert rehire.applied_at is None
    hr_user = User.objects.create_user("hr_left_display", password="x-long-pass-123")  # noqa: S106
    hr_user.groups.add(Group.objects.get(name="HR"))
    assert hired.pk in {r.employee.pk for r in employee_rows(Employee.objects.all(), today) if r.state == "left"}
    texts = _texts(hr_user, today)
    assert f"{rehire.get_type_display()} {(today + timedelta(days=10)).isoformat()} — гарын үсэг хүлээж байна" in texts
