"""The opted-in reports offer the views they declare and answer 200 on each; hostile addresses never give a 500 or echo
raw markup; a saved view's layout column is cleaned for a viewer without its permission; a table-only report ignores
?layout=board."""

from types import SimpleNamespace
from urllib.parse import urlencode

import pytest

from reports.registry import REPORTS
from reports.types import Column, Report

pytestmark = pytest.mark.django_db

# The views each opted-in report offers, for an Admin (who holds every report permission). A report not listed here
# offers the table only.
EXPECTED: dict[str, list[str]] = {
    "staff-list": ["table", "board", "calendar", "timeline", "cards", "chart", "pivot"],
    "leave-requests": ["table", "board", "calendar", "timeline", "cards", "chart", "pivot"],
    "orders": ["table", "board", "calendar", "cards", "chart", "pivot"],
    "movements": ["table", "calendar", "timeline", "chart"],
}

LAYOUTS = ("board", "calendar", "timeline", "cards", "chart", "pivot")
# base.html's inline theme script contains a bare <script> tag, so the test checks for this payload, not for the tag
PAYLOAD = "<script>alert(1)</script>"
PARAMS = ("layout", "lby", "lby2", "lval", "lchart", "lmonth")
VALUES = ['"', PAYLOAD, "x" * 5000, "Ажилтан ✓ ü", "%00%FF"]
SPECIAL = (
    "lmonth=9999-99",
    "lval=a:b:c",
    "layout=pivot&lby2=lby",
    "lby=pay",
    "lby=department&lby=name",
    "layout=board&layout=chart",
    "lmonth=0000-01",
    "lby2=department&lby2=position",
    "lval=pay:median",
    "lval=count&lval=salary:sum",
)
# 6 parameters x 5 values, plus 10 repeated or malformed addresses: 40 in all
HOSTILE: list[str] = [urlencode({param: value}) for param in PARAMS for value in VALUES] + list(SPECIAL)
assert len(HOSTILE) == 40


def test_only_the_planned_reports_opt_in() -> None:
    # every row report offers the views (registry._with_tools); a statistic report stays a table, except
    # headcount-trend, which is statistic (one row per month) but declares its own chart
    assert {key for key, report in REPORTS.items() if report.layouts} == {
        key for key, report in REPORTS.items() if report.shows_count or key == "headcount-trend"
    }


@pytest.fixture
def plain_only(monkeypatch: pytest.MonkeyPatch) -> Report:
    """A report that declares no layouts: ?layout=board must show the table, with no switcher."""
    report = Report(
        key="hostile-plain",
        title="Энгийн тайлан",
        filters=(),
        columns=(Column(key="name", label="Нэр", value=lambda r: r.name, kind="text"),),
        default_columns=("name",),
        rows=lambda user, filters: [SimpleNamespace(name=f"Ажилтан {n:02d}") for n in range(1, 4)],
    )
    monkeypatch.setitem(REPORTS, "hostile-plain", report)
    return report


