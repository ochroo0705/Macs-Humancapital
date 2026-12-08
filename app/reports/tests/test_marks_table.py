"""Conditional colours and pinned columns on the table: the colour of each cell, the sticky headers and cells, the print
page, and the built CSS."""

import re
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from accounts.models import User
from django.http import QueryDict

from reports.filters import Filters, parse_filters
from reports.marks import COLOURS
from reports.registry import REPORTS
from reports.table import build_table
from reports.types import Column, Report

pytestmark = pytest.mark.django_db

KEY = "marks-table-test"
PAGE = f"/reports/{KEY}/"
AMBER = COLOURS["amber"]  # "bg-amber-50 text-amber-800"
AMBER_OVER_30 = '[{"c":"age","o":"gte","v":"30","k":"amber"}]'
SALARY_RED = '[{"c":"salary","o":"gte","v":"800","k":"red"}]'
PEOPLE = [("Бат", 25, 800), ("Дорж", 30, 900), ("Сараа", 41, 700), ("Номин", 18, 500)]
HTMX = {"HX-Request": "true"}
TABLE = re.compile(r'<div class="ptable[^"]*">.*?</table>', re.DOTALL)


@pytest.fixture
def marks_report(monkeypatch: pytest.MonkeyPatch) -> Report:
    report = Report(
        key=KEY,
        title="Өнгийн тайлан",
        filters=(),
        columns=(
            Column(key="name", label="Нэр", value=lambda r: r.name),
            Column(key="age", label="Нас", value=lambda r: r.age, numeric=True),
            Column(
                key="salary",
                label="Цалин",
                value=lambda r: r.salary,
                needs="macs.view_salary",
                numeric=True,
                money=True,
            ),
        ),
        default_columns=("name", "age", "salary"),
        rows=lambda user, filters: [SimpleNamespace(name=n, age=a, salary=s) for n, a, s in PEOPLE],
        group_options=("name",),  # one group per person, for the grouped pin test
    )
    monkeypatch.setitem(REPORTS, KEY, report)
    return report


def _filters(cols: str = "", **params: str) -> Filters:
    """The address as the page reads it: `cols` is a comma list, one repeated key per column."""
    pairs = [("cols", c) for c in cols.split(",")] if cols else []
    pairs += list(params.items())
    return parse_filters(QueryDict(urlencode(pairs)))


def _table_html(page: str) -> str:
    match = TABLE.search(page)
    assert match is not None
    return match.group(0)


def _body_row(page: str, name: str) -> str:
    rows: list[str] = re.findall(r"<tr>.*?</tr>", _table_html(page), re.DOTALL)
    found = [row for row in rows if f">{name}</td>" in row]
    assert len(found) == 1
    return found[0]


def _td_tags(row: str) -> list[str]:
    return re.findall(r"<td[^>]*>", row)


# ---- the colour of each cell ----


def test_amber_mark_colours_the_whole_matching_row(marks_report: Report, accountant_user: User) -> None:
    table = build_table(marks_report, accountant_user, _filters("name,age", marks=AMBER_OVER_30))
    by_name = {row[0].value: row for row in table.groups[0][1]}
    assert all(cell.mark == AMBER for cell in by_name["Дорж"])
    assert all(cell.mark == AMBER for cell in by_name["Сараа"])
    assert all(cell.mark == "" for cell in by_name["Бат"])
    assert all(cell.mark == "" for cell in by_name["Номин"])


def test_mark_on_a_salary_the_user_may_not_see_never_colours(marks_report: Report, hr_user: User) -> None:
    table = build_table(marks_report, hr_user, _filters("", marks=SALARY_RED))
    assert all(cell.mark == "" for row in table.groups[0][1] for cell in row)
    assert "salary" not in table.filters.marks


# ---- pinned columns ----


# ---- print and the built CSS ----


# ---- the batch fragment, footer and grouped table keep the marks and the pinning ----


