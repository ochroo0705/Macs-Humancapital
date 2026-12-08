"""The timeline's default year window (2026-11-11): with no lyear the timeline shows the current year; lyear=all is
the old 5-year axis with no window; «Он» opens a year only when there is no window. The page links carry the lyear."""

import re
from collections.abc import Callable
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from accounts.models import User
from django.http import QueryDict
from django.utils import timezone

from reports.filters import Filters, parse_filters
from reports.layouts import LayoutSpec, resolve, used_params
from reports.registry import REPORTS
from reports.types import Column, Report

pytestmark = pytest.mark.django_db

DEPT = Column(key="dept", label="Хэлтэс", value=lambda r: r.dept, kind="text")
START = Column(key="start", label="Эхлэх", value=lambda r: r.start, kind="date")
END = Column(key="end", label="Дуусах", value=lambda r: r.end, kind="date")
KEY = "timeline-default-year-test"
PAGE = f"/reports/{KEY}/"


def _report(layouts: tuple[str, ...] = ("table", "timeline", "chart")) -> Report:
    return Report(
        key=KEY,
        title="Цагийн тайлан",
        filters=(),
        columns=(Column(key="name", label="Нэр", value=lambda r: r.name, kind="text"), DEPT, START, END),
        default_columns=("name",),
        rows=lambda user, filters: [],
        layouts=layouts,
    )


def _spec(layout: str = "timeline", **extra: Any) -> LayoutSpec:
    return LayoutSpec(
        layout=layout, by=None, by2=None, value=(None, "count"), chart="bar", month=date(2026, 11, 1), **extra
    )


def _parse(raw: str) -> Filters:
    return parse_filters(QueryDict(raw))


def _row(name: str, start: object, end: object) -> Any:
    return SimpleNamespace(name=name, dept="X", start=start, end=end)


@pytest.fixture
def use_rows(monkeypatch: pytest.MonkeyPatch) -> Callable[[list[Any]], None]:
    """Register a timeline report over these rows: name, dept, start and end (dates)."""

    def _use(rows: list[Any]) -> None:
        report = Report(
            key=KEY,
            title="Цагийн тайлан",
            filters=(),
            columns=(
                Column(key="name", label="Нэр", value=lambda r: r.name, kind="text"),
                DEPT,
                START,
                END,
            ),
            default_columns=("name", "dept"),
            rows=lambda user, filters: rows,
            layouts=("table", "timeline"),
        )
        monkeypatch.setitem(REPORTS, KEY, report)

    return _use


def _anchor_href(page: str, text: str) -> str:
    """The href of the link whose text is this (the link has no other text inside it)."""
    match = re.search(r'<a [^>]*href="([^"]*)"[^>]*>' + re.escape(text) + "</a>", page)
    assert match is not None, f"no link {text}"
    return match.group(1)


# ---- the resolved window ----


def test_default_window_is_the_current_year(accountant_user: User) -> None:
    spec = resolve(_report(), accountant_user, Filters(layout="timeline"))
    assert spec.year == timezone.localdate().year


def test_lyear_all_means_no_window(accountant_user: User) -> None:
    spec = resolve(_report(), accountant_user, Filters(layout="timeline", lyear="all"))
    assert spec.year is None


def test_lyear_digits_is_the_window(accountant_user: User) -> None:
    spec = resolve(_report(), accountant_user, Filters(layout="timeline", lyear="2024"))
    assert spec.year == 2024


def test_default_window_is_not_used_by_other_layouts(accountant_user: User) -> None:
    spec = resolve(_report(), accountant_user, Filters(layout="chart"))
    assert spec.year is None


# ---- the address ----


def test_used_params_writes_lyear_only_from_the_request() -> None:
    assert used_params(Filters(layout="timeline", lyear=""), _spec(year=timezone.localdate().year)).lyear == ""
    assert used_params(Filters(layout="timeline", lyear="all"), _spec(year=None)).lyear == "all"
    assert used_params(Filters(layout="timeline", lyear="2024"), _spec(year=2024)).lyear == "2024"
    assert used_params(Filters(layout="chart", lyear="2024"), _spec("chart")).lyear == ""
    assert used_params(Filters(layout="table", lyear="2024"), _spec("table")).lyear == ""


def test_year_filter_accepts_all_and_rejects_garbage() -> None:
    assert _parse("lyear=all").lyear == "all"
    assert _parse("lyear=allx").lyear == ""
    assert _parse("lyear=2024").lyear == "2024"


# ---- the page ----


