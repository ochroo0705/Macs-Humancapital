"""The chart and pivot pages: the data table, the chart's JSON, the pivot totals, the empty text, the lazy ECharts
load, and the per-viewer rules."""

import json
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from employees.templatetags.hr import mnt

from reports.registry import REPORTS
from reports.types import Column, Report

pytestmark = pytest.mark.django_db

APP = Path(__file__).resolve().parents[2]  # the app/ folder
KEY = "layout-views-c-test"
PAGE = f"/reports/{KEY}/"
ROWS = 75
DEPTS = ("Санхүү", "Ачаа", None)
SALARY = 8765432  # the value a viewer without macs.view_salary must never see
CHART_JSON = re.compile(r'<script id="report-chart-data" type="application/json">(.*?)</script>', re.S)


def _people() -> list[Any]:
    return [
        SimpleNamespace(name=f"Ажилтан {n:02d}", dept=DEPTS[n % 3], start=None, pay=SALARY + n)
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
        layouts=("chart", "pivot"),
    )
    monkeypatch.setitem(REPORTS, KEY, report)
    return report


def _chart_data(page: str) -> dict[str, Any]:
    match = CHART_JSON.search(page)
    assert match is not None, "no report-chart-data script"
    data: dict[str, Any] = json.loads(match.group(1))
    return data


def _assert_no_pay(page: str) -> None:
    """No salary of any row shows in the page, raw or as the mnt filter formats it, and no «Цалин» label."""
    for person in _people():
        assert str(person.pay) not in page
        assert mnt(person.pay) not in page
    assert "Цалин" not in page


# ---- the chart ----


# ---- the static files ----


def test_no_plotly_left() -> None:
    roots = [APP / "templates", *APP.glob("*/templates"), APP / "static" / "js"]
    for root in roots:
        for path in root.rglob("*"):
            if path.is_file() and path.suffix in {".html", ".js", ".mjs", ".py"}:
                text = path.read_text(encoding="utf-8", errors="ignore").lower()
                assert "plotly" not in text, f"{path} still mentions Plotly"


# ---- the pivot ----


# ---- the per-viewer rules ----


# ---- hostile text: a category or a title with markup never reaches the page raw ----

HOSTILE = "<script>alert(1)</script>\"x' & </script>"


@pytest.fixture
def hostile_report(monkeypatch: pytest.MonkeyPatch) -> Report:
    rows = [
        SimpleNamespace(name=HOSTILE, dept=HOSTILE, start=date(2026, 3, 15), end=date(2026, 3, 20), pay=1),
        SimpleNamespace(name="Ок", dept="Ок", start=date(2026, 3, 16), end=None, pay=2),
    ]
    report = Report(
        key=KEY,
        title="Ажилтны тайлан",
        filters=(),
        columns=(
            Column(key="name", label="Нэр", value=lambda r: r.name, kind="text"),
            Column(key="dept", label="Хэлтэс", value=lambda r: r.dept, kind="text"),
            Column(key="start", label="Эхэлсэн", value=lambda r: r.start, kind="date"),
            Column(key="end", label="Дууссан", value=lambda r: r.end, kind="date"),
        ),
        default_columns=("name", "dept"),
        rows=lambda user, filters: rows,
        group_options=("dept",),
        layouts=("chart", "pivot", "calendar", "timeline"),
    )
    monkeypatch.setitem(REPORTS, KEY, report)
    return report

