"""The workspace page (`assistant:workspace`): the tab strip, the table and chat panes, and the new / rename / close
actions on a tab.

Access is one gate, `can_use_workspace`: the role permission «Туслах ашиглах», the governed SQL switch on, the governed database ready, and a non-empty
catalogue for the viewer. A user who fails it gets 404 on every workspace view, and no nav entry (accounts/nav.py).
Every view fetches a tab with `get_object_or_404(WorkspaceTab, pk=pk, owner=user)`: ws_service does not check owners.
The new, rename and close actions are plain POST forms that redirect back, so they work without script.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlencode

from accounts.models import User
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from hr_sql.host import HrHost

from assistant import sqlanswer, ws_actions, ws_outputs, ws_pane, ws_run, ws_text
from assistant.models import HelpQuestion, WorkspaceTab
from assistant.providers import get_provider
from assistant.ws_chart import ChartSpec, chart_spec_from_json
from assistant.ws_chartpane import ChartPage, chart_page_of, chart_table, figure_text, spec_page_of
from assistant.ws_limits import EXPORT_MAX_ROWS, MAX_TABS
from assistant.ws_pages import chat_of, workspace_view
from assistant.ws_query import TableQuery
from assistant.ws_service import (
    WorkspaceLimit,
    new_tab,
    refine_tab,
    tabs_of,
)
from assistant.ws_sql import Spec
from assistant.ws_suggest import chips_of

logger = logging.getLogger(__name__)

# The write rules moved to ws_actions.py; the constants keep their old names here (the tests import some of them).
EMPTY_TITLE_TEXT = ws_actions.EMPTY_TITLE_TEXT
CHAT_MAX_CHARS = ws_actions.CHAT_MAX_CHARS
CHAT_EMPTY_TEXT = ws_actions.CHAT_EMPTY_TEXT
CHAT_TOO_LONG_TEXT = ws_actions.CHAT_TOO_LONG_TEXT
SAVE_NAME_TEXT = ws_actions.SAVE_NAME_TEXT
SAVE_EMPTY_TEXT = ws_actions.SAVE_EMPTY_TEXT
SAVED_TEXT = ws_actions.SAVED_TEXT
SAVE_NAME_MAX = ws_actions.SAVE_NAME_MAX
SAVE_VISIBILITIES = ws_actions.SAVE_VISIBILITIES
GATE_CACHE_SECONDS = 60  # the gate answer per user is kept this long, shared by the views and the top bar
CHAT_ERROR_HEADER = "X-Chat-Error"  # set on a refused line: the form swaps its fragment in, with the error line

# The text helpers live in ws_text.py. The names below keep the old private names for the tests and
# saved_views.py; they are the same objects, not copies.
TABLE_REASONS = ws_text.TABLE_REASONS
OP_LABELS = ws_text.OP_LABELS
SHOWN_DECIMALS = ws_text.SHOWN_DECIMALS
number_text = ws_text.number_text
_cell = ws_text.cell_of
_cells = ws_text.cells_of
_reason_line = ws_text.reason_line
_shown = ws_text.shown
_filter_label = ws_text.filter_label
_model_labels = ws_text.model_labels_of
EMPTY_TAB_TEXT = ws_text.EMPTY_TAB_TEXT  # moved to ws_text; kept importable here
EMPTY_GROUP_TEXT = ws_pane.EMPTY_GROUP_TEXT  # moved to ws_pane; kept importable here
PERSON_ID = ws_pane.PERSON_ID
PERSON_NAME_COLUMNS = ws_pane.PERSON_NAME_COLUMNS
_falls_back = ws_pane.falls_back
_nothing_to_clear = ws_pane.nothing_to_clear
VIEW_TABLE = "table"  # the table pane's view: the tools and the rows (the default)
VIEW_CHART = "chart"  # the other view (?view=chart): the chart and its numbers, only for a version with a valid chart


def _catalogue_views(user: User) -> tuple:
    """The views the viewer may read. A module-level seam: the tests replace it, so no Firebird is needed."""
    return HrHost().catalogue_for(user).views


USE_PERMISSION = "assistant.use_assistant"  # «Туслах ашиглах», set per role on the role form


def _may_use(user: User) -> bool:
    """Whether the viewer's role carries «Туслах ашиглах». A module-level seam: most tests replace it (conftest.py)."""
    return user.has_perm(USE_PERMISSION)


def _gate(user: User) -> bool:
    """The gate itself: permission, switch on, governed database ready, at least one view. May raise (not caught)."""
    if not _may_use(user):
        return False
    if not sqlanswer._setting_enabled():
        return False
    if not sqlanswer._database_ready():
        return False
    return bool(_catalogue_views(user))


def can_use_workspace(user: User | AnonymousUser) -> bool:
    """The workspace gate: «Туслах ашиглах» on the role, switch on, governed database ready, and at least one view.

    The answer per signed-in user is cached for GATE_CACHE_SECONDS (only the boolean; never an exception). An
    anonymous user answers False without touching the cache or the database.
    Fails closed: an error while the gate is worked out answers False (the views then 404, the nav shows no entry).
    Only the exception's type name is logged, never its message, which can carry a database detail.
    Switching governed SQL off, or revoking a view, may take up to 60 s to show on the page; every run and refine
    re-checks it live.
    """
    if not isinstance(user, User) or not user.is_authenticated:
        return False
    key = f"ws_gate:{user.pk}"
    try:
        cached = cache.get(key)
        if cached is not None:
            return bool(cached)
        allowed = _gate(user)
        cache.set(key, allowed, GATE_CACHE_SECONDS)
        return allowed
    except Exception as exc:
        logger.warning("workspace gate failed: %s", type(exc).__name__)
        return False


def _gated_user(request: HttpRequest) -> User:
    """The signed-in viewer, or 404 when the workspace gate is closed for them. The result is kept on the request, so
    the nav (accounts/nav.py) reads it instead of building the catalogue again."""
    user = request.user
    assert isinstance(user, User)
    allowed: bool | None = getattr(request, "_sees_workspace", None)
    if allowed is None:
        allowed = can_use_workspace(user)
        request._sees_workspace = allowed  # type: ignore[attr-defined]
    if not allowed:
        raise Http404
    return user


@login_required
def workspace(request: HttpRequest, pk: int | None = None) -> HttpResponse:
    """The workspace page. `workspace/` opens the newest tab; `workspace/<pk>/` opens the given tab of the viewer.
    A viewer with no tab at all gets one empty tab made and opened, so the chat box is ready at once."""
    user = _gated_user(request)
    try:
        page = workspace_view(user, pk)
    except WorkspaceTab.DoesNotExist:
        raise Http404 from None
    if pk is None and not page.tabs:
        try:
            return redirect("assistant:workspace_tab", pk=new_tab(user).pk)
        except WorkspaceLimit:
            pass  # cannot happen with no tabs; fall through to the empty page
    return render(
        request,
        "assistant/workspace.html",
        {"tabs": page.tabs, "current": page.current, "max_tabs": MAX_TABS},
    )


@login_required
@require_POST
def ws_new(request: HttpRequest) -> HttpResponse:
    """Make an empty tab and open it. Past the tab limit the viewer is sent back with a message."""
    user = _gated_user(request)
    tab, outcome = ws_actions.new(user)
    if tab is None:
        messages.error(request, outcome.text)
        return redirect("assistant:workspace")
    return redirect("assistant:workspace_tab", pk=tab.pk)


@login_required
@require_POST
def ws_open(request: HttpRequest, question_id: int) -> HttpResponse:
    """Open the workspace tab made from one of the viewer's governed SQL answers (made on the first press, reused
    after). Someone else's question, a non-SQL one or one whose SQL no longer passes the checker answers 404. Past the
    tab limit the viewer is sent back to the workspace with the message."""
    user = _gated_user(request)
    get_object_or_404(HelpQuestion, pk=question_id, user=user)
    tab, outcome = ws_actions.open_question(user, question_id)
    if outcome.code == ws_actions.CODE_NOT_FOUND:
        raise Http404
    if tab is None:
        messages.error(request, outcome.text)
        return redirect("assistant:workspace")
    return redirect("assistant:workspace_tab", pk=tab.pk)


@login_required
@require_POST
def ws_rename(request: HttpRequest, pk: int) -> HttpResponse:
    """Change the title of one of the viewer's tabs."""
    user = _gated_user(request)
    tab = get_object_or_404(WorkspaceTab, pk=pk, owner=user)
    outcome = ws_actions.rename_tab(tab, request.POST.get("title", ""))
    if not outcome.ok:
        messages.error(request, outcome.text)
    return redirect("assistant:workspace_tab", pk=tab.pk)


@login_required
@require_POST
def ws_close(request: HttpRequest, pk: int) -> HttpResponse:
    """Delete one of the viewer's tabs with its versions and messages; the newest remaining tab opens."""
    user = _gated_user(request)
    tab = get_object_or_404(WorkspaceTab, pk=pk, owner=user)
    outcome = ws_actions.close_tab(tab)
    messages.success(request, outcome.text)
    # Closing another tab from the strip keeps the viewer on the tab they are on, like a browser.
    keep = request.POST.get("current", "")
    current = int(keep) if keep.isdigit() else None
    next_id = ws_actions.next_tab_after_close(user, pk, current)
    # The current tab is kept only when it is the one that opens; otherwise the plain workspace opens the newest tab.
    if next_id is not None and next_id == current:
        return redirect("assistant:workspace_tab", next_id)
    return redirect("assistant:workspace")


def _pairs(spec: Spec, skip: str = "") -> list[tuple[str, str]]:
    """The spec as address parameters, leaving out the group named by `skip` ("sort", "f", "cols" or "group")."""
    pairs: list[tuple[str, str]] = []
    if skip != "sort":
        pairs += [("sort", f"{name}:{direction}") for name, direction in spec.sort]
    if skip != "f":
        pairs += [("f", f"{item.column}|{item.op}|{item.value}") for item in spec.filters]
    if skip != "cols" and spec.columns:
        pairs.append(("cols", ",".join(spec.columns)))
    if skip != "group" and spec.group_by:
        pairs.append(("group", spec.group_by))
    return pairs


@dataclass(frozen=True)
class _Source:
    """What a table pane is built from: a workspace tab ("ws") or, later, a saved table ("saved"). `kind` is the URL
    name prefix of the table, excel, print and copy addresses."""

    kind: str
    pk: int
    title: str
    version: Any  # has .sql, .labels, .settings (WorkspaceVersion or SavedTable); None for an empty tab
    persist: bool  # True: the effective spec is written back to the version (workspace only)
    tab: Any = None  # the WorkspaceTab for kind "ws", else None (templates read it)


def _tab_source(tab: WorkspaceTab) -> _Source:
    """The source of a workspace tab: its current version, and the spec is saved back to it."""
    return _Source(kind="ws", pk=tab.pk, title=tab.title, version=tab.current(), persist=True, tab=tab)


def _url(source: _Source, what: str) -> str:
    """The address of one of the source's views: what is "table", "excel", "print" or "copy"."""
    return reverse(f"assistant:{source.kind}_{what}", args=[source.pk])


def _table_url(source: _Source, spec: Spec, page: int = 0) -> str:
    """The table address for this spec and page. The page is always written, so every such address has a query
    string and the view never restores the saved settings for it."""
    query = urlencode(_pairs(spec) + [("page", str(page))])
    return f"{_url(source, 'table')}?{query}"


def _export_query(spec: Spec) -> str:
    """The query string of the export addresses (Excel, print, copy): the spec's parameters and page 0, so the file
    never restores saved settings on its own. Export ignores the page; it is written only to match the table."""
    return urlencode(_pairs(spec) + [("page", "0")])


def _names(user: User, sql: str, columns: tuple[str, ...], model_labels: str = "") -> dict[str, str]:
    """The column names the table shows for a version (ws_text.names_of). _catalogue_views is looked up at call
    time, so a test that replaces that seam still applies."""
    return ws_text.names_of(_catalogue_views, user, sql, columns, model_labels)


def _condition_names(user: User, sql: str, model_labels: str = "") -> dict[str, str]:
    """The labels of the columns the conditions name (ws_text.condition_names_of), with the same seam."""
    return ws_text.condition_names_of(_catalogue_views, user, sql, model_labels)


_print_lines = ws_outputs.print_lines  # the print page's filter, sort and group lines (ws_outputs)


def _line_context(source: _Source, line: str) -> dict[str, object]:
    """A pane with one line and no table, no controls."""
    return {
        "tab": source.tab,
        "source": source,
        "table_url": _url(source, "table"),
        "status_line": line,
        "controls": False,
        "headers": [],
        "rows": [],
        "cut": False,
        "paging": False,
        "unusable": 0,
    }


def _controls_context(
    source: _Source, spec: Spec, usable: tuple[str, ...], unusable: int, names: dict[str, str]
) -> dict[str, object]:
    """The toolbar, chips and form addresses for this spec. Built even when the run is refused, so the viewer can
    always clear the filters from the pane. The export addresses carry the same spec (all rows, not the page).
    Every choice carries the column name (the form value) and its label (the text shown)."""
    export = _export_query(spec)
    return {
        "tab": source.tab,
        "source": source,
        "table_url": _url(source, "table"),
        "controls": True,
        "unusable": unusable,
        "column_options": [{"name": name, "label": _shown(names, name)} for name in usable],
        "has_state": bool(spec.filters or spec.sort or spec.columns or spec.group_by),
        "clear_url": _table_url(source, Spec()),
        "excel_url": f"{_url(source, 'excel')}?{export}",
        "print_url": f"{_url(source, 'print')}?{export}",
        "copy_url": f"{_url(source, 'copy')}?{export}",
        "filters": [
            {
                "label": _filter_label(item, names),
                "remove_url": _table_url(source, replace(spec, filters=spec.filters[:i] + spec.filters[i + 1 :])),
            }
            for i, item in enumerate(spec.filters)
        ],
        "op_choices": list(OP_LABELS.items()),
        "column_choices": [
            {"name": name, "label": _shown(names, name), "checked": not spec.columns or name in spec.columns}
            for name in usable
        ],
        "group_choices": [
            {"name": name, "label": _shown(names, name), "selected": name == spec.group_by} for name in usable
        ],
        "keep_filter": _pairs(spec) + [("page", "0")],
        "keep_cols": _pairs(spec, "cols") + [("page", "0")],
        "keep_group": _pairs(spec, "group") + [("page", "0")],
        # Only a workspace tab can be saved as a saved table; the saved page has no save pop-up.
        "save_url": reverse("assistant:ws_save_table", args=[source.pk]) if source.kind == "ws" else "",
        "keep_all": _pairs(spec),
    }


def _view_url(source: _Source, request: HttpRequest, view: str) -> str:
    """The table address with the other parameters of this address kept. The chart is the default view, so its
    address has no `view`; the table address sets `view=table`. With no other parameter the bare address restores the
    saved table settings."""
    pairs = [(name, value) for name in request.GET for value in request.GET.getlist(name) if name != "view"]
    if view == VIEW_TABLE:
        pairs.append(("view", VIEW_TABLE))
    query = urlencode(pairs)
    return f"{_url(source, 'table')}?{query}" if query else _url(source, "table")


def _view_context(request: HttpRequest, source: _Source, has_chart: bool) -> dict[str, object]:
    """The Table / Chart toggle of the pane: whether the version has a chart, the view on screen and the two addresses.
    A version with a valid chart shows the chart first; `?view=table` (and a version with no chart) shows the table. A
    refresh of the pane keeps the view only through the address, so the chart stays the default on every reload."""
    view = VIEW_TABLE if not has_chart or request.GET.get("view") == VIEW_TABLE else VIEW_CHART
    return {
        "has_chart": has_chart,
        "view": view,
        "table_view_url": _view_url(source, request, VIEW_TABLE),
        "chart_view_url": _view_url(source, request, VIEW_CHART),
    }


def _chart_body(page: ChartPage) -> dict[str, object]:
    """The chart pane's context from a ChartPage: the payload and its plain numbers, or the refusal line only."""
    if page.payload is None:
        return {"chart_json": None, "status_line": page.status_line} if page.status_line else {"chart_json": None}
    return {
        "chart_json": page.payload,
        "chart_category": page.category,
        "chart_heads": page.heads,
        "chart_rows": page.lines,
    }


def _chart_pane_context(user: User, sql: str, labels: str, spec: ChartSpec) -> dict[str, object]:
    """The chart view's context for a saved SQL and a valid spec (ws_chartpane.spec_page_of). Kept under its name for
    the callers that still use it; the table pane reads the ChartPage itself."""
    return _chart_body(spec_page_of(_catalogue_views, user, sql, labels, spec))


_figure_text = figure_text  # moved to ws_chartpane unchanged; kept importable under the old name
_chart_table = chart_table  # moved to ws_chartpane unchanged; kept importable under the old name


def _table_context(request: HttpRequest, user: User, source: _Source) -> dict[str, object]:
    """Everything the table pane shows: the tools and the rows, or with ?view=chart the chart and its numbers when the
    version has a valid chart (a saved table never does). Runs the source's current SQL through ws_run (base columns,
    one page, the total). The effective spec is saved on the current version only after the page run is ok, and only
    when the source persists (a workspace tab)."""
    version = source.version
    if version is None:
        return {**_line_context(source, ""), "empty_note": EMPTY_TAB_TEXT}

    base = ws_run.base_columns(user, version.sql)
    if base.status != "ok":
        return _line_context(source, _reason_line(base.status, base.reason))

    chart = chart_spec_from_json(getattr(version, "chart", ""), base.columns)
    if chart is not None and request.GET.get("view") != VIEW_TABLE:
        page = chart_page_of(_catalogue_views, user, version, base=base)
        if page is not None and (page.payload is not None or page.status_line):
            return {**_view_context(request, source, True), **_chart_body(page)}
        # The spec is valid but its rows make no chart (text values, no rows, no numbers): the table, with no toggle.
        return {**_view_context(request, source, False), **_table_body(request, user, source, base)}
    return {**_view_context(request, source, chart is not None), **_table_body(request, user, source, base)}


def _pane_source(source: _Source) -> ws_pane.PaneSource:
    """The pane's own view of a source (ws_pane reads only these fields)."""
    return ws_pane.PaneSource(
        kind=source.kind, pk=source.pk, title=source.title, version=source.version, persist=source.persist
    )


def _header_context(source: _Source, spec: Spec, header: ws_pane.HeaderOut) -> dict[str, object]:
    """One column heading with its sort address and marks. The next sort direction flips an ascending column."""
    next_direction = "desc" if header.sort_dir == "asc" else "asc"
    return {
        "name": header.name,
        "label": header.label,
        "sort_url": (
            _table_url(source, replace(spec, sort=((header.name.upper(), next_direction),))) if header.sortable else ""
        ),
        "mark": {"asc": "↑", "desc": "↓"}.get(header.sort_dir, ""),
        "aria_sort": {"asc": "ascending", "desc": "descending"}.get(header.sort_dir, ""),
        "mark_title": {"asc": "өсөхөөр", "desc": "буурахаар"}.get(header.sort_dir, ""),
        "numeric": header.numeric,
        "after_number": header.after_number,
    }


def _cell_context(cell: ws_pane.CellOut) -> dict[str, object]:
    return {"text": cell.text, "numeric": cell.numeric, "after_number": cell.after_number, "label": cell.label}


def _table_body(request: HttpRequest, user: User, source: _Source, base: ws_run.RunResult) -> dict[str, object]:
    """The table view of the pane, as the template reads it: ws_pane.pane_of builds the data (the effective spec, the
    one governed page run, the total, groups, paging) from the base run the caller already made; this adds the
    addresses."""
    pane = ws_pane.pane_of(_catalogue_views, user, _pane_source(source), TableQuery.from_get(request.GET), base=base)
    if pane.controls:
        usable = tuple(option.name for option in pane.column_options)
        names = {option.name: option.label for option in pane.column_options}
        body: dict[str, object] = {
            **_controls_context(source, pane.spec, usable, pane.unusable, names),
            "status_line": pane.status_line,
        }
    else:
        body = {**_line_context(source, pane.status_line), "unusable": pane.unusable}
    body.update(
        headers=[_header_context(source, pane.spec, header) for header in pane.headers],
        rows=[[_cell_context(cell) for cell in row] for row in pane.rows],
        cut=pane.cut,
        paging=pane.paging,
    )
    if pane.empty_note:
        body["empty_note"] = pane.empty_note
    if pane.paging:
        body.update(
            sections=[
                {
                    "title": section.title,
                    "count": section.count,
                    "empty": section.empty,
                    "rows": [[_cell_context(cell) for cell in row] for row in section.rows],
                }
                for section in pane.sections
            ],
            conditions=pane.conditions,
            group_label=pane.group_label,
            total=pane.total,
            unit=pane.unit,
            first=pane.first,
            last=pane.last,
            prev_url=_table_url(source, pane.spec, pane.page - 1) if pane.has_prev else "",
            next_url=_table_url(source, pane.spec, pane.page + 1) if pane.has_next else "",
        )
    return body


@login_required
@require_GET
def ws_table(request: HttpRequest, pk: int) -> HttpResponse:
    """The table pane of one of the viewer's tabs. An htmx request gets the pane alone; a plain request (no script)
    gets the whole workspace page with the pane in it, so the links still work."""
    user = _gated_user(request)
    tab = get_object_or_404(WorkspaceTab, pk=pk, owner=user)
    source = _tab_source(tab)
    context = _table_context(request, user, source)
    # A back or forward step restores the pushed address with HX-History-Restore-Request: that is a whole page to
    # draw, not a fragment for the pane.
    fragment = (
        request.headers.get("HX-Request") == "true" and request.headers.get("HX-History-Restore-Request") != "true"
    )
    if fragment:
        return render(request, "assistant/_ws_table.html", context)
    return render(
        request,
        "assistant/workspace.html",
        {"tabs": tabs_of(user), "current": tab, "max_tabs": MAX_TABS, "table": True, **context},
    )


XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TEXT_TYPE = "text/plain; charset=utf-8"
EXPORT_REFUSED = 409  # an export that cannot run answers with its Mongolian line (plain text) and no file


_Export = ws_outputs.Export  # the export result (ws_outputs); the name stays importable from here


def _export(request: HttpRequest, user: User, source: _Source) -> _Export:
    """Every row of the source's current version under the address's spec, up to EXPORT_MAX_ROWS (ws_outputs). The
    seam _catalogue_views is looked up at call time, so a test that replaces it still applies."""
    return ws_outputs.export_of(
        _catalogue_views,
        user,
        source.version,
        TableQuery.from_get(request.GET),
        max_rows=EXPORT_MAX_ROWS,
    )


def _attachment(source: _Source, ext: str) -> str:
    """The Content-Disposition of a download named after the source (ws_outputs.attachment_header)."""
    return ws_outputs.attachment_header(source.kind, source.pk, source.title, ext)


@login_required
@require_GET
def ws_excel(request: HttpRequest, pk: int) -> HttpResponse:
    """The tab's rows as an .xlsx file: every row under the address's sort, filters and columns, up to EXPORT_MAX_ROWS.
    A file cut at the ceiling says so in its first row. A refused run gives no file, only the Mongolian line (409)."""
    user = _gated_user(request)
    tab = get_object_or_404(WorkspaceTab, pk=pk, owner=user)
    source = _tab_source(tab)
    export = _export(request, user, source)
    if export.line:
        return HttpResponse(export.line, status=EXPORT_REFUSED, content_type=TEXT_TYPE)
    response = HttpResponse(ws_outputs.excel_of(export, source.title), content_type=XLSX_TYPE)
    response["Content-Disposition"] = _attachment(source, "xlsx")
    return response


@login_required
@require_GET
def ws_print(request: HttpRequest, pk: int) -> HttpResponse:
    """The print page of the tab: its filters, then every row up to EXPORT_MAX_ROWS. The page asks the browser to print
    on load. A refused run answers with the Mongolian line (409) and no page."""
    user = _gated_user(request)
    tab = get_object_or_404(WorkspaceTab, pk=pk, owner=user)
    source = _tab_source(tab)
    export = _export(request, user, source)
    if export.line:
        return HttpResponse(export.line, status=EXPORT_REFUSED, content_type=TEXT_TYPE)
    page = ws_outputs.print_page_of(export, source.title, timezone.localdate())
    return render(
        request,
        "assistant/ws_print.html",
        {
            "title": page.title,
            "today": page.today,
            "lines": page.lines,
            "headers": page.headers,
            "rows": page.rows,
            "cut": page.cut,
            "count": page.count,
        },
    )


@login_required
@require_GET
def ws_copy(request: HttpRequest, pk: int) -> HttpResponse:
    """All the rows of the tab as tab-separated text with the header line, for the clipboard (the «Бүх N мөр» copy).
    The header X-Cut is 1 when the rows stop at the ceiling. A refused run answers with the Mongolian line (409)."""
    user = _gated_user(request)
    tab = get_object_or_404(WorkspaceTab, pk=pk, owner=user)
    source = _tab_source(tab)
    export = _export(request, user, source)
    if export.line:
        return HttpResponse(export.line, status=EXPORT_REFUSED, content_type=TEXT_TYPE)
    response = HttpResponse(ws_outputs.copy_of(export), content_type=TEXT_TYPE)
    if export.cut:
        response["X-Cut"] = "1"
    return response


_chips = chips_of  # kept as an alias: the older name of ws_suggest.chips_of, still importable from here


def _chat_context(tab: WorkspaceTab) -> dict[str, object]:
    """Everything the chat pane shows: the stored lines oldest first, the current version's SQL (folded away), whether
    undo is offered (only with more than one version) and the addresses the form and the undo button post to."""
    data = chat_of(tab)
    return {
        "verify_id": data.verify_id,
        "verified": data.verified,
        "tab": tab,
        "chat_messages": list(tab.messages.order_by("id")),
        "chat_sql": data.sql,
        "chips": data.chips,
        "can_undo": data.can_undo,
        "version_count": data.version_count,
        "ask_url": reverse("assistant:ws_ask", args=[tab.pk]),
        "undo_url": reverse("assistant:ws_undo", args=[tab.pk]),
    }


def _chat_response(
    request: HttpRequest, tab: WorkspaceTab, table_changed: bool, zero_rows: bool = False
) -> HttpResponse:
    """The chat fragment after a line or an undo. When the table may have changed, the table pane is told to reload.
    `zero_rows` adds the caution line for a refinement that left no rows."""
    response = render(request, "assistant/_ws_chat.html", {**_chat_context(tab), "zero_rows": zero_rows})
    if table_changed:
        response["HX-Trigger"] = "ws-table-changed"
    return response


def _chat_error(request: HttpRequest, tab: WorkspaceTab, message: str, status: int, draft: str = "") -> HttpResponse:
    """The chat fragment with one visible Mongolian error line, at an error status. htmx does not swap error statuses,
    so the header tells the ask form's before-swap hook (_ws_chat.html) to swap this fragment in anyway. `draft` is
    the line the viewer sent: it goes back into the box, so a refused line is not lost."""
    context = {**_chat_context(tab), "chat_error": message, "chat_draft": draft}
    response = render(request, "assistant/_ws_chat.html", context)
    response.status_code = status
    response[CHAT_ERROR_HEADER] = "1"
    return response


@login_required
@require_GET
def ws_chat(request: HttpRequest, pk: int) -> HttpResponse:
    """The chat pane of one of the viewer's tabs: the stored lines, the current SQL and the form."""
    user = _gated_user(request)
    tab = get_object_or_404(WorkspaceTab, pk=pk, owner=user)
    return render(request, "assistant/_ws_chat.html", _chat_context(tab))


@login_required
@require_POST
def ws_ask(request: HttpRequest, pk: int) -> HttpResponse:
    """One line from the viewer: the open tab's SQL is refined (or built, for an empty tab). The fragment is returned
    with the outcome line; a saved new version also reloads the table pane, and a new title reloads the page (the
    heading and the tab strip show the title)."""
    user = _gated_user(request)
    tab = get_object_or_404(WorkspaceTab, pk=pk, owner=user)
    # ws_actions.ask calls refine_tab outside any transaction.atomic block. The seams are passed from this module, so
    # the tests can replace get_provider and refine_tab here.
    outcome = ws_actions.ask(
        user,
        tab,
        request.POST.get("q", ""),
        timezone.localdate(),
        provider_of=get_provider,
        refine=refine_tab,
    )
    draft = ws_actions.clean_text(request.POST.get("q", ""))
    if outcome.code == ws_actions.CODE_BAD_INPUT:
        return _chat_error(request, tab, outcome.text, 400, draft=draft)
    if outcome.code == ws_actions.CODE_PROVIDER_OFF:
        return _chat_error(request, tab, outcome.text, 404, draft=draft)
    # A tab closed meanwhile renders the chat as it is now (no lines), as before the move to ws_actions.
    response = _chat_response(request, tab, table_changed=outcome.table_changed, zero_rows=outcome.zero_rows)
    if outcome.title_changed:
        response["HX-Refresh"] = "true"
    return response


@login_required
@require_POST
def ws_undo(request: HttpRequest, pk: int) -> HttpResponse:
    """Go back one version of the tab (SQL and tool settings together). The table pane is reloaded only when a version
    was actually removed: a tab with one version has nothing to go back to. A real undo also stores one assistant
    line that says so, with the row count of the version that is current again."""
    user = _gated_user(request)
    tab = get_object_or_404(WorkspaceTab, pk=pk, owner=user)
    removed = ws_actions.undo_tab(user, tab)
    return _chat_response(request, tab, table_changed=removed)


@login_required
@require_POST
def ws_save_table(request: HttpRequest, pk: int) -> HttpResponse:
    """Save the open tab as a saved table (SavedTable): its checked SQL, its labels and the table settings from the
    posted form (the tools in the pane). The viewer's own tab only. A blank name, an empty tab or a base run that is
    not ok saves nothing and says why on the tab; an unknown visibility is shared. Redirects to the saved page."""
    user = _gated_user(request)
    tab = get_object_or_404(WorkspaceTab, pk=pk, owner=user)
    tab_url = reverse("assistant:workspace_tab", args=[tab.pk])
    table, outcome = ws_actions.save_table(
        user,
        tab,
        request.POST.get("name", ""),
        request.POST.get("visibility", "shared"),
        TableQuery.from_get(request.POST),
    )
    if table is None:
        messages.error(request, outcome.text)
        return redirect(tab_url)
    messages.success(request, outcome.text)
    return redirect("assistant:saved_page", pk=table.pk)
