# ruff: noqa: F811  (the reused fixtures are imported, then named as test arguments)
"""The assembled Today page: block order, rights and scope of each block, names only after a click, query count."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from accounts.models import User
from django.contrib.auth.models import Permission
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from lists.models import DEATH, MeaningfulEntry
from macs.models import ContactRow, ContactType, FiredReason

from employees import today as today_facts
from employees.models import Employee
from employees.services import history, macs_writes
from employees.services.today_page import away_cells
from employees.tests.helpers import next_order_number

from .conftest import hire_values, named, set_account, set_ext
from .helpers import record_signed
from .test_today import (  # noqa: F401
    TODAY,
    _record,
    annual,
    frozen_today,
    leave_actor,
)

pytestmark = pytest.mark.django_db

MARKERS = ("data-tile", "data-attention-group", "data-away-strip", "data-upcoming", "data-today-company")


def _scheduled_transfer(employee: Employee, actor: User) -> None:
    """A signed transfer three days ahead: the attention box shows it as a «scheduled» group."""
    dept = macs_writes.save_department("Бусад хэлтэс")
    record_signed(
        employee, type="transfer", effective=TODAY + timedelta(days=3), changes={"department": dept},
        salary=None, reason="", note="", by=actor,
        order_number=next_order_number(),
    )  # fmt: skip


def _viewer_without_leave_right() -> User:
    """Sees every employee (macs.view_employees) but has no leave.view_leave."""
    user = User.objects.create_user("no_leave_page", password="x-long-pass-123")  # noqa: S106
    user.user_permissions.add(Permission.objects.get(codename="view_employees"))
    return User.objects.get(pk=user.pk)


def _hire_many(n: int, start: int, actor: User, job_values: dict[str, object]) -> list[Employee]:
    return [
        history.hire(
            hire_values(f"УБ{80000000 + start + i}")
            | {"given_name": f"Ажилтан{start + i}", "birth_date": date(1990, 10, 15 + i % 10)},
            {},
            start=date(2024, 3, 1),
            job=job_values,
            salary=Decimal("2500000"),
            by=actor,
            order_number=next_order_number(),
        )  # fmt: skip
        for i in range(n)
    ]


_WORK = today_facts.TimelineDay(TODAY, off=False, is_today=True)
_OFF = today_facts.TimelineDay(TODAY, off=True, is_today=False)


@pytest.mark.parametrize(
    ("day", "count", "shade"),
    [
        (_WORK, 0, "bg-sky-50"),
        (_WORK, 1, "bg-sky-200"),
        (_WORK, 4, "bg-sky-200"),
        (_WORK, 5, "bg-sky-400"),  # exactly 5 % of 100
        (_WORK, 9, "bg-sky-400"),
        (_WORK, 10, "bg-sky-600"),  # exactly 10 % of 100
        (_OFF, None, "bg-slate-100"),
    ],
)
def test_away_cells_shade_thresholds(day: today_facts.TimelineDay, count: int | None, shade: str) -> None:
    strip = today_facts.AwayStrip(days=[day], counts=[count], today_split=[], show_leave=True)
    (cell,) = away_cells(strip, 100)
    assert cell.shade.split()[0] == shade
    assert cell.count == count


def _query_count(client: Client, url: str) -> int:
    with CaptureQueriesContext(connection) as ctx:
        response = client.get(url)
    assert response.status_code == 200, url
    return len(ctx.captured_queries)


def _person(given: str, register_no: str, actor: User, job_values: dict[str, object]) -> Employee:
    return history.hire(
        hire_values(register_no) | {"given_name": given},
        {}, start=date(2024, 3, 1), job=job_values, salary=Decimal("2500000"), by=actor,
        order_number=next_order_number(),
    )  # fmt: skip


def _tidy(employee: Employee) -> None:
    """Nothing to fix on this person, so the page shows only what a test sets on purpose."""
    MeaningfulEntry.objects.get_or_create(key=DEATH, defaults={"value": named(FiredReason, "Нас барсан").pk})
    set_ext(employee, setup_required=False)
    ContactRow.objects.create(
        employee=employee, contact_type=named(ContactType, "Утас"), name="А", relative="Ах", value="99"
    )
    set_account(employee, "123")
    employee.hr_orders.update(state="registered")


def _box_summary(body: str) -> str:
    start = body.index('<details id="attention-box"')
    return body[start : body.index("</summary>", start)]
