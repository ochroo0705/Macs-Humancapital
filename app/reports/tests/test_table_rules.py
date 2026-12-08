"""The table applies the address rules, totals and marks to the columns the user may see, and no others."""

from dataclasses import replace
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlencode

import pytest
from accounts.models import User
from django.http import QueryDict

from reports.filters import Filters, parse_filters
from reports.registry import REPORTS
from reports.services import page_head
from reports.table import build_table
from reports.types import Column, Report

pytestmark = pytest.mark.django_db

SALARY_RULE = '{"op":"and","items":[{"c":"pay","o":"gt","v":"0"}]}'
SCORE_RULE = '{"op":"and","items":[{"c":"score","o":"gt","v":"2"}]}'


def _people() -> list[Any]:
    return [
        SimpleNamespace(name="Бат", score=1, pay=1000),
        SimpleNamespace(name="Дорж", score=3, pay=2000),
        SimpleNamespace(name="Сараа", score=4, pay=None),
        SimpleNamespace(name="Болд", score=5, pay=500),
    ]


def _report(monkeypatch: pytest.MonkeyPatch) -> Report:
    """Shows only the name by default; score is hidden, pay needs the salary permission."""
    report = Report(
        key="rules-test",
        title="Дүрмийн тайлан",
        filters=(),
        columns=(
            Column(key="name", label="Нэр", value=lambda r: r.name),
            Column(key="score", label="Оноо", value=lambda r: r.score, numeric=True),
            Column(key="pay", label="Цалин", value=lambda r: r.pay, needs="macs.view_salary", numeric=True),
        ),
        default_columns=("name",),
        rows=lambda user, filters: _people(),
        group_options=("name",),
    )
    monkeypatch.setitem(REPORTS, "rules-test", report)
    return report


def _filters(**params: str) -> Filters:
    """The filters as the address gives them (parse_filters), so the tests use the same path as the page."""
    return parse_filters(QueryDict(urlencode(params)))


def _names(table: Any) -> list[str]:
    return [cell[0].value for cell in table.groups[0][1]]


def test_rule_on_a_column_not_shown_still_filters(monkeypatch: pytest.MonkeyPatch, hr_user: User) -> None:
    report = _report(monkeypatch)
    table = build_table(report, hr_user, _filters(rules=SCORE_RULE))
    assert "score" not in [c.key for c in table.columns]  # the rule column is hidden
    assert _names(table) == ["Дорж", "Сараа", "Болд"]


def test_salary_rule_is_dropped_for_a_user_without_the_permission(
    monkeypatch: pytest.MonkeyPatch, hr_user: User
) -> None:
    report = _report(monkeypatch)
    plain = build_table(report, hr_user, Filters())
    with_rule = build_table(report, hr_user, _filters(rules=SALARY_RULE))
    assert [row for row in with_rule.groups[0][1]] == [row for row in plain.groups[0][1]]
    assert with_rule.count == plain.count == 4
    assert with_rule.filters.rules == ""
    assert with_rule.rules_text == ""


def test_salary_rule_applies_for_a_user_with_the_permission(
    monkeypatch: pytest.MonkeyPatch, accountant_user: User
) -> None:
    report = _report(monkeypatch)
    table = build_table(report, accountant_user, _filters(rules=SALARY_RULE))
    assert _names(table) == ["Бат", "Дорж", "Болд"]  # Сараа has no pay
    assert table.filters.rules != ""


def test_salary_totals_and_marks_are_dropped_for_a_user_without_the_permission(
    monkeypatch: pytest.MonkeyPatch, hr_user: User, accountant_user: User
) -> None:
    report = _report(monkeypatch)
    marks = '[{"c":"pay","o":"gt","v":"0","k":"red"},{"c":"score","o":"gt","v":"2","k":"green"}]'
    params = {"totals": "pay:sum,score:max", "marks": marks}
    hidden = build_table(report, hr_user, _filters(**params))
    assert hidden.filters.totals == "score:max"
    assert '"pay"' not in hidden.filters.marks
    assert '"score"' in hidden.filters.marks  # the score mark survives: it is a column the user may see
    seen = build_table(report, accountant_user, _filters(**params))
    assert seen.filters.totals == "pay:sum,score:max"
    assert '"pay"' in seen.filters.marks


def test_count_is_the_number_of_filtered_rows(monkeypatch: pytest.MonkeyPatch, hr_user: User) -> None:
    report = _report(monkeypatch)
    table = build_table(report, hr_user, _filters(rules=SCORE_RULE))
    assert table.count == 3
    assert table.count == len(table.groups[0][1])


def test_garbage_rules_leave_the_table_unfiltered(monkeypatch: pytest.MonkeyPatch, hr_user: User) -> None:
    report = _report(monkeypatch)
    for text in ("{nope", "[1,2,3]", '{"op":"and","items":[{"c":"score","o":"gt"', "x" * 3000):
        table = build_table(report, hr_user, _filters(rules=text))
        assert table.count == 4
        assert table.filters.rules == ""


def test_known_only_keeps_each_sort_and_group_key(monkeypatch: pytest.MonkeyPatch) -> None:
    report = Report(
        key="known-test",
        title="Тест",
        filters=(),
        columns=(
            Column(key="department", label="Хэлтэс", value=lambda r: r),
            Column(key="position", label="Албан тушаал", value=lambda r: r),
            Column(key="salary", label="Цалин", value=lambda r: r),
        ),
        default_columns=("department",),
        rows=lambda user, filters: [],
        group_options=("department", "position"),
    )
    kept = page_head._known_only(report, Filters(sort="department,-salary", group="department,position"))
    assert kept.sort == "department,-salary"
    assert kept.group == "department,position"
    dropped = page_head._known_only(report, Filters(sort="department,-nope,-salary", group="nope,position"))
    assert dropped.sort == "department,-salary"
    assert dropped.group == "position"


# ---- saved views: a hidden column's rule must never be stored for, or shown to, a user who may not see it ----

LIMIT_VALUE = "7654321"
PAY_RULE = '{"op":"and","items":[{"c":"pay","o":"gt","v":"7654321"}]}'
SCORE_TEXT_RULE = '{"op":"and","items":[{"c":"score","o":"gt","v":"2"}]}'


def _saveable(monkeypatch: pytest.MonkeyPatch) -> Report:
    report = replace(_report(monkeypatch), saved_views=True)
    monkeypatch.setitem(REPORTS, "rules-test", report)
    return report


def test_group_list_drops_minus_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    report = Report(
        key="known-group",
        title="Тест",
        filters=(),
        columns=(
            Column(key="department", label="Хэлтэс", value=lambda r: r),
            Column(key="position", label="Албан тушаал", value=lambda r: r),
        ),
        default_columns=("department",),
        rows=lambda user, filters: [],
        group_options=("department", "position"),
    )
    kept = page_head._known_only(report, Filters(group="department,-position"))
    assert kept.group == "department"


# ---- fix round 2: column-filter thresholds and hidden keys are cleaned for the saver and for each viewer ----

STAFF = "staff-list"


def _option(page: Any, name: str) -> Any:
    return next(o for o in page.context["saved_options"] if o.name == name)


