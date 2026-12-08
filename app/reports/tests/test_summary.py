"""The summary a chart or pivot address adds to print and Excel: the screen's numbers as a grid, the row table stays."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from accounts.models import User
from django.http import QueryDict
from employees.models import Employee
from employees.services import history, macs_writes
from employees.tests.helpers import next_order_number

from reports.filters import parse_filters
from reports.staff_list import REPORT
from reports.summary import summary_of
from reports.table import build_table

from .conftest import hire_values

pytestmark = pytest.mark.django_db

PRINT = "/reports/staff-list/print/"
EXCEL = "/reports/staff-list/excel/"
XLSX_SHEET = "staff-list"
SUMMARY_SHEET = "Нэгтгэл"


def _table(user: User, query: str) -> Any:
    return build_table(REPORT, user, parse_filters(QueryDict(query)))


@pytest.fixture
def staff(actor: User, job_values: dict[str, Any]) -> list[Employee]:
    """Two people in Санхүү (accountant and engineer) and one in Ачаа; all working since 2026-01-05."""
    people = []
    for register_no, dept, pos in [
        ("УБ70000001", "Санхүү", "Нягтлан"),
        ("УБ70000002", "Санхүү", "Инженер"),
        ("УБ70000003", "Ачаа", "Нягтлан"),
    ]:
        job = {
            **job_values,
            "department": macs_writes.save_department(dept),
            "position": macs_writes.save_position(pos),
        }
        people.append(
            history.hire(
                hire_values(register_no=register_no),
                {},
                start=date(2026, 1, 5),
                job=job,
                salary=Decimal("2500000"),
                by=actor,
                order_number=next_order_number(),
            )
        )
    return people


def test_chart_summary_counts_by_department(hr_user: User, staff: list[Employee]) -> None:
    summary = summary_of(_table(hr_user, "layout=chart&lby=department"))
    assert summary is not None
    assert summary.kind == "bar"
    assert summary.head == ["Хэлтэс", "Тоо"]
    assert summary.lines == [["Ачаа", 1], ["Санхүү", 2]]  # the screen's order: named categories by casefold
    assert summary.foot is None
    assert summary.money is False
    assert summary.title == "Диаграм: Хэлтэс · Тоо"


def test_stacked_chart_summary_ends_with_the_total(hr_user: User, staff: list[Employee]) -> None:
    summary = summary_of(_table(hr_user, "layout=chart&lchart=stacked&lby=department&lby2=position"))
    assert summary is not None
    assert summary.kind == "stacked"
    assert summary.head[0] == "Хэлтэс" and summary.head[-1] == "Нийт"
    series = summary.head[1:-1]
    assert series == ["Инженер", "Нягтлан"]
    for line in summary.lines:
        assert len(line) == len(summary.head)
        assert line[-1] == sum(line[1:-1])
    assert summary.lines == [["Ачаа", 0, 1, 1], ["Санхүү", 1, 1, 2]]


def test_pivot_summary_has_totals_and_grand_total(hr_user: User, staff: list[Employee]) -> None:
    summary = summary_of(_table(hr_user, "layout=pivot&lby=department&lby2=position"))
    assert summary is not None
    assert summary.kind == "pivot"
    assert summary.title.startswith("Хөрвүүлэлт: Хэлтэс / Албан тушаал")
    assert summary.foot is not None
    assert summary.foot[0] == "Дүн"
    assert summary.foot[-1] == 3


def test_table_layout_and_empty_result_have_no_summary(hr_user: User, staff: list[Employee]) -> None:
    assert summary_of(_table(hr_user, "")) is None
    assert summary_of(_table(hr_user, "layout=chart&lby=department&state=left")) is None


