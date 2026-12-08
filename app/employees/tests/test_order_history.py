"""History of one order (who/when/what) and the link between an order and the order that cancelled it."""

from datetime import date

import pytest
from accounts.models import User
from django.test import Client
from django.utils import timezone

from employees.models import ActivityEntry, Employee, Event, EventType, HrOrder, OrderState, OrderType
from employees.services import orders

from .test_views import login_as

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n%test\n"


@pytest.fixture
def hr(client: Client) -> Client:
    login_as(client, "HR", "hr1")
    return client


def hire_order(emp: Employee) -> HrOrder:
    return HrOrder.objects.get(employee=emp, is_hire=True)


def history(order: HrOrder) -> list[ActivityEntry]:
    return list(order.activity.order_by("id"))


def test_a_hire_order_has_its_hire_entry_from_the_start(hired: Employee, actor: User) -> None:
    # D-083: the hire order is registered at hire time, so its one entry is the registration the hire made
    entries = history(hire_order(hired))
    assert len(entries) == 1 and "бүртгэсэн" in entries[0].message and entries[0].by == actor


def test_registering_and_editing_are_logged_with_who_and_what_changed(hired: Employee, actor: User) -> None:
    order = hire_order(hired)
    orders.register(order, number="12", date=date(2026, 1, 5), summary="Томилов", issued_by="Б. Дорж", by=actor)
    edited = history(order)[-1]  # the hire already registered it, so this is an edit
    assert "засварласан" in edited.message and edited.by == actor
    assert {"field": "Дугаар", "old": "1", "new": "12"} in edited.changes
    orders.register(order, number="13", date=date(2026, 1, 5), summary="Томилов", issued_by="Б. Дорж", by=actor)
    edited = history(order)[-1]
    assert "засварласан" in edited.message and edited.changes == [{"field": "Дугаар", "old": "12", "new": "13"}]


def test_saving_an_order_without_changes_adds_no_entry(hired: Employee, actor: User) -> None:
    order = hire_order(hired)
    kwargs = {"number": "12", "date": date(2026, 1, 5), "summary": "", "issued_by": "Б. Дорж", "by": actor}
    orders.register(order, **kwargs)  # type: ignore[arg-type]
    count = order.activity.count()
    orders.register(order, **kwargs)  # type: ignore[arg-type]
    assert order.activity.count() == count


def test_order_entries_also_show_in_the_employee_activity(hired: Employee, actor: User) -> None:
    order = hire_order(hired)
    orders.register(order, number="12", date=date(2026, 1, 5), summary="", issued_by="", by=actor)
    assert hired.activity.filter(order=order, message__contains="№ 12").exists()


def make_cancelled(emp: Employee, number: str, cancelled_by_no: str) -> HrOrder:
    # An applied change whose order was cancelled (not a waiting change, which shows in the «Гарын үсэг хүлээж» block).
    event = Event.objects.create(
        employee=emp, type=EventType.PROMOTION, effective=date(2026, 2, 1), applied_at=timezone.now()
    )
    return HrOrder.objects.create(
        employee=emp, event=event, order_type=OrderType.POSITION, state=OrderState.CANCELLED,
        number=number, number_key=number.casefold(), date=date(2026, 2, 1), cancel_order_no=cancelled_by_no,
    )  # fmt: skip


def test_cancellation_links_point_both_ways(hired: Employee, actor: User) -> None:
    hire = orders.register(hire_order(hired), number="20", date=date(2026, 3, 1), summary="", issued_by="", by=actor)
    gone = make_cancelled(hired, "15", "20")
    orphan = make_cancelled(hired, "16", "999")  # the cancelling order is not one of ours
    links = orders.cancellation_links([hire, gone, orphan])
    assert links[gone.pk]["cancelled_by"] == hire and links[hire.pk]["cancels"] == [gone]
    assert links[orphan.pk]["cancelled_by"] is None and links[hire.pk]["cancels"] == [gone]
