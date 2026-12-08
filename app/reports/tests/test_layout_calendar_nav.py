"""The calendar's header: today's cell and the «Өнөөдөр» link, and the month jump form (UI_RULES §4b)."""

import re
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from reports import layouts as layouts_mod
from reports.filters import Filters
from reports.layouts import Calendar, Day, LayoutSpec
from reports.registry import REPORTS
from reports.table import Table
from reports.types import Column, Report

pytestmark = pytest.mark.django_db

TODAY = date(2026, 11, 7)

NAME = Column(key="name", label="Нэр", value=lambda r: r.name, kind="text")
DEPT = Column(key="dept", label="Хэлтэс", value=lambda r: r.dept, kind="text")
START = Column(key="start", label="Эхлэх", value=lambda r: r.start, kind="date")
END = Column(key="end", label="Дуусах", value=lambda r: r.end, kind="date")


def _row(name: str, start: object = None, end: object = None, dept: str = "X") -> Any:
    return SimpleNamespace(name=name, dept=dept, start=start, end=end)


def _spec(by: Column | None = START, by2: Column | None = None, month: date = date(2026, 11, 1)) -> LayoutSpec:
    return LayoutSpec(layout="calendar", by=by, by2=by2, value=(None, "count"), chart="bar", month=month)


def _table(rows: list[Any], spec: LayoutSpec) -> Table:
    return Table(
        columns=[NAME, DEPT, START, END],
        groups=[],
        count=len(rows),
        filters=Filters(),
        rows=rows,
        spec=spec,
    )


def _build(rows: list[Any], spec: LayoutSpec) -> Calendar:
    return layouts_mod.build_calendar(_table(rows, spec), spec, (), TODAY)


def _cells(cal: Calendar) -> list[Day]:
    return [cell for week in cal.weeks for cell in week]


def _day(cal: Calendar, day: date) -> Day:
    for cell in _cells(cal):
        if cell.day == day:
            return cell
    raise AssertionError(f"{day} is not in the grid")


def test_today_cell_is_marked() -> None:
    cal = _build([_row("Бат", start=date(2026, 11, 7))], _spec())
    assert _day(cal, date(2026, 11, 7)).is_today is True
    others = [cell.day for cell in _cells(cal) if cell.day != date(2026, 11, 7)]
    assert others and all(_day(cal, d).is_today is False for d in others)


def test_no_today_cell_in_another_month() -> None:
    # October 2026's grid ends on Sunday 1 November, so with today = 1 November that day is on the grid as a
    # spill-over day of another month: it must not be marked
    spec = _spec(month=date(2026, 10, 1))
    cal = layouts_mod.build_calendar(_table([], spec), spec, (), date(2026, 11, 1))
    assert _day(cal, date(2026, 11, 1)).in_month is False
    assert not any(cell.is_today for cell in _cells(cal))


def test_busy_days_keep_is_today() -> None:
    cal = _build([_row("Бат", start=date(2026, 11, 7)), _row("Дорж", start=date(2026, 11, 9))], _spec())
    busy = {cell.day: cell.is_today for cell in cal.busy_days}
    assert busy == {date(2026, 11, 7): True, date(2026, 11, 9): False}


# ---- the page: «Өнөөдөр» and the month form ----

KEY = "calendar-nav-test"
PAGE = f"/reports/{KEY}/"
# the calendar's link (htmx, pushes the address); the top bar has its own «Өнөөдөр» link to the day list
TODAY_LINK = re.compile(r'<a href="([^"]*)"[^>]*hx-push-url="true"[^>]*>Өнөөдөр</a>')
MONTH_FORM = re.compile(r"<form[^>]*data-month-form.*?</form>", re.DOTALL)


def _people() -> list[Any]:
    return [
        SimpleNamespace(name=f"Ажилтан {n:02d}", dept="Санхүү", start=date(2026, 1 + n % 12, 1)) for n in range(1, 6)
    ]


@pytest.fixture
def nav_report(monkeypatch: pytest.MonkeyPatch) -> Report:
    report = Report(
        key=KEY,
        title="Ажилтны тайлан",
        filters=(),
        columns=(
            Column(key="name", label="Нэр", value=lambda r: r.name, kind="text"),
            Column(key="dept", label="Хэлтэс", value=lambda r: r.dept, kind="text"),
            Column(key="start", label="Эхэлсэн", value=lambda r: r.start, kind="date"),
        ),
        default_columns=("name", "dept"),
        rows=lambda user, filters: _people(),
        group_options=("dept",),
        layouts=("calendar",),
    )
    monkeypatch.setitem(REPORTS, KEY, report)
    return report


