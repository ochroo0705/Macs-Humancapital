"""The workspace exports as data: the Excel file, the print page and the copy text of a workspace tab or a saved table,
with no request, no template and no response in it. ws_views and saved_views turn these into the answers (the file, the
print page, the tab-separated text, or the 409 line); the React API reads the same functions.

`export_of` runs the source's saved SQL through ws_run under the viewer's tools (the same parsing, the same checks and
the same fallback as the table pane); nothing is saved. `catalogue_views` is passed in (as ws_pane.pane_of takes it), so
a test that replaces the catalogue seam in ws_views still applies.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import quote

from accounts.models import User

from assistant import ws_run, ws_text
from assistant.models import SavedTable, WorkspaceVersion
from assistant.ws_excel import ascii_stem, file_stem, plain_title, ws_excel_bytes, ws_tsv_text
from assistant.ws_limits import EXPORT_MAX_ROWS, EXPORT_TIMEOUT_S
from assistant.ws_pane import falls_back
from assistant.ws_query import TableQuery, effective_spec
from assistant.ws_sql import Spec, usable_columns


@dataclass(frozen=True)
class Export:
    """The rows of one export, or the Mongolian line that stands in for them when the run is not ok."""

    result: ws_run.RunResult
    cut: bool  # True when the rows stop at the ceiling (max_rows, also for a result with no usable column)
    spec: Spec
    line: str  # the Mongolian refusal line when the run is not ok; "" when there are rows to write
    names: dict[str, str] = field(default_factory=dict)  # upper-case column name -> the text shown (ws_text.names_of)

    def headers(self) -> list[str]:
        """The header line of the file or page: the same texts as the table's headers."""
        return [ws_text.shown(self.names, name) for name in self.result.columns]


@dataclass(frozen=True)
class PrintPage:
    """The print page as data: the title as page text, the date, the filter lines, the headers, the rows as cells
    (ws_text.cell_of) and the count. The page writes every value as text."""

    title: str
    today: date
    lines: list[str]
    headers: list[str]
    rows: list[list[dict[str, Any]]]
    cut: bool
    count: int


def plain_export(catalogue_views, user: User, sql: str, labels: str = "", max_rows: int = EXPORT_MAX_ROWS) -> Export:
    """The saved query's own rows up to `max_rows`, with no tool applied, through run_base. Used when no column is
    usable, and as the fallback of an empty spec whose wrapped run was refused."""
    plain = ws_run.run_base(user, sql, limit=max_rows, timeout_s=EXPORT_TIMEOUT_S)
    if plain.status != "ok":
        return Export(plain, False, Spec(), ws_text.reason_line(plain.status, plain.reason))
    names = ws_text.names_of(catalogue_views, user, sql, plain.columns, labels)
    return Export(plain, plain.cut, Spec(), "", names)


def export_of(
    catalogue_views,
    user: User,
    version: WorkspaceVersion | SavedTable | None,
    query: TableQuery,
    max_rows: int = EXPORT_MAX_ROWS,
) -> Export:
    """Every row of the version under the address's spec, up to `max_rows`. The same parsing and the same checks as the
    table pane; the page parameter is ignored and nothing is saved. `version` None is an empty tab."""
    if version is None:
        return Export(ws_run.RunResult(status="refused"), False, Spec(), ws_text.EMPTY_TAB_TEXT)
    base = ws_run.base_columns(user, version.sql)
    if base.status != "ok":
        return Export(base, False, Spec(), ws_text.reason_line(base.status, base.reason))
    usable = usable_columns(base.columns)
    if not usable:  # no tool can name a column: the saved query's own rows
        return plain_export(catalogue_views, user, version.sql, version.labels, max_rows)
    spec = effective_spec(query, version.settings, base.columns, usable)
    result, cut = ws_run.run_export(user, version.sql, base.columns, spec)
    if falls_back(result.status, spec):  # the same fallback as the table pane
        return plain_export(catalogue_views, user, version.sql, version.labels, max_rows)
    if result.status != "ok":
        return Export(result, False, spec, ws_text.reason_line(result.status, result.reason))
    names = ws_text.names_of(catalogue_views, user, version.sql, base.columns, version.labels)
    return Export(result, cut, spec, "", names)


def attachment_header(kind: str, pk: int, title: str, ext: str) -> str:
    """The Content-Disposition of a download named after the source. The title is cleaned first; the UTF-8 name is sent
    as filename*, with an ASCII name for old clients. `kind` is "ws" (a workspace tab) or "saved" (a saved table)."""
    stem = file_stem(title)
    plain = ascii_stem(stem, f"{'workspace' if kind == 'ws' else 'saved'}-{pk}")
    return f"attachment; filename=\"{plain}.{ext}\"; filename*=UTF-8''{quote(stem + '.' + ext)}"


def print_lines(spec: Spec, names: dict[str, str]) -> list[str]:
    """The filters, sort and grouping of a spec as lines for the print page."""
    lines = [f"Шүүлтүүр: {ws_text.filter_label(item, names)}" for item in spec.filters]
    if spec.sort:
        words = [
            f"{ws_text.shown(names, name)} ({'өсөх' if direction == 'asc' else 'буурах'})"
            for name, direction in spec.sort
        ]
        lines.append("Эрэмбэ: " + ", ".join(words))
    if spec.group_by:
        lines.append(f"Бүлэглэх: {ws_text.shown(names, spec.group_by)}")
    return lines


def print_page_of(export: Export, title: str, today: date) -> PrintPage:
    """The print page of an export: the title with its control characters removed, the filter lines and every row."""
    rows = [[ws_text.cell_of(value) for value in row] for row in export.result.rows]
    return PrintPage(
        title=plain_title(title),
        today=today,
        lines=print_lines(export.spec, export.names),
        headers=export.headers(),
        rows=rows,
        cut=export.cut,
        count=len(rows),
    )


def excel_of(export: Export, title: str) -> bytes:
    """The export as an .xlsx file; a file cut at the ceiling says so in its first row."""
    return ws_excel_bytes(export.headers(), export.result.rows, title, cut=export.cut)


def copy_of(export: Export) -> str:
    """The export as tab-separated text with the header line, one line per row, for the clipboard."""
    return ws_tsv_text(export.headers(), export.result.rows)
