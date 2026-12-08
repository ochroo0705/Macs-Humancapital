"""Which changes need an HR order is a per-install setting (CompanySettings.order_*, D-052). A type that is off
applies on its date with no order; everything already recorded stays as it was."""

from datetime import date

import pytest
from accounts.models import User
from django.test import Client
from macs.models import FiredReason

from employees.models import CompanySettings, Employee, Event, HrOrder, JobStatus, OrderType
from employees.services import events, history, macs_writes
from employees.tests.helpers import next_order_number

from .conftest import named
from .test_views import login_as

pytestmark = pytest.mark.django_db

DAY = date(2026, 3, 1)


def switch_off(*flags: str) -> None:
    CompanySettings.objects.update_or_create(pk=1, defaults={flag: False for flag in flags})


def promote(employee: Employee, actor: User) -> Event:
    position = macs_writes.save_position("Ахлах мэргэжилтэн")
    return events.record(
        employee,
        type="promotion",
        effective=DAY,
        changes={"position": position},
        salary=None,
        reason="",
        note="",
        by=actor,
        order_number=next_order_number(),
    )


def test_every_type_needs_an_order_by_default() -> None:
    settings = CompanySettings.get()
    assert all(settings.requires_order(t.value) for t in OrderType)


def test_a_type_that_is_off_applies_at_once_with_no_order(hired: Employee, actor: User) -> None:
    switch_off("order_position")
    ev = promote(hired, actor)
    assert ev.applied_at is not None
    assert not HrOrder.objects.filter(event=ev).exists()
    job = history.job_on(hired, DAY)
    assert job is not None and job.position.name == "Ахлах мэргэжилтэн"


def test_other_types_still_wait_for_their_order(hired: Employee, actor: User) -> None:
    switch_off("order_position")  # position orders are on paper, department transfers are not
    engineering = macs_writes.save_department("Инженер")
    ev = events.record(
        hired,
        type="transfer",
        effective=DAY,
        changes={"department": engineering},
        salary=None,
        reason="",
        note="",
        by=actor,
        order_number=next_order_number(),
    )
    assert ev.applied_at is None
    assert HrOrder.objects.filter(event=ev).exists()


def test_termination_with_its_order_off_applies_at_once(hired: Employee, actor: User) -> None:
    switch_off("order_fired", "order_pension")
    ev = events.record(
        hired,
        type="termination",
        effective=DAY,
        changes={},
        salary=None,
        reason="",
        note="",
        by=actor,
        fired_reason=named(FiredReason, "Өөрийн хүсэлтээр"),
        order_number=next_order_number(),
    )
    assert ev.applied_at is not None and not HrOrder.objects.filter(event=ev).exists()
    job = history.job_on(hired, DAY)
    assert job is not None and job.status == JobStatus.LEFT


def test_turning_a_type_off_leaves_a_waiting_change_waiting(hired: Employee, actor: User) -> None:
    ev = promote(hired, actor)  # on by default: it waits for its order
    assert ev.applied_at is None
    switch_off("order_position")
    ev.refresh_from_db()
    assert ev.applied_at is None and HrOrder.objects.filter(event=ev).exists()


@pytest.fixture
def hr_client(client: Client) -> Client:
    login_as(client, "HR", "hr1")
    return client
