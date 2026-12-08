"""The assistant workspace's read routes: the tab strip, one tab with its chat, a tab's table pane, the
saved-table list, one saved table and its table pane. They sit under /api/v1/assistant/workspace and
/api/v1/assistant/saved.

- GET /assistant/workspace: the viewer's tabs oldest first, the newest tab's id and the tab limit.
- GET /assistant/workspace/tabs/{pk}: one tab with its chat lines and version state.
- GET /assistant/workspace/tabs/{pk}/table: the table pane of a tab for the address (page, sort, f, cols, group).
  A tab read that carries none of those restores the saved settings; one that carries any writes them back.
- GET /assistant/workspace/tabs/{pk}/chart: the chart of a tab as WorkspaceChartOut (has_chart, status_line, chart,
  category, heads, lines). The address is not read and nothing is saved. has_chart is false, with everything else
  empty, when there is no chart page or it has neither a payload nor a line; a refused run is has_chart true with
  its status_line and no chart.
- GET /assistant/saved: the saved tables the viewer may see, narrowed by `q` and `visibility`.
- GET /assistant/saved/{pk}: one saved table; GET /assistant/saved/{pk}/table: its table pane (never writes settings).
- GET /assistant/workspace/tabs/{pk}/excel, .../print and .../copy, and GET /assistant/saved/{pk}/excel, .../print and
  .../copy: the export of a tab or a saved table under the same address (page, sort, f, cols, group). Excel is the
  .xlsx file (Content-Disposition from ws_outputs); print is WorkspacePrintOut (title, date, lines, headers, rows,
  cut, count); copy is WorkspaceCopyOut (text, rows, cut). Nothing is saved by an export. A run that cannot give rows
  is 409 {"code": "refused", "detail": text} with no file.
- POST /assistant/workspace/tabs: make an empty tab (201); past the tab limit 409 {"code": "limit", "detail": text}.
- POST /assistant/workspace/tabs/from-question/{question_id}: the tab made from one of the viewer's SQL answers (201
  when made now, 200 when the earlier one is reused).
- POST /assistant/workspace/tabs/{pk}/rename: body {"title"}; a blank title is 400 {"code": "bad_input", "detail"}.
- POST /assistant/workspace/tabs/{pk}/close: body {"current"}; the tab and its versions and messages are deleted and
  the answer says which tab opens next (next_id).
- POST /assistant/workspace/tabs/{pk}/ask: body {"q"}; one line refines the tab (200, with the flags and the chat). A
  refused or unavailable refinement is still 200 with table_changed false and the stored line in the chat; an empty
  or too long line is 400 bad_input; no provider is 404 provider_off.
- POST /assistant/workspace/tabs/{pk}/undo: goes back one version (200 with the chat and table_changed).
- POST /assistant/workspace/tabs/{pk}/save: body with the name, visibility and the table settings; saves a saved table
  (201) or is 400 bad_input with the Django line.
- POST /assistant/saved/{pk}/delete: deletes a saved table (200 {"text"}); 403 forbidden for a viewer who may not.

The services do the work (ws_pages, ws_pane, ws_query, ws_actions); these routes parse the address, call them and map
the dataclasses to the schemas. The workspace gate is checked first on every route, and a refusal (gate closed, a tab
or a saved table that is not the viewer's, or does not exist) is a 404 with its code. Every answer is `Cache-Control:
no-store`, and the refusals are built here so that they carry the same header, as in api/assistant.py.
"""

from datetime import datetime

from assistant import ws_actions, ws_gate, ws_outputs
from assistant.models import SavedTable, WorkspaceTab, WorkspaceVersion
from assistant.providers import get_provider
from assistant.ws_chartpane import ChartPage, chart_page_of
from assistant.ws_limits import MAX_TABS
from assistant.ws_pages import chat_of, saved_head, saved_rows, workspace_view
from assistant.ws_pane import CellOut, PaneData, PaneSource, pane_of
from assistant.ws_query import TableQuery
from assistant.ws_service import refine_tab
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from ninja import Query, Router, Schema
from ninja.security import django_auth

from api.popups import request_user

workspace_router = Router(tags=["assistant"])
saved_router = Router(tags=["assistant"])

CLOSED_TEXT = "Энэ боломж одоогоор идэвхгүй байна. Байгууллагын тохиргооноос асаана."  # the assistant's off line
NOT_FOUND_TEXT = "Хуудас олдсонгүй"  # the line the other routes give for a page that is not there
VIEW_TABLE = "table"  # the API always reads the table view (never the chart)
VISIBILITIES = ("shared", "private")


class WorkspaceTabRowOut(Schema):
    id: int
    title: str


class WorkspaceListOut(Schema):
    tabs: list[WorkspaceTabRowOut]  # oldest first
    newest_id: int | None  # the tab a plain open shows; None when the viewer has no tab
    max_tabs: int


class WorkspaceMessageOut(Schema):
    role: str  # "user" or "assistant"
    text: str


class WorkspaceChipOut(Schema):
    label: str  # the button's text
    text: str  # the line sent as the viewer's when the chip is pressed


class WorkspaceChatOut(Schema):
    messages: list[WorkspaceMessageOut]  # oldest first
    sql: str  # the current version's SQL; "" for an empty tab
    version_count: int
    can_undo: bool
    verify_id: int | None  # the answer the tab came from, while the table is still that answer
    verified: bool
    chips: list[WorkspaceChipOut]  # the follow-up questions for the current version (ws_suggest.chips_of)


class WorkspaceTabOut(Schema):
    id: int
    title: str
    chat: WorkspaceChatOut


class WorkspaceChartSeriesOut(Schema):
    label: str  # the series' heading
    values: list[float | None]  # one value per category; None for a gap


class WorkspaceChartData(Schema):
    kind: str  # bar, hbar, stacked, line, area, donut or pie (ws_chart.KINDS)
    labels: list[str]  # the categories, in order
    values: list[float | None]  # the first value column; None for a gap
    money: bool
    percent: bool
    value_label: str  # the heading of the value column
    series: list[WorkspaceChartSeriesOut]  # one per series; [] for a plain chart
    hrefs: list[str]  # always [] (a chart has no links)


class WorkspaceChartLineOut(Schema):
    label: str  # the category
    cells: list[str]  # the point's plain numbers as text, one per value column; "—" for no number


class WorkspaceChartOut(Schema):
    has_chart: bool  # False with everything else empty: the table shows alone, with no toggle
    status_line: str  # the line of a refused chart run (has_chart true, chart None); "" otherwise
    chart: WorkspaceChartData | None
    category: str  # the heading of the category axis; "" without a chart
    heads: list[str]  # the headings of the plain numbers
    lines: list[WorkspaceChartLineOut]


class WorkspaceRenameIn(Schema):
    title: str


class WorkspaceCloseIn(Schema):
    current: int | None = None  # the tab the viewer is on; None when unknown


class WorkspaceCloseOut(Schema):
    text: str  # the line for the viewer, naming the closed tab's title
    next_id: int | None  # the tab to open next; None when no tab remains


class WorkspaceAskIn(Schema):
    q: str  # the viewer's line, as typed (cleaned by the service)


class WorkspaceAskOut(Schema):
    chat: WorkspaceChatOut
    table_changed: bool  # a new version was saved: the table pane reloads
    title_changed: bool  # the title changed: the heading and the tab strip reload
    zero_rows: bool  # the new version has no rows: the caution line


class WorkspaceUndoOut(Schema):
    chat: WorkspaceChatOut
    table_changed: bool  # a version was removed: the table pane reloads


class WorkspaceSaveIn(Schema):
    name: str  # 1 to 80 characters once cleaned
    visibility: str = "shared"  # "shared" or "private"; any other value is saved as shared
    page: str | None = None  # the table settings of the pane, as its address carries them
    sort: list[str] = []
    f: list[str] = []
    cols: list[str] = []
    group: str | None = None


class SavedDeleteOut(Schema):
    text: str  # the line for the viewer


class WorkspaceColumnOut(Schema):
    name: str  # the form value the tools send back
    label: str  # the text shown


class WorkspaceHeaderOut(Schema):
    name: str
    label: str
    sortable: bool
    sort_dir: str  # "asc", "desc" or "" (not sorted)
    numeric: bool
    after_number: bool


class WorkspaceCellOut(Schema):
    text: str
    numeric: bool
    after_number: bool
    label: str  # the heading shown in front of the value on a phone


class WorkspaceSectionOut(Schema):
    title: str
    count: int | None
    empty: bool
    rows: list[list[WorkspaceCellOut]]


class WorkspaceFilterOut(Schema):
    column: str
    op: str
    value: str


class WorkspaceSortOut(Schema):
    column: str
    dir: str


class WorkspaceSpecOut(Schema):
    columns: list[str]
    filters: list[WorkspaceFilterOut]
    sort: list[WorkspaceSortOut]
    group: str


class WorkspacePaneOut(Schema):
    """The table pane: PaneData field for field, plus the effective spec the address means."""

    status_line: str
    empty_note: str
    unusable: int
    controls: bool
    has_chart: bool
    spec: WorkspaceSpecOut
    column_options: list[WorkspaceColumnOut]
    filters: list[str]
    headers: list[WorkspaceHeaderOut]
    rows: list[list[WorkspaceCellOut]]
    sections: list[WorkspaceSectionOut]
    conditions: list[str]
    group_label: str
    cut: bool
    total: int | None
    unit: str
    first: int
    last: int
    page: int
    paging: bool
    has_prev: bool
    has_next: bool


class WorkspacePrintOut(Schema):
    """The print page of a tab or a saved table: the title as text, the filters in words, the headers and the rows."""

    title: str  # the title with its control characters removed
    today: str  # the date of the print, YYYY-MM-DD in the site's time zone
    lines: list[str]  # the filters, the sort and the grouping in words; [] when there are none
    headers: list[str]
    rows: list[list[WorkspaceCellOut]]
    cut: bool  # True when the rows stop at the export ceiling
    count: int  # the number of rows printed


class WorkspaceCopyOut(Schema):
    """The copy of every row: tab-separated text with the header line first, one line per row."""

    text: str
    rows: int  # the lines after the header line
    cut: bool  # True when the rows stop at the export ceiling


class SavedTableRowOut(Schema):
    id: int
    name: str
    visibility: str
    visibility_label: str
    author: str  # the author's full name, else the username, else "" (deleted author)
    updated: datetime
    updated_on: str  # the date of updated in the site's time zone, YYYY-MM-DD (what the Django list shows)
    can_delete: bool


class SavedTableListOut(Schema):
    rows: list[SavedTableRowOut]
    q: str  # the search as applied (trimmed)
    visibility: str  # the visibility filter as applied: "shared", "private" or "" (all)


class SavedTableOut(Schema):
    id: int
    name: str
    visibility: str
    visibility_label: str


def _refused(status: int, form_errors: list[str], code: str) -> HttpResponse:
    """A refusal of these routes, in the error handler's body shape, marked no-store (see api/assistant.py)."""
    response = JsonResponse({"field_errors": {}, "form_errors": form_errors, "code": code}, status=status)
    response["Cache-Control"] = "no-store"
    return response


def _closed(user: object) -> bool:
    """True when the workspace gate is closed for this viewer. Looked up through the module at call time."""
    return not ws_gate.can_use_workspace(user)  # type: ignore[arg-type]


def _coded(status: int, code: str, detail: str) -> HttpResponse:
    """A refusal of a write: the code and the Mongolian line in `detail`, marked no-store."""
    response = JsonResponse({"code": code, "detail": detail}, status=status)
    response["Cache-Control"] = "no-store"
    return response


def _own_tab(user: object, pk: int) -> WorkspaceTab | None:
    """The viewer's tab with this id, else None (a tab of another viewer answers the same as a missing one)."""
    return WorkspaceTab.objects.filter(pk=pk, owner=user).first()


def _chat_out(tab: WorkspaceTab) -> WorkspaceChatOut:
    """The chat of a tab as the schema carries it. The only place a WorkspaceChatOut is built: every answer that shows a
    chat (the tab read, the ask and the undo) comes through here."""
    chat = chat_of(tab)
    return WorkspaceChatOut(
        messages=[WorkspaceMessageOut(role=role, text=text) for role, text in chat.messages],
        sql=chat.sql,
        version_count=chat.version_count,
        can_undo=chat.can_undo,
        verify_id=chat.verify_id,
        verified=chat.verified,
        chips=[WorkspaceChipOut(label=label, text=text) for label, text in chat.chips],
    )


def _chart_out(page: ChartPage | None) -> WorkspaceChartOut:
    """A chart page as the schema carries it. No page, or a page with neither a payload nor a line, is has_chart false
    with everything else empty (the table shows alone). A page with no payload but a line is a refused run: has_chart
    true, its line, no chart."""
    if page is None or (page.payload is None and not page.status_line):
        return WorkspaceChartOut(has_chart=False, status_line="", chart=None, category="", heads=[], lines=[])
    if page.payload is None:
        return WorkspaceChartOut(
            has_chart=True, status_line=page.status_line, chart=None, category="", heads=[], lines=[]
        )
    payload = page.payload
    return WorkspaceChartOut(
        has_chart=True,
        status_line="",
        chart=WorkspaceChartData(
            kind=payload["kind"],
            labels=payload["labels"],
            values=payload["values"],
            money=payload["money"],
            percent=payload["percent"],
            value_label=payload["value_label"],
            series=[WorkspaceChartSeriesOut(label=item["label"], values=item["values"]) for item in payload["series"]],
            hrefs=[],  # a chart has no links
        ),
        category=page.category,
        heads=page.heads,
        lines=[WorkspaceChartLineOut(label=label, cells=cells) for label, cells in page.lines],
    )


def _cell(cell: CellOut) -> WorkspaceCellOut:
    return WorkspaceCellOut(text=cell.text, numeric=cell.numeric, after_number=cell.after_number, label=cell.label)


def _rows(rows: list[list[CellOut]]) -> list[list[WorkspaceCellOut]]:
    return [[_cell(cell) for cell in row] for row in rows]


def _pane_out(pane: PaneData) -> WorkspacePaneOut:
    return WorkspacePaneOut(
        status_line=pane.status_line,
        empty_note=pane.empty_note,
        unusable=pane.unusable,
        controls=pane.controls,
        has_chart=pane.has_chart,
        spec=WorkspaceSpecOut(
            columns=list(pane.spec.columns),
            filters=[WorkspaceFilterOut(column=f.column, op=f.op, value=f.value) for f in pane.spec.filters],
            sort=[WorkspaceSortOut(column=name, dir=direction) for name, direction in pane.spec.sort],
            group=pane.spec.group_by,
        ),
        column_options=[WorkspaceColumnOut(name=option.name, label=option.label) for option in pane.column_options],
        filters=list(pane.filters),
        headers=[
            WorkspaceHeaderOut(
                name=header.name,
                label=header.label,
                sortable=header.sortable,
                sort_dir=header.sort_dir,
                numeric=header.numeric,
                after_number=header.after_number,
            )
            for header in pane.headers
        ],
        rows=_rows(pane.rows),
        sections=[
            WorkspaceSectionOut(title=s.title, count=s.count, empty=s.empty, rows=_rows(s.rows)) for s in pane.sections
        ],
        conditions=list(pane.conditions),
        group_label=pane.group_label,
        cut=pane.cut,
        total=pane.total,
        unit=pane.unit,
        first=pane.first,
        last=pane.last,
        page=pane.page,
        paging=pane.paging,
        has_prev=pane.has_prev,
        has_next=pane.has_next,
    )


def _address(
    page: str | None, sort: list[str] | None, f: list[str] | None, cols: list[str] | None, group: str | None
) -> TableQuery:
    """The table address as the services read it. The API always reads the table view."""
    return TableQuery(
        page=page,
        sort=tuple(sort or ()),
        f=tuple(f or ()),
        cols=tuple(cols or ()),
        group=group,
        view=VIEW_TABLE,
    )


def _export_of(user: object, version: WorkspaceVersion | SavedTable | None, query: TableQuery) -> ws_outputs.Export:
    """The export of a version under the address, up to the views' ceiling (looked up at call time, as the views do)."""
    return ws_outputs.export_of(
        ws_gate.catalogue_views,  # type: ignore[arg-type]
        user,  # type: ignore[arg-type]
        version,
        query,
        max_rows=ws_gate.EXPORT_MAX_ROWS,
    )


def _print_cell(cell: dict[str, object]) -> WorkspaceCellOut:
    """A print cell (ws_text.cell_of) as the schema carries it; the print cells have no after_number or label."""
    return WorkspaceCellOut(
        text=str(cell["text"]),
        numeric=bool(cell["numeric"]),
        after_number=bool(cell.get("after_number", False)),
        label=str(cell.get("label", "")),
    )


def _excel_answer(
    user: object, kind: str, pk: int, title: str, version: WorkspaceVersion | SavedTable | None, query: TableQuery
) -> HttpResponse:
    """The .xlsx file of a source (kind "ws" or "saved"), or the refusal line as 409 with no file."""
    export = _export_of(user, version, query)
    if export.line:
        return _coded(409, "refused", export.line)
    response = HttpResponse(ws_outputs.excel_of(export, title), content_type=ws_gate.XLSX_TYPE)
    response["Content-Disposition"] = ws_outputs.attachment_header(kind, pk, title, "xlsx")
    response["Cache-Control"] = "no-store"
    return response


def _print_answer(
    user: object, title: str, version: WorkspaceVersion | SavedTable | None, query: TableQuery
) -> HttpResponse | WorkspacePrintOut:
    """The print page of a source as data, or the refusal line as 409."""
    export = _export_of(user, version, query)
    if export.line:
        return _coded(409, "refused", export.line)
    page = ws_outputs.print_page_of(export, title, timezone.localdate())
    return WorkspacePrintOut(
        title=page.title,
        today=page.today.isoformat(),
        lines=page.lines,
        headers=page.headers,
        rows=[[_print_cell(cell) for cell in row] for row in page.rows],
        cut=page.cut,
        count=page.count,
    )


def _copy_answer(
    user: object, version: WorkspaceVersion | SavedTable | None, query: TableQuery
) -> HttpResponse | WorkspaceCopyOut:
    """The copy text of a source, or the refusal line as 409."""
    export = _export_of(user, version, query)
    if export.line:
        return _coded(409, "refused", export.line)
    return WorkspaceCopyOut(text=ws_outputs.copy_of(export), rows=len(export.result.rows), cut=export.cut)


@workspace_router.get("", response={200: WorkspaceListOut, 404: None}, auth=django_auth)
def workspace_list(request: HttpRequest, response: HttpResponse) -> HttpResponse | WorkspaceListOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    view = workspace_view(user, None)
    response["Cache-Control"] = "no-store"
    return WorkspaceListOut(
        tabs=[WorkspaceTabRowOut(id=tab.pk, title=tab.title) for tab in view.tabs],
        newest_id=view.current.pk if view.current is not None else None,
        max_tabs=MAX_TABS,
    )


@workspace_router.get("/tabs/{pk}", response={200: WorkspaceTabOut, 404: None}, auth=django_auth)
def workspace_tab(request: HttpRequest, response: HttpResponse, pk: int) -> HttpResponse | WorkspaceTabOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    try:
        tab = workspace_view(user, pk).current
    except WorkspaceTab.DoesNotExist:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    if tab is None:  # workspace_view with a pk always names that tab; a missing tab is the same 404 as below
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    response["Cache-Control"] = "no-store"
    return WorkspaceTabOut(id=tab.pk, title=tab.title, chat=_chat_out(tab))


@workspace_router.get("/tabs/{pk}/table", response={200: WorkspacePaneOut, 404: None}, auth=django_auth)
def workspace_table(
    request: HttpRequest,
    response: HttpResponse,
    pk: int,
    page: str | None = None,
    sort: Query[list[str] | None] = None,
    f: Query[list[str] | None] = None,
    cols: Query[list[str] | None] = None,
    group: str | None = None,
) -> HttpResponse | WorkspacePaneOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    try:
        tab = workspace_view(user, pk).current
    except WorkspaceTab.DoesNotExist:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    if tab is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    source = PaneSource(kind="ws", pk=tab.pk, title=tab.title, version=tab.current(), persist=True)
    pane = pane_of(ws_gate.catalogue_views, user, source, _address(page, sort, f, cols, group))
    response["Cache-Control"] = "no-store"
    return _pane_out(pane)


@workspace_router.get("/tabs/{pk}/chart", response={200: WorkspaceChartOut, 404: None}, auth=django_auth)
def workspace_chart(request: HttpRequest, response: HttpResponse, pk: int) -> HttpResponse | WorkspaceChartOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    try:
        tab = workspace_view(user, pk).current
    except WorkspaceTab.DoesNotExist:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    if tab is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    response["Cache-Control"] = "no-store"
    return _chart_out(chart_page_of(ws_gate.catalogue_views, user, tab.current()))


@saved_router.get("", response={200: SavedTableListOut, 404: None}, auth=django_auth)
def saved_list(
    request: HttpRequest, response: HttpResponse, q: str = "", visibility: str = ""
) -> HttpResponse | SavedTableListOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    q = q.strip()
    visibility = visibility if visibility in VISIBILITIES else ""
    response["Cache-Control"] = "no-store"
    return SavedTableListOut(
        rows=[
            SavedTableRowOut(
                id=row.id,
                name=row.name,
                visibility=row.visibility,
                visibility_label=row.visibility_label,
                author=row.author,
                updated=row.updated,
                updated_on=timezone.localtime(row.updated).date().isoformat(),
                can_delete=row.can_delete,
            )
            for row in saved_rows(user, q, visibility)
        ],
        q=q,
        visibility=visibility,
    )


def _visible_table(user: object, pk: int) -> SavedTable | None:
    """The saved table when the viewer may see it, else None (an id that does not exist gives the same answer)."""
    try:
        return saved_head(user, pk)  # type: ignore[arg-type]
    except SavedTable.DoesNotExist:
        return None


@saved_router.get("/{pk}", response={200: SavedTableOut, 404: None}, auth=django_auth)
def saved_table(request: HttpRequest, response: HttpResponse, pk: int) -> HttpResponse | SavedTableOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    table = _visible_table(user, pk)
    if table is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    response["Cache-Control"] = "no-store"
    return SavedTableOut(
        id=table.pk,
        name=table.name,
        visibility=table.visibility,
        visibility_label=table.get_visibility_display(),
    )


@saved_router.get("/{pk}/table", response={200: WorkspacePaneOut, 404: None}, auth=django_auth)
def saved_table_pane(
    request: HttpRequest,
    response: HttpResponse,
    pk: int,
    page: str | None = None,
    sort: Query[list[str] | None] = None,
    f: Query[list[str] | None] = None,
    cols: Query[list[str] | None] = None,
    group: str | None = None,
) -> HttpResponse | WorkspacePaneOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    table = _visible_table(user, pk)
    if table is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    # persist=False: a saved table's settings are never written back by a read.
    source = PaneSource(kind="saved", pk=table.pk, title=table.name, version=table, persist=False)
    pane = pane_of(ws_gate.catalogue_views, user, source, _address(page, sort, f, cols, group))
    response["Cache-Control"] = "no-store"
    return _pane_out(pane)


@workspace_router.get("/tabs/{pk}/excel", response={200: None, 404: None, 409: None}, auth=django_auth)
def workspace_excel(
    request: HttpRequest,
    response: HttpResponse,
    pk: int,
    page: str | None = None,
    sort: Query[list[str] | None] = None,
    f: Query[list[str] | None] = None,
    cols: Query[list[str] | None] = None,
    group: str | None = None,
) -> HttpResponse:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    tab = _own_tab(user, pk)
    if tab is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    return _excel_answer(user, "ws", tab.pk, tab.title, tab.current(), _address(page, sort, f, cols, group))


@workspace_router.get("/tabs/{pk}/print", response={200: WorkspacePrintOut, 404: None, 409: None}, auth=django_auth)
def workspace_print(
    request: HttpRequest,
    response: HttpResponse,
    pk: int,
    page: str | None = None,
    sort: Query[list[str] | None] = None,
    f: Query[list[str] | None] = None,
    cols: Query[list[str] | None] = None,
    group: str | None = None,
) -> HttpResponse | WorkspacePrintOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    tab = _own_tab(user, pk)
    if tab is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    response["Cache-Control"] = "no-store"
    return _print_answer(user, tab.title, tab.current(), _address(page, sort, f, cols, group))


@workspace_router.get("/tabs/{pk}/copy", response={200: WorkspaceCopyOut, 404: None, 409: None}, auth=django_auth)
def workspace_copy(
    request: HttpRequest,
    response: HttpResponse,
    pk: int,
    page: str | None = None,
    sort: Query[list[str] | None] = None,
    f: Query[list[str] | None] = None,
    cols: Query[list[str] | None] = None,
    group: str | None = None,
) -> HttpResponse | WorkspaceCopyOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    tab = _own_tab(user, pk)
    if tab is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    response["Cache-Control"] = "no-store"
    return _copy_answer(user, tab.current(), _address(page, sort, f, cols, group))


@workspace_router.post("/tabs", response={201: WorkspaceTabRowOut, 404: None, 409: None}, auth=django_auth)
def workspace_new(request: HttpRequest, response: HttpResponse) -> HttpResponse | tuple[int, WorkspaceTabRowOut]:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    tab, outcome = ws_actions.new(user)  # type: ignore[arg-type]
    if tab is None:
        return _coded(409, outcome.code, outcome.text)
    response["Cache-Control"] = "no-store"
    return 201, WorkspaceTabRowOut(id=tab.pk, title=tab.title)


@workspace_router.post(
    "/tabs/from-question/{question_id}",
    response={200: WorkspaceTabRowOut, 201: WorkspaceTabRowOut, 404: None, 409: None},
    auth=django_auth,
)
def workspace_from_question(
    request: HttpRequest, response: HttpResponse, question_id: int
) -> HttpResponse | tuple[int, WorkspaceTabRowOut]:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    reused = WorkspaceTab.objects.filter(owner=user, source_id=question_id).exists()  # type: ignore[misc]
    tab, outcome = ws_actions.open_question(user, question_id)  # type: ignore[arg-type]
    if outcome.code == ws_actions.CODE_NOT_FOUND:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    if tab is None:
        return _coded(409, outcome.code, outcome.text)
    response["Cache-Control"] = "no-store"
    return (200 if reused else 201), WorkspaceTabRowOut(id=tab.pk, title=tab.title)


@workspace_router.post(
    "/tabs/{pk}/rename",
    response={200: WorkspaceTabRowOut, 400: None, 404: None},
    auth=django_auth,
)
def workspace_rename(
    request: HttpRequest, response: HttpResponse, pk: int, payload: WorkspaceRenameIn
) -> HttpResponse | WorkspaceTabRowOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    tab = _own_tab(user, pk)
    if tab is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    outcome = ws_actions.rename_tab(tab, payload.title)
    if not outcome.ok:
        return _coded(400, outcome.code, outcome.text)
    response["Cache-Control"] = "no-store"
    return WorkspaceTabRowOut(id=tab.pk, title=tab.title)


@workspace_router.post(
    "/tabs/{pk}/close",
    response={200: WorkspaceCloseOut, 404: None},
    auth=django_auth,
)
def workspace_close(
    request: HttpRequest, response: HttpResponse, pk: int, payload: WorkspaceCloseIn
) -> HttpResponse | WorkspaceCloseOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    tab = _own_tab(user, pk)
    if tab is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    outcome = ws_actions.close_tab(tab)
    next_id = ws_actions.next_tab_after_close(user, pk, payload.current)
    response["Cache-Control"] = "no-store"
    return WorkspaceCloseOut(text=outcome.text, next_id=next_id)


@workspace_router.post(
    "/tabs/{pk}/ask",
    response={200: WorkspaceAskOut, 400: None, 404: None},
    auth=django_auth,
)
def workspace_ask(
    request: HttpRequest, response: HttpResponse, pk: int, payload: WorkspaceAskIn
) -> HttpResponse | WorkspaceAskOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    tab = _own_tab(user, pk)
    if tab is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    # ws_actions.ask calls refine_tab outside any transaction.atomic block. The seams are passed from this module, so
    # the tests can replace get_provider and refine_tab here (as the retired Django workspace view did).
    outcome = ws_actions.ask(
        user,
        tab,
        payload.q,
        timezone.localdate(),
        provider_of=get_provider,
        refine=refine_tab,
    )
    if outcome.code == ws_actions.CODE_NOT_FOUND:  # the tab was closed while the line was being answered
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    if not outcome.ok:
        status = 404 if outcome.code == ws_actions.CODE_PROVIDER_OFF else 400
        return _coded(status, outcome.code, outcome.text)
    response["Cache-Control"] = "no-store"
    return WorkspaceAskOut(
        chat=_chat_out(tab),
        table_changed=outcome.table_changed,
        title_changed=outcome.title_changed,
        zero_rows=outcome.zero_rows,
    )


@workspace_router.post("/tabs/{pk}/undo", response={200: WorkspaceUndoOut, 404: None}, auth=django_auth)
def workspace_undo(request: HttpRequest, response: HttpResponse, pk: int) -> HttpResponse | WorkspaceUndoOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    tab = _own_tab(user, pk)
    if tab is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    removed = ws_actions.undo_tab(user, tab)
    response["Cache-Control"] = "no-store"
    return WorkspaceUndoOut(chat=_chat_out(tab), table_changed=removed)


@workspace_router.post(
    "/tabs/{pk}/save",
    response={201: SavedTableOut, 400: None, 404: None},
    auth=django_auth,
)
def workspace_save(
    request: HttpRequest, response: HttpResponse, pk: int, payload: WorkspaceSaveIn
) -> HttpResponse | tuple[int, SavedTableOut]:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    tab = _own_tab(user, pk)
    if tab is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    query = _address(payload.page, payload.sort, payload.f, payload.cols, payload.group)
    table, outcome = ws_actions.save_table(user, tab, payload.name, payload.visibility, query)
    if table is None:
        return _coded(400, outcome.code, outcome.text)
    response["Cache-Control"] = "no-store"
    return 201, SavedTableOut(
        id=table.pk,
        name=table.name,
        visibility=table.visibility,
        visibility_label=table.get_visibility_display(),
    )


@saved_router.get("/{pk}/excel", response={200: None, 404: None, 409: None}, auth=django_auth)
def saved_excel(
    request: HttpRequest,
    response: HttpResponse,
    pk: int,
    page: str | None = None,
    sort: Query[list[str] | None] = None,
    f: Query[list[str] | None] = None,
    cols: Query[list[str] | None] = None,
    group: str | None = None,
) -> HttpResponse:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    table = _visible_table(user, pk)
    if table is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    return _excel_answer(user, "saved", table.pk, table.name, table, _address(page, sort, f, cols, group))


@saved_router.get("/{pk}/print", response={200: WorkspacePrintOut, 404: None, 409: None}, auth=django_auth)
def saved_print(
    request: HttpRequest,
    response: HttpResponse,
    pk: int,
    page: str | None = None,
    sort: Query[list[str] | None] = None,
    f: Query[list[str] | None] = None,
    cols: Query[list[str] | None] = None,
    group: str | None = None,
) -> HttpResponse | WorkspacePrintOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    table = _visible_table(user, pk)
    if table is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    response["Cache-Control"] = "no-store"
    return _print_answer(user, table.name, table, _address(page, sort, f, cols, group))


@saved_router.get("/{pk}/copy", response={200: WorkspaceCopyOut, 404: None, 409: None}, auth=django_auth)
def saved_copy(
    request: HttpRequest,
    response: HttpResponse,
    pk: int,
    page: str | None = None,
    sort: Query[list[str] | None] = None,
    f: Query[list[str] | None] = None,
    cols: Query[list[str] | None] = None,
    group: str | None = None,
) -> HttpResponse | WorkspaceCopyOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    table = _visible_table(user, pk)
    if table is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    response["Cache-Control"] = "no-store"
    return _copy_answer(user, table, _address(page, sort, f, cols, group))


@saved_router.post("/{pk}/delete", response={200: SavedDeleteOut, 403: None, 404: None}, auth=django_auth)
def saved_delete(request: HttpRequest, response: HttpResponse, pk: int) -> HttpResponse | SavedDeleteOut:
    user = request_user(request)
    if _closed(user):
        return _refused(404, [CLOSED_TEXT], "workspace_off")
    table = _visible_table(user, pk)
    if table is None:
        return _refused(404, [NOT_FOUND_TEXT], "not_found")
    outcome = ws_actions.delete_saved(user, table)
    if outcome.code == ws_actions.CODE_FORBIDDEN:
        return _coded(403, outcome.code, outcome.text)
    response["Cache-Control"] = "no-store"
    return SavedDeleteOut(text=outcome.text)
