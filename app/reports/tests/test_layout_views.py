"""The layout pages: switcher, layout bar address, board and cards, the stubs, and the per-viewer rules."""

import re
from dataclasses import replace
from datetime import date
from html.parser import HTMLParser
from types import SimpleNamespace
from typing import Any

import pytest
from accounts.models import User
from django.http import QueryDict
from employees.templatetags.hr import mnt

from reports.filters import parse_filters, to_query
from reports.registry import REPORTS
from reports.table import restricted_filters
from reports.types import Column, Report

pytestmark = pytest.mark.django_db

KEY = "layout-views-test"
PAGE = f"/reports/{KEY}/"
ROWS = 75  # more than one cards batch (config/batching LIST_BATCH is 60)
DEPTS = ("Санхүү", "Ачаа", None)
SALARY = 8765432  # the value a viewer without macs.view_salary must never see


def _people() -> list[Any]:
    return [
        SimpleNamespace(
            name=f"Ажилтан {n:02d}",
            dept=DEPTS[n % 3],
            start=date(2026, 1 + n % 12, 1),
            pay=SALARY + n,
        )
        for n in range(1, ROWS + 1)
    ]


@pytest.fixture
def views_report(monkeypatch: pytest.MonkeyPatch) -> Report:
    report = Report(
        key=KEY,
        title="Ажилтны тайлан",
        filters=(),
        columns=(
            Column(key="name", label="Нэр", value=lambda r: r.name, kind="text"),
            Column(key="dept", label="Хэлтэс", value=lambda r: r.dept, kind="text"),
            Column(key="start", label="Эхэлсэн", value=lambda r: r.start, kind="date"),
            Column(
                key="pay",
                label="Цалин",
                value=lambda r: r.pay,
                needs="macs.view_salary",
                numeric=True,
                money=True,
                kind="number",
            ),
        ),
        default_columns=("name", "dept"),
        rows=lambda user, filters: _people(),
        group_options=("dept",),
        layouts=("board", "cards", "calendar", "timeline", "chart", "pivot"),
    )
    monkeypatch.setitem(REPORTS, KEY, report)
    return report


@pytest.fixture
def plain_report(monkeypatch: pytest.MonkeyPatch) -> Report:
    """A report that offers no layouts: ?layout=board must still show the table."""
    report = Report(
        key=KEY,
        title="Ажилтны тайлан",
        filters=(),
        columns=(Column(key="name", label="Нэр", value=lambda r: r.name, kind="text"),),
        default_columns=("name",),
        rows=lambda user, filters: _people(),
    )
    monkeypatch.setitem(REPORTS, KEY, report)
    return report


def _titles(html: str) -> list[str]:
    return re.findall(r"Ажилтан \d\d", html)


def _with_layouts(report: Report, layouts: tuple[str, ...]) -> Report:
    return replace(report, layouts=layouts)


def _assert_no_pay(page: str) -> None:
    """No salary of any row shows in the page, raw or as the mnt filter formats it, and no «Цалин» label."""
    for person in _people():
        assert str(person.pay) not in page
        assert mnt(person.pay) not in page
    assert "Цалин" not in page


# ---- the board ----


# ---- the cards ----


# ---- the switcher ----


# ---- the stubs: every layout answers 200 ----


# ---- the address ----


# ---- the per-viewer rules ----


def test_layout_key_of_a_layout_not_offered_is_cleared_for_the_viewer(hr_user: User, plain_report: Report) -> None:
    query = to_query(restricted_filters(plain_report, hr_user, parse_filters(QueryDict("layout=board&lby=name"))))
    assert "layout" not in query
    assert "lby" not in query


# ---- hostile addresses ----


HX = {"HX-Request": "true"}


class _Tree(HTMLParser):
    """Records every start tag with the attributes of its open ancestors (void tags never stay open)."""

    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[tuple[str, dict[str, str]]] = []
        self.seen: list[tuple[dict[str, str], list[dict[str, str]]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {name: value or "" for name, value in attrs}
        self.seen.append((attributes, [attrs_ for _, attrs_ in self.stack]))
        if tag not in self.VOID:
            self.stack.append((tag, attributes))

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                return


