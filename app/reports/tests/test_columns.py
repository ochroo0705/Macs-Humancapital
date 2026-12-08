"""The «Багана» pop-up: the columns and grouping the user picks, and the page they make."""

import re

import pytest
from accounts.models import User

from reports import table as tables
from reports.filters import Filters
from reports.staff_list import DEFAULT_COLUMNS, REPORT
from reports.types import Column, Report

pytestmark = pytest.mark.django_db

MODAL = "/reports/staff-list/columns/"


def _checkbox(page: str, key: str) -> str:
    """The tag of the column tick box for this key."""
    match = re.search(rf'<input[^>]*name="cols"[^>]*value="{key}"[^>]*>', page)
    assert match is not None, f"no tick box for {key}"
    return match.group(0)


def _headers(page: str) -> list[str]:
    """The table's header texts, in order (the sort arrow is not part of the text)."""
    return [text.strip() for text in re.findall(r"<th[^>]*><a[^>]*>([^<]*)", page)]


def test_shown_keys_is_the_one_rule(hr_user: User) -> None:
    assert tables.shown_keys(REPORT, hr_user, Filters(columns=("salary", "code", "code"))) == ["code"]
    assert tables.shown_keys(REPORT, hr_user, Filters()) == list(DEFAULT_COLUMNS)  # no columns asked: the defaults


def test_report_rows_receive_only_the_columns_the_table_shows(hr_user: User) -> None:
    seen: list[Filters] = []

    def fetch(user: User, f: Filters) -> list[object]:
        seen.append(f)
        return []

    report = Report(
        key="shown",
        title="Харагдах багана",
        filters=(),
        columns=(
            Column(key="code", label="Код", value=lambda r: r),
            Column(key="salary", label="Цалин", value=lambda r: r, needs="macs.view_salary"),
        ),
        default_columns=("code",),
        rows=fetch,
    )
    tables.build_table(report, hr_user, Filters(columns=("salary", "code")))  # HR has no view_salary
    assert seen[0].columns == ("code",)
