
import pytest
from accounts.models import User
from django.utils import timezone

from reports.filters import Filters
from reports.registry import REPORTS
from reports.table import Table, build_table
from reports.types import Column, Report

pytestmark = pytest.mark.django_db


def test_sort_and_group(fake_report: Report, hr_user: User) -> None:
    table = build_table(
        fake_report,
        hr_user,
        Filters(columns=("name", "dept"), sort="-name", group="dept"),
    )
    assert [g for g, _ in table.groups] == ["Борлуулалт", "Санхүү", "Хэлтэсгүй"]  # empty group last
    assert table.count == 3


def _values(table: Table) -> list[object]:
    """The first column's raw values, in the order the table shows them."""
    return [row[0].value for _, rows in table.groups for row in rows]


def test_mixed_types_sort_both_ways_with_blanks_last(hr_user: User, mixed_report: Report) -> None:
    ascending = build_table(mixed_report, hr_user, Filters(columns=("v",), sort="v"))
    assert _values(ascending) == [1, 3, "abc", "", None]  # the blanks ("" and None) last, in row order
    descending = build_table(mixed_report, hr_user, Filters(columns=("v",), sort="-v"))
    assert _values(descending) == ["abc", 3, 1, "", None]


def test_sort_by_name_descending(fake_report: Report, hr_user: User) -> None:
    table = build_table(fake_report, hr_user, Filters(columns=("name",), sort="-name"))
    assert _values(table) == ["Сараа", "Дорж", "Бат"]


def _this_quarter() -> int:
    return (timezone.localdate().month - 1) // 3 + 1


@pytest.fixture
def fake_phase5_report(monkeypatch: pytest.MonkeyPatch) -> Report:
    """A report that declares the phase 5 filters (training type, quarter, gift type), registered as «fake-phase5»."""
    report = Report(
        key="fake-phase5",
        title="Улирал",
        filters=("tr_type", "quarter", "present_type"),
        columns=(Column(key="name", label="Нэр", value=lambda r: r.name),),
        default_columns=("name",),
        rows=lambda user, filters: [],
    )
    monkeypatch.setitem(REPORTS, "fake-phase5", report)
    return report


