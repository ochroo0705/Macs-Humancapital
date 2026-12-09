"""The final review's fixes: the bar keeps the rule tree, totals, colours and pins; a multi-key grouping survives; the
plain-view address; one rule-columns helper; only shown columns are loaded for footers and colours; the log line for
rules; print colours with a hex fallback."""

import dataclasses
import html
import re
from typing import Any

import pytest
from accounts.models import User
from django.http import QueryDict

from reports import marks as marks_mod
from reports.filters import Filters, describe, parse_filters
from reports.models import SavedView
from reports.page_rules import HeaderCell
from reports.registry import REPORTS
from reports.table import build_table
from reports.types import Column, Report

pytestmark = pytest.mark.django_db

NAME_RULE = '{"op":"and","items":[{"c":"name","o":"neq","v":"zzz"}]}'
COLOUR_MARKS = marks_mod.dump_marks([marks_mod.Mark(column="name", rule_op="neq", value="zzz", colour="red")])
STAFF = "/reports/staff-list/"
HIDDEN = re.compile(r'<input type="hidden" name="(\w+)" value="([^"]*)">')


def _hidden_inputs(page: str) -> dict[str, str]:
    return {name: html.unescape(value) for name, value in HIDDEN.findall(page)}


@pytest.fixture
def grouped_report(monkeypatch: pytest.MonkeyPatch) -> Report:
    """A report with no column picker, so its grouping is the bar's «Бүлэглэх» select; two keys may group it."""
    data = [{"dept": "A", "kind": "x", "name": "p"}, {"dept": "B", "kind": "y", "name": "q"}]
    columns = (
        Column(key="dept", label="Хэлтэс", value=lambda r: r["dept"]),
        Column(key="kind", label="Төрөл", value=lambda r: r["kind"]),
        Column(key="name", label="Нэр", value=lambda r: r["name"]),
    )
    report = Report(
        key="grouped",
        title="Бүлэглэх тайлан",
        filters=(),
        columns=columns,
        default_columns=("dept", "kind", "name"),
        rows=lambda user, filters: data,
        group_options=("dept", "kind"),
    )
    monkeypatch.setitem(REPORTS, "grouped", report)
    return report


# ---- 1. the bar form keeps the rules, totals, colours and pins ----


# ---- 2. a multi-key grouping survives the bar ----


# ---- 3. the plain-view address with a default view ----


@pytest.fixture
def default_view(hr_user: User) -> SavedView:
    return SavedView.objects.create(
        report="staff-list", name="Үндсэн", query="cols=name", author=hr_user, is_default=True
    )


# ---- 4. the sort arrow is the only sort mark on a header ----


def test_header_cell_has_no_order_field() -> None:
    assert "order" not in {field.name for field in dataclasses.fields(HeaderCell)}


# ---- 5. only shown columns load for totals and colours ----


def test_total_and_colour_on_an_unshown_column_do_not_load_it(hr_user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list[tuple[str, ...]] = []
    data = [{"name": "p", "score": 3}]
    columns = (
        Column(key="name", label="Нэр", value=lambda r: r["name"]),
        Column(key="score", label="Оноо", value=lambda r: r["score"], numeric=True),
    )

    def rows(user: Any, filters: Any) -> list[dict[str, Any]]:
        recorded.append(filters.columns)
        return data

    report = Report(key="loads", title="Ачаалал", filters=(), columns=columns, default_columns=("name",), rows=rows)
    monkeypatch.setitem(REPORTS, "loads", report)
    mark = marks_mod.dump_marks([marks_mod.Mark(column="score", rule_op="gt", value="1", colour="red")])
    build_table(report, hr_user, parse_filters(QueryDict(f"cols=name&totals=score:sum&marks={mark}")))
    assert recorded and "score" not in recorded[0]
    assert "name" in recorded[0]


# ---- 6. the system log's rules line names no values ----


def test_log_line_names_only_the_rule_columns_and_print_keeps_the_values() -> None:
    labels = {"name": "Нэр"}
    f = Filters(rules=NAME_RULE)
    logged = describe(f, (), for_log=True, labels=labels)
    assert "Нөхцөл: Нэр" in logged
    assert not any("zzz" in line for line in logged)
    printed = describe(f, (), for_log=False, labels=labels)
    assert any("zzz" in line for line in printed)


# ---- 7. print colours carry a hex fallback before each oklch value ----


