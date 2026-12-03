"""The chart view of the workspace table pane as data: the chart payload, its category heading and its plain numbers,
with no request, no template and no response in it. ws_views turns a ChartPage into the template context; the chart
API reads the same page.

`chart_page_of` checks the version's saved chart spec against the real columns, then runs the saved SQL once through
ws_run with no tool applied (up to CHART_MAX_ROWS rows). ws_chart.build_payload draws the rows; a run that is refused
gives its Mongolian line and no payload.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from accounts.models import User

from assistant import ws_run, ws_text
from assistant.ws_chart import CHART_MAX_ROWS, ChartSpec, build_payload, chart_spec_from_json

CatalogueViews = Callable[[User], tuple]


@dataclass(frozen=True)
class ChartPage:
    status_line: str  # the Mongolian line of a refused run; "" otherwise
    payload: dict[str, Any] | None  # the chart payload (ws_chart.build_payload); None when there is no chart
    category: str  # the heading of the category axis; "" without a payload
    heads: list[str]  # the headings of the plain numbers: one per series, else the value's own heading
    lines: list[tuple[str, list[str]]]  # (label, cells) for each point of the chart


def figure_text(value: float | None) -> str:
    """A chart value as the plain table shows it: whole numbers with grouping, others to two places, None as a dash."""
    if value is None:
        return "—"
    return f"{value:,.0f}" if value.is_integer() else f"{value:,.2f}"


def chart_table(payload: dict[str, Any]) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """The chart's numbers as a plain table: the headings of the value columns (one per series, else the value's own
    heading) and one (label, cells) pair per point."""
    series = payload["series"]
    heads = [str(item["label"]) for item in series] or [str(payload["value_label"])]
    columns = [item["values"] for item in series] or [payload["values"]]
    rows = [(str(label), [figure_text(column[at]) for column in columns]) for at, label in enumerate(payload["labels"])]
    return heads, rows


def spec_page_of(catalogue_views: CatalogueViews, user: User, sql: str, labels: str, spec: ChartSpec) -> ChartPage:
    """The chart page of a valid spec for this saved SQL: its rows (up to CHART_MAX_ROWS, no tool applied) drawn with
    the spec. A refused run gives its line; rows that make no chart give no payload and no line."""
    result = ws_run.run_base(user, sql, limit=CHART_MAX_ROWS)
    if result.status != "ok":
        return ChartPage(ws_text.reason_line(result.status, result.reason), None, "", [], [])
    names = ws_text.names_of(catalogue_views, user, sql, result.columns, labels)
    shown = {
        name: ws_text.shown(names, name) for name in result.columns
    }  # keys are the column names as the run gives them
    payload = build_payload(spec, result.columns, result.rows, shown)
    if payload is None:
        return ChartPage("", None, "", [], [])
    heads, lines = chart_table(payload)
    return ChartPage("", payload, ws_text.shown(names, spec.x), heads, lines)


def chart_page_of(
    catalogue_views: CatalogueViews,
    user: User,
    version: Any,
    base: ws_run.RunResult | None = None,
) -> ChartPage | None:
    """The chart page of a version (anything with .sql, .labels and .chart). None when there is no version, its saved
    chart is not a valid spec against the base columns, or the base run is not ok (not a chart case). `base` is the
    base-columns run the caller already made for this version; when it is given no second base run is made."""
    if version is None:
        return None
    if base is None:
        base = ws_run.base_columns(user, version.sql)
    if base.status != "ok":
        return None
    spec = chart_spec_from_json(getattr(version, "chart", ""), base.columns)
    if spec is None:
        return None
    return spec_page_of(catalogue_views, user, version.sql, version.labels, spec)
