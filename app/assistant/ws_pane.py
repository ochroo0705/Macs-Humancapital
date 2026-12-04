"""The workspace table pane as data: what the table pane shows for one source (a workspace tab, later a saved table),
with no request, no template and no response in it. ws_views turns a PaneData into the template context.

`pane_of` runs the source's saved SQL through ws_run (the same governed path as the views: base columns, one page, the
total). It covers every outcome of the table pane: an empty tab, a run that is not ok (its Mongolian line, no rows), a
result with no column a tool can use (its rows, no controls, no paging), and the table itself with its tools, headers,
rows or groups, and paging. The URLs are not in here: ws_views adds them.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from accounts.models import User

from assistant import ws_run, ws_text
from assistant.models import WorkspaceVersion
from assistant.ws_chart import chart_spec_from_json
from assistant.ws_limits import PAGE_SIZE
from assistant.ws_plain import plain_conditions
from assistant.ws_query import TableQuery, effective_spec, page_of
from assistant.ws_sql import Spec, spec_to_json, usable_columns

EMPTY_GROUP_TEXT = "Тодорхойгүй"  # the heading of the group whose value is empty
PERSON_ID = "EMP_ID"  # a table grouped by this column is grouped by employee
PERSON_NAME_COLUMNS = ("LAST_NAME", "FIRST_NAME")  # the family name first, as the staff list writes a name


@dataclass(frozen=True)
class PaneSource:
    """What the pane is built from: `kind` is the URL prefix ("ws" or "saved"), `version` has .sql, .labels, .settings
    and .chart (None for an empty tab), and `persist` is True only for a workspace tab, whose effective spec is saved
    back to the version after an ok page run."""

    kind: str
    pk: int
    title: str
    version: Any
    persist: bool


@dataclass(frozen=True)
class ColumnOut:
    """One column the tools may name: its form value (name) and the text shown (label)."""

    name: str
    label: str


@dataclass(frozen=True)
class HeaderOut:
    """One column heading. `sort_dir` is "asc", "desc" or "" (not sorted); `after_number` says the column before is a
    number, so this one gets left padding."""

    name: str
    label: str
    sortable: bool
    sort_dir: str
    numeric: bool
    after_number: bool


@dataclass(frozen=True)
class CellOut:
    """One table cell as text. `label` is the heading shown in front of the value on a phone (card form)."""

    text: str
    numeric: bool
    after_number: bool
    label: str = ""


@dataclass(frozen=True)
class SectionOut:
    """One group of rows (a grouped table): its title, the number of rows, and whether it is empty."""

    title: str
    count: int | None
    empty: bool
    rows: list[list[CellOut]] = field(default_factory=list)


@dataclass
class PaneData:
    """Everything the table pane shows. A pane with `status_line` set has no rows; `empty_note` is set only for a tab
    with no version. `controls` is True only when the tools (filters, sort, columns, group, exports) are shown; `paging`
    only for a table with rows, and then `page` is the 0-based page on screen."""

    status_line: str = ""
    empty_note: str = ""
    unusable: int = 0
    controls: bool = False
    has_chart: bool = False
    spec: Spec = field(default_factory=Spec)
    column_options: list[ColumnOut] = field(default_factory=list)
    filters: list[str] = field(default_factory=list)
    headers: list[HeaderOut] = field(default_factory=list)
    rows: list[list[CellOut]] = field(default_factory=list)
    sections: list[SectionOut] = field(default_factory=list)
    conditions: list[str] = field(default_factory=list)
    group_label: str = ""
    cut: bool = False
    total: int | None = None
    unit: str = ""
    first: int = 0
    last: int = 0
    page: int = 0
    paging: bool = False
    has_prev: bool = False
    has_next: bool = False


def nothing_to_clear(spec: Spec) -> bool:
    """True when no tool is applied: nothing for the viewer to clear."""
    return not (spec.filters or spec.sort or spec.columns or spec.group_by)


def falls_back(status: str, spec: Spec) -> bool:
    """The one fallback rule of the table and of the exports: a REFUSED wrapped run with no tool applied shows the saved
    query's own rows. off, unavailable and no-views never fall back: they give their line, never rows."""
    return status == "refused" and nothing_to_clear(spec)


def _cell_out(cell: dict[str, Any]) -> CellOut:
    return CellOut(
        text=cell["text"],
        numeric=cell["numeric"],
        after_number=cell.get("after_number", False),
        label=cell.get("label", ""),
    )


def _cells_out(row: Sequence[object], labels: Sequence[str]) -> list[CellOut]:
    return [_cell_out(cell) for cell in ws_text.cells_of(row, labels)]


def person_name_indexes(columns: Sequence[str], group_index: int) -> list[int]:
    """The positions of the employee's name columns when the table is grouped by employee (EMP_ID), in writing order;
    [] for any other grouping or when the result has no name column. The id fixes the name, so these columns only
    repeat inside a group."""
    if str(columns[group_index]).upper() != PERSON_ID:
        return []
    upper = [str(name).upper() for name in columns]
    return [upper.index(name) for name in PERSON_NAME_COLUMNS if name in upper]


def person_title(first_row: list[CellOut], name_indexes: list[int], code: str) -> str:
    """«Family Given · code» for the heading of one employee, from the group's first row; the code alone when the
    name cells are empty."""
    name = " ".join(first_row[index].text.strip() for index in name_indexes).strip()
    return f"{name} · {code}" if name else code


def _sections(
    user: User,
    sql: str,
    columns: tuple[str, ...],
    spec: Spec,
    raw_rows: tuple[tuple[object, ...], ...],
    shown: list[list[CellOut]],
    group_index: int,
) -> list[SectionOut]:
    """The page's rows split into groups, in order. Rows arrive ordered by the group column (wrap_sql), so a group is a
    run of equal values. The count is the group's whole size over every page (one grouped count query); None when it
    could not be counted. A group cut by the page edge keeps its whole count."""
    counts = ws_run.run_group_counts(user, sql, columns, spec)
    sections: list[SectionOut] = []
    previous: object = object()
    for raw, cells in zip(raw_rows, shown, strict=True):
        value = raw[group_index]
        if not sections or value != previous:
            title = cells[group_index].text.strip() or EMPTY_GROUP_TEXT
            empty = value is None or title == EMPTY_GROUP_TEXT  # muted by the CSS: it reads as «no data»
            sections.append(SectionOut(title=title, count=counts.get(value), empty=empty))
            previous = value
        sections[-1].rows.append(cells)
    return sections


def _plain_rows(
    views_of: Callable[[User], tuple],
    user: User,
    sql: str,
    unusable: int,
    labels: str,
    has_chart: bool,
) -> PaneData:
    """The rows of a result with no column a tool can use: shown with no controls and no paging, at most PAGE_SIZE rows
    (ws_run.run_base). A run that is not ok gives its line and no rows."""
    result = ws_run.run_base(user, sql)
    if result.status != "ok":
        return PaneData(status_line=ws_text.reason_line(result.status, result.reason), has_chart=has_chart)
    names = ws_text.names_of(views_of, user, sql, result.columns, labels)
    headings = [ws_text.shown(names, name) for name in result.columns]
    return PaneData(
        headers=[
            HeaderOut(
                name=name,
                label=label,
                sortable=False,
                sort_dir="",
                numeric=False,
                after_number=False,
            )
            for name, label in zip(result.columns, headings, strict=True)
        ],
        rows=[_cells_out(row, headings) for row in result.rows],
        cut=result.cut,
        unusable=unusable,
        has_chart=has_chart,
    )


def pane_of(
    views_of: Callable[[User], tuple],
    user: User,
    source: PaneSource,
    query: TableQuery,
    base: ws_run.RunResult | None = None,
) -> PaneData:
    """What the pane shows for this source and address. `views_of` gives the governed views the viewer may read (the
    same seam ws_text uses). The effective spec of an ok page run is written back to a workspace version (guarded:
    only a WorkspaceVersion, and only when the text changed). `base` is the base-columns run the caller already made
    for this version; when it is given no second base run is made."""
    version = source.version
    if version is None:
        return PaneData(empty_note=ws_text.EMPTY_TAB_TEXT)

    if base is None:
        base = ws_run.base_columns(user, version.sql)
    if base.status != "ok":
        return PaneData(status_line=ws_text.reason_line(base.status, base.reason))

    has_chart = chart_spec_from_json(getattr(version, "chart", ""), base.columns) is not None
    usable = usable_columns(base.columns)
    unusable = len(base.columns) - len(usable)
    if not usable:
        return _plain_rows(views_of, user, version.sql, unusable, version.labels, has_chart)

    spec = effective_spec(query, version.settings, base.columns, usable)
    text = spec_to_json(spec)
    names = ws_text.names_of(views_of, user, version.sql, base.columns, version.labels)
    tools: dict[str, Any] = {
        "spec": spec,
        "column_options": [ColumnOut(name=name, label=ws_text.shown(names, name)) for name in usable],
        "filters": [ws_text.filter_label(item, names) for item in spec.filters],
        "unusable": unusable,
        "has_chart": has_chart,
    }

    page = page_of(query.page)
    result = ws_run.run_page(user, version.sql, base.columns, spec, page)
    if result.status != "ok":
        if falls_back(result.status, spec):
            # Nothing to clear: the wrapped run failed on a result the saved query itself can show. Show its rows.
            plain = _plain_rows(views_of, user, version.sql, unusable, version.labels, has_chart)
            if not plain.status_line:
                return plain
        return PaneData(status_line=ws_text.reason_line(result.status, result.reason), controls=True, **tools)

    if source.persist and isinstance(version, WorkspaceVersion) and text != version.settings:
        # A guarded update: a version a concurrent undo has just deleted matches no row and raises nothing.
        WorkspaceVersion.objects.filter(pk=version.pk).update(settings=text)
    total = ws_run.run_count(user, version.sql, base.columns, spec)

    labels = [ws_text.shown(names, name) for name in result.columns]
    shown = [_cells_out(row, labels) for row in result.rows]
    group = spec.group_by
    group_index = next((i for i, name in enumerate(result.columns) if name.upper() == group), -1) if group else -1
    sort_now = dict(spec.sort)
    numerics = [any(index < len(row) and row[index].numeric for row in shown) for index in range(len(result.columns))]
    headers: list[HeaderOut] = []
    for index, name in enumerate(result.columns):
        upper = name.upper()
        sortable = upper in usable and index != group_index
        headers.append(
            HeaderOut(
                name=name,
                label=labels[index],
                sortable=sortable,
                sort_dir=sort_now.get(upper, "") if sortable else "",
                numeric=numerics[index],
                after_number=index > 0 and numerics[index - 1],  # a header sits like its cells (UI_RULES 4)
            )
        )

    sections = (
        _sections(user, version.sql, base.columns, spec, result.rows, shown, group_index) if group_index >= 0 else []
    )
    if len(sections) == 1 and sections[0].count == total:
        # Every row is in one group (a list filtered to one department): a heading would only repeat that value.
        sections, group_index = [], -1
    if group_index >= 0:  # the group column is the section heading, not a column of every row
        left_out = {group_index}
        name_indexes = person_name_indexes(result.columns, group_index)
        if name_indexes:  # grouped by employee: the heading is the person's name and the name columns would only repeat
            sections = [replace(s, title=person_title(s.rows[0], name_indexes, s.title)) for s in sections]
            left_out |= set(name_indexes)
        headers = [header for index, header in enumerate(headers) if index not in left_out]
        sections = [
            replace(s, rows=[[cell for index, cell in enumerate(row) if index not in left_out] for row in s.rows])
            for s in sections
        ]
        if headers:
            headers[0] = replace(headers[0], after_number=False)

    first = page * PAGE_SIZE + 1 if shown else 0
    last = page * PAGE_SIZE + len(shown)
    has_next = last < total if total is not None else len(shown) == PAGE_SIZE
    return PaneData(
        controls=True,
        headers=headers,
        rows=shown,
        sections=sections,
        conditions=plain_conditions(
            version.sql, ws_text.condition_names_of(views_of, user, version.sql, version.labels)
        ),
        group_label=ws_text.shown(names, group) if sections else "",
        cut=False,
        total=total,
        unit="мөр",
        first=first,
        last=last,
        page=page,
        paging=True,
        has_prev=page > 0,
        has_next=has_next,
        **tools,
    )
