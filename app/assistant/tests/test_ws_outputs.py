"""The export build of the workspace as plain data (ws_outputs): the export result, the attachment name, the print lines
and page, and the copy text. No request: the views in test_ws_export.py cover the answers, these cover the functions.

No Firebird: HrHost is patched in ws_run by the `host` fixture, and the gate switches are patched on sqlanswer.
"""

from datetime import date
from urllib.parse import unquote

import pytest
from django.http import QueryDict
from sqlcore.catalogue import Catalogue, Column, View

from assistant import sqlanswer, ws_outputs, ws_text
from assistant.tests import test_ws_views_table as table_tests
from assistant.tests.test_ws_views_table import FakeHost
from assistant.ws_query import TableQuery
from assistant.ws_run import RunResult
from assistant.ws_sql import Filter, Spec

# The fake host and the tab helper are the table tests' own (test_ws_export.py uses them the same way). Aliased, not
# imported by name, so the test arguments do not shadow an import.
host = table_tests.host
_tab = table_tests._tab

TODAY = date(2026, 12, 1)
NAMED = Catalogue(
    views=(
        View(
            name="GOV_EMPLOYEES",
            description="Employees you may see",
            columns=(Column("ID", "employee id", label_mn="Ажилтны код"), Column("NAME", "full name", label_mn="Нэр")),
        ),
    )
)


def _catalogue(user) -> tuple:
    """The catalogue seam: the one view the viewer may read, as the table tests give it."""
    return NAMED.views


def _query(text: str = "") -> TableQuery:
    return TableQuery.from_get(QueryDict(text))


def _open_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sqlanswer, "_setting_enabled", lambda: True)
    monkeypatch.setattr(sqlanswer, "_database_ready", lambda: True)


def _refuse_when(host: FakeHost, monkeypatch: pytest.MonkeyPatch, marker: str) -> None:
    """The fake host raises (the runner reports a refusal) for any run whose SQL contains the marker."""
    original = host.execute

    def execute(user, query, limits):
        if marker in query.sql:
            raise RuntimeError("refused for the test")
        return original(user, query, limits)

    monkeypatch.setattr(host, "execute", execute)


def test_export_of_none_version_gives_the_empty_tab_line(db: None) -> None:
    export = ws_outputs.export_of(_catalogue, None, None, _query())

    assert export.line == ws_text.EMPTY_TAB_TEXT
    assert export.result.rows == ()


def test_export_of_refused_base_gives_the_reason_line_and_no_rows(
    db: None, role_user, monkeypatch: pytest.MonkeyPatch, host: FakeHost
) -> None:
    _open_gate(monkeypatch)
    host.views_empty = True  # the gate passes, but the run sees no view
    user = role_user("staff")
    version = _tab(user).current()

    export = ws_outputs.export_of(_catalogue, user, version, _query())

    assert export.line == ws_text.TABLE_REASONS["no_views"]
    assert export.result.rows == ()


def test_export_of_no_usable_column_falls_back_to_the_plain_rows(
    db: None, role_user, monkeypatch: pytest.MonkeyPatch, host: FakeHost
) -> None:
    _open_gate(monkeypatch)
    host.columns = ("Full name",)  # no plain identifier: the tools cannot be used
    host.rows = [(f"n{i}",) for i in range(120)]
    user = role_user("staff")
    version = _tab(user).current()

    export = ws_outputs.export_of(_catalogue, user, version, _query())

    assert export.line == ""
    assert len(export.result.rows) == 120  # not one page of 100
    assert export.spec == Spec()


def test_export_of_wrapped_run_refused_for_an_empty_spec_falls_back_to_plain(
    db: None, role_user, monkeypatch: pytest.MonkeyPatch, host: FakeHost
) -> None:
    _open_gate(monkeypatch)
    _refuse_when(host, monkeypatch, "ws_base")
    host.rows = [(i, f"n{i}") for i in range(1, 151)]
    user = role_user("staff")
    version = _tab(user).current()

    export = ws_outputs.export_of(_catalogue, user, version, _query(), max_rows=1000)

    assert export.line == ""
    assert len(export.result.rows) == 150
    assert export.result.rows[-1] == (150, "n150")


def test_export_of_applies_sort_filters_columns_and_ignores_page(
    db: None, role_user, monkeypatch: pytest.MonkeyPatch, host: FakeHost
) -> None:
    _open_gate(monkeypatch)
    user = role_user("staff")
    version = _tab(user).current()

    export = ws_outputs.export_of(_catalogue, user, version, _query("sort=NAME:desc&f=ID|gt|1&page=3"))

    assert export.line == ""
    assert export.spec.sort == (("NAME", "desc"),)
    assert export.spec.filters == (Filter(column="ID", op="gt", value="1"),)
    assert len(export.result.rows) == 3  # the page is ignored: every row is exported
    assert "ORDER BY" in host.sql[-1].upper()


def test_export_of_names_use_the_catalogue_labels(
    db: None, role_user, monkeypatch: pytest.MonkeyPatch, host: FakeHost
) -> None:
    _open_gate(monkeypatch)
    user = role_user("staff")
    version = _tab(user).current()

    export = ws_outputs.export_of(_catalogue, user, version, _query())

    assert export.headers() == ["Ажилтны код", "Нэр"]  # the Mongolian label of the view column


def test_attachment_header_cleans_the_title_and_sends_both_names() -> None:
    header = ws_outputs.attachment_header("ws", 7, 'Отчет/"x" жагсаалт', "xlsx")

    assert header.startswith('attachment; filename="')
    assert "; filename*=UTF-8''" in header
    utf8_name = unquote(header.split("filename*=UTF-8''", 1)[1])
    assert utf8_name.endswith(".xlsx")
    assert "Отчет" in utf8_name
    assert "/" not in utf8_name
    assert '"' not in utf8_name


def test_attachment_header_falls_back_to_workspace_n_or_saved_n_for_an_empty_stem() -> None:
    # A title with no plain ASCII letter leaves the ASCII name empty: the fallback is the kind and the pk.
    assert 'filename="workspace-7.xlsx"' in ws_outputs.attachment_header("ws", 7, "Жагсаалт", "xlsx")
    assert 'filename="saved-9.xlsx"' in ws_outputs.attachment_header("saved", 9, "Жагсаалт", "xlsx")


def test_print_lines_for_filters_sort_and_group() -> None:
    names = {"ID": "employee id", "NAME": "full name"}
    spec = Spec(
        filters=(Filter(column="ID", op="gt", value="1"),),
        sort=(("NAME", "asc"), ("ID", "desc")),
        group_by="ID",
    )

    lines = ws_outputs.print_lines(spec, names)

    assert lines[0].startswith("Шүүлтүүр: ")
    assert lines[1] == "Эрэмбэ: full name (өсөх), employee id (буурах)"
    assert lines[2] == "Бүлэглэх: employee id"


def test_print_page_of_marks_numbers_and_cut() -> None:
    export = ws_outputs.Export(
        result=RunResult(status="ok", columns=("ID", "NAME"), rows=((1, "a"), (2, None))),
        cut=True,
        spec=Spec(),
        line="",
        names={"ID": "employee id", "NAME": "full name"},
    )

    page = ws_outputs.print_page_of(export, "Тест\x07 хүснэгт", TODAY)

    assert page.title == "Тест хүснэгт"  # control characters removed
    assert page.today == TODAY
    assert page.headers == ["employee id", "full name"]
    assert page.cut is True
    assert page.count == 2
    assert page.rows[0][0] == {"text": "1", "numeric": True}
    assert page.rows[1][1] == {"text": "", "numeric": False}


def test_copy_of_gives_one_line_per_row_for_cells_with_tabs_newlines_and_a_leading_equals() -> None:
    export = ws_outputs.Export(
        result=RunResult(status="ok", columns=("ID", "NAME", "NOTE"), rows=((1, "a\tb\nc", "=1+1"),)),
        cut=False,
        spec=Spec(),
        line="",
        names={"ID": "ID", "NAME": "NAME", "NOTE": "NOTE"},
    )

    lines = ws_outputs.copy_of(export).split("\n")

    assert len(lines) == 2  # the header and one row
    cells = lines[1].split("\t")
    assert len(cells) == 3
    assert cells[1] == "a b c"
    assert cells[2] == "'=1+1"
