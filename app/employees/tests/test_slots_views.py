"""The position-slot screen «Орон тооны төлөвлөгөө» (position-slots plan, Task 3)."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from accounts.models import SystemLogEntry, User
from django.contrib.auth.models import Group
from django.test import Client
from macs.models import Branch, NazgRow, Position

from employees import palette
from employees.models import Employee
from employees.services import history, slots
from employees.tests.helpers import next_order_number

from .conftest import hire_values
from .test_views import login_as

pytestmark = pytest.mark.django_db

YEAR = date.today().year
START = date(YEAR, 1, 5)


@pytest.fixture
def position(job_values: dict[str, Any]) -> Position:
    return job_values["position"]  # type: ignore[no-any-return]


@pytest.fixture
def branch() -> Branch:
    return Branch.objects.create(name="Төв салбар")


@pytest.fixture
def hr(client: Client) -> User:
    return login_as(client, "HR", "slot_hr")


def _row(position: Position, branch: Branch, qty: int, *, kind: str = "Main", year: int = YEAR) -> NazgRow:
    return NazgRow.objects.create(kind=kind, qty=qty, year=year, position=position, branch=branch)


def _hire(
    actor: User, job_values: dict[str, Any], branch: Branch, n: int, *, contract: bool = False, start: date = START
) -> Employee:
    values = {**hire_values(f"УБ9922{n:04d}"), "branch": branch}
    job = {**job_values, **({"emptype": 5} if contract else {})}
    return history.hire(
        values, {}, start=start, job=job, salary=Decimal("1"), by=actor, order_number=next_order_number()
    )


def _form(pos: Position, br: Branch, /, **extra: Any) -> dict[str, Any]:
    return {"position": pos.pk, "branch": br.pk, "kind": "Main", "year": YEAR, "qty": 2, **extra}


def _logged(action: str) -> list[SystemLogEntry]:
    return list(SystemLogEntry.objects.filter(action=action, category="hr"))


# ---- list ----


# ---- add / edit / delete ----


def test_service_refuses_a_duplicate_key(position: Position, branch: Branch, hr: User) -> None:
    _row(position, branch, 3)
    with pytest.raises(slots.SlotRowExists):
        slots.save_row(position=position, branch=branch, kind="Main", year=YEAR, qty=1, by=hr)
    assert NazgRow.objects.count() == 1


# ---- permission ----


# ---- nav and palette ----


def test_palette_entry_only_with_the_permission(hr: User) -> None:
    titles = [s.title for s in palette.screens(User.objects.get(pk=hr.pk), "орон")]
    assert "Орон тооны төлөвлөгөө" in titles
    plain = User.objects.create_user("slot_pal_plain", password="x-long-pass-123")  # noqa: S106
    plain.groups.set([Group.objects.get(name="Employee")])
    assert "Орон тооны төлөвлөгөө" not in [s.title for s in palette.screens(User.objects.get(pk=plain.pk), "орон")]
