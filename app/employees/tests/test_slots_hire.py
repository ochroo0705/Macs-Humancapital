"""Position slots in the hire form, the rehire event and the recruitment convert (position-slots plan, Task 2)."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from accounts.models import SystemLogEntry, User
from macs.models import Branch, FiredReason, NazgRow, Position

from employees.models import CompanySettings, Employee
from employees.services import events, history
from employees.services.events import EventError
from employees.tests.helpers import next_order_number

from .conftest import hire_values, named
from .helpers import record_signed

pytestmark = pytest.mark.django_db

REGISTER = "УК88010122"
OVERRIDE = "position_slot_overridden"


@pytest.fixture
def position(job_values: dict[str, Any]) -> Position:
    return job_values["position"]  # type: ignore[no-any-return]


@pytest.fixture
def branch() -> Branch:
    return Branch.objects.create(name="Төв салбар")


def _switch(on: bool = True) -> None:
    row = CompanySettings.get()
    row.enforce_position_slots = on
    row.save()


def _row(position: Position, branch: Branch | None, qty: int, kind: str = "Main") -> NazgRow:
    return NazgRow.objects.create(kind=kind, qty=qty, year=2026, position=position, branch=branch)  # type: ignore[misc]


FIXED = {
    "emptype": "5",
    "contract_type": "fixed_term",
    "contract_no": "1",
    "contract_start": "2026-02-01",
    "contract_end": "2027-02-01",
}


def _exists() -> bool:
    return Employee.objects.filter(register_no=REGISTER).exists()


# --- hire form ---


# --- rehire ---


def _left(actor: User, job_values: dict[str, Any], branch: Branch | None, register: str = "УБ77010101") -> Employee:
    employee = history.hire(
        {**hire_values(register), "branch": branch},
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=Decimal("1"),
        by=actor,
        order_number=next_order_number(),
    )
    record_signed(
        employee,
        type="termination",
        effective=date(2026, 3, 1),
        changes={},
        salary=None,
        reason="",
        fired_reason=named(FiredReason, "Өөрийн хүсэлтээр"),
        note="",
        by=actor,
        order_number=next_order_number(),
    )
    return employee


def _rehire(employee: Employee, actor: User, position: Position, **kw: Any) -> Any:
    kw.setdefault("order_number", next_order_number())
    return events.record(
        employee,
        type="rehire",
        effective=date(2026, 5, 1),
        changes={"position": position},
        salary=None,
        reason="",
        note="",
        by=actor,
        **kw,
    )


def test_rehire_switch_off_is_unchanged(
    actor: User, job_values: dict[str, Any], position: Position, branch: Branch
) -> None:
    employee = _left(actor, job_values, branch)
    assert _rehire(employee, actor, position).type == "rehire"


def test_rehire_refused_without_a_slot(
    actor: User, job_values: dict[str, Any], position: Position, branch: Branch
) -> None:
    employee = _left(actor, job_values, branch)
    _switch()
    with pytest.raises(EventError) as exc:
        _rehire(employee, actor, position)
    assert "төлөвлөөгүй" in exc.value.errors["__all__"]
    assert employee.events.filter(type="rehire").count() == 0


def test_rehire_allowed_with_a_free_slot(
    actor: User, job_values: dict[str, Any], position: Position, branch: Branch
) -> None:
    employee = _left(actor, job_values, branch)
    _switch()
    _row(position, branch, 1)
    assert _rehire(employee, actor, position).type == "rehire"


def test_rehire_without_a_branch_is_refused(actor: User, job_values: dict[str, Any], position: Position) -> None:
    employee = _left(actor, job_values, None)
    _switch()
    with pytest.raises(EventError) as exc:
        _rehire(employee, actor, position)
    assert "салбар" in exc.value.errors["__all__"]


def test_rehire_override_by_right_holder_logs(
    actor: User, job_values: dict[str, Any], position: Position, branch: Branch
) -> None:
    from django.contrib.auth.models import Permission

    employee = _left(actor, job_values, branch)
    _switch()
    actor.user_permissions.add(Permission.objects.get(codename="override_position_slots"))
    boss = User.objects.get(pk=actor.pk)
    assert _rehire(employee, boss, position, slot_override="Яаралтай").type == "rehire"
    assert "Яаралтай" in SystemLogEntry.objects.get(action=OVERRIDE).message


# --- a rehire that waits for its signed order holds its slot ---


def _waiting(employee: Employee, actor: User, position: Position) -> Any:
    event = _rehire(employee, actor, position)
    assert event.applied_at is None  # the hired-order switch is on: the rehire waits for its signature
    return event


def test_cancelling_the_waiting_rehire_frees_the_post(
    actor: User, job_values: dict[str, Any], position: Position, branch: Branch
) -> None:
    first = _left(actor, job_values, branch, "УБ77010101")
    second = _left(actor, job_values, branch, "УБ77010102")
    _switch()
    _row(position, branch, 1)
    waiting = _waiting(first, actor, position)
    with pytest.raises(EventError):
        _rehire(second, actor, position)
    events.cancel(waiting, reason="Буцаав", by=actor)
    assert _rehire(second, actor, position).type == "rehire"


def test_signing_the_waiting_rehire_does_not_count_it_twice(
    actor: User, job_values: dict[str, Any], position: Position, branch: Branch
) -> None:
    from employees.services import slots
    from employees.tests.helpers import sign_event

    employee = _left(actor, job_values, branch)
    _switch()
    _row(position, branch, 2)
    waiting = _waiting(employee, actor, position)
    assert slots.check(position, branch, kind="Main", on=date(2026, 5, 1)).used == 1
    assert sign_event(waiting, by=actor).applied_at is not None
    assert slots.check(position, branch, kind="Main", on=date(2026, 5, 1)).used == 1


def test_screen_count_equals_the_gate_count_with_a_waiting_rehire(
    actor: User, job_values: dict[str, Any], position: Position, branch: Branch
) -> None:
    from employees.services import slots

    employee = _left(actor, job_values, branch)
    _waiting(employee, actor, position)
    on = date(2026, 5, 1)  # after the person left, so only the waiting rehire counts
    batch = slots.used_by_key(2026, on)
    assert batch.get((position.pk, branch.pk, "Main"), 0) == slots.check(position, branch, kind="Main", on=on).used == 1


# --- recruitment convert (the hire form carries the candidate) ---
