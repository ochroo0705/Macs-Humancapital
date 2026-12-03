"""The table pane as data (ws_pane.pane_of), tasks 3a and 3b: the empty tab, a run that is not ok, a result with no
usable column, has_chart, and the table itself (tools, headers, rows, groups, paging, the guarded settings write).
No Firebird: the gate is patched on sqlanswer and HrHost is patched in ws_run, as in test_ws_views_table.py. No
database is used."""

from types import SimpleNamespace

import pytest
from sqlcore.catalogue import Catalogue, Column, View
from sqlcore.check import CheckedQuery
from sqlcore.limits import Limits, Result

from assistant import sqlanswer, ws_pane, ws_run, ws_text
from assistant.ws_chart import ChartSpec, chart_spec_to_json
from assistant.ws_limits import PAGE_SIZE
from assistant.ws_pane import PaneSource, pane_of
from assistant.ws_query import TableQuery
from assistant.ws_sql import Spec, spec_to_json

EMPLOYEES = View(
    name="GOV_EMPLOYEES",
    description="Employees you may see",
    columns=(Column("ID", "employee id"), Column("NAME", "full name")),
)
CATALOGUE = Catalogue(views=(EMPLOYEES,))
EMPTY_CATALOGUE = Catalogue(views=())
BASE_SQL = "SELECT ID, NAME FROM GOV_EMPLOYEES"
ROWS = [(1, "Aigerim"), (2, "Bat"), (3, None)]


def views_of(user: object) -> tuple:
    """The governed views the viewer may read: one view, as the gate fixture gives."""
    return (EMPLOYEES,)


class FakeHost:
    """Records every SQL it is asked to run; the catalogue can be emptied to test the no-views outcome."""

    def __init__(self) -> None:
        self.columns: tuple[str, ...] = ("ID", "NAME")
        self.rows: list[tuple[object, ...]] = list(ROWS)
        self.sql: list[str] = []
        self.views_empty = False

    def catalogue_for(self, user: object) -> Catalogue:
        return EMPTY_CATALOGUE if self.views_empty else CATALOGUE

    def execute(self, user: object, query: CheckedQuery, limits: Limits) -> Result:
        self.sql.append(query.sql)
        return Result(columns=self.columns, rows=tuple(self.rows[: limits.max_rows + 1]), truncated=False)

    def cancel(self, user: object) -> None:
        pass


@pytest.fixture(autouse=True)
def gate(monkeypatch: pytest.MonkeyPatch) -> None:
    """The gate is open: switch on and database ready. A test may change the switch."""
    monkeypatch.setattr(sqlanswer, "_setting_enabled", lambda: True)
    monkeypatch.setattr(sqlanswer, "_database_ready", lambda: True)


@pytest.fixture
def host(monkeypatch: pytest.MonkeyPatch) -> FakeHost:
    """The fake host, used by every run the pane makes."""
    fake = FakeHost()
    monkeypatch.setattr(ws_run, "HrHost", lambda: fake)
    return fake


def _source(sql: str = BASE_SQL, chart: str = "", labels: str = "") -> PaneSource:
    version = SimpleNamespace(sql=sql, labels=labels, settings="", chart=chart)
    return PaneSource(kind="ws", pk=1, title="Тест хүснэгт", version=version, persist=True)


def _pane(source: PaneSource | None = None, query: TableQuery | None = None) -> ws_pane.PaneData:
    return pane_of(views_of, SimpleNamespace(pk=1), source or _source(), query or TableQuery())


def test_empty_tab_gives_empty_note_and_no_controls(host: FakeHost) -> None:
    source = PaneSource(kind="ws", pk=1, title="Тест", version=None, persist=True)

    pane = _pane(source)

    assert pane.empty_note == ws_text.EMPTY_TAB_TEXT
    assert pane.controls is False
    assert pane.rows == []
    assert pane.status_line == ""
    assert host.sql == []  # no version, so nothing runs


def test_refused_base_gives_reason_line_and_no_rows(monkeypatch: pytest.MonkeyPatch, host: FakeHost) -> None:
    refused = ws_run.RunResult(status="refused", reason="GOV_EMPLOYEES secret detail")
    monkeypatch.setattr(ws_run, "base_columns", lambda user, sql, host=None: refused)

    pane = _pane()

    assert pane.status_line == ws_text.TABLE_REASONS["refused"]
    assert "secret" not in pane.status_line  # ws_run's English reason is never shown
    assert pane.rows == []
    assert pane.controls is False


def test_off_and_no_views_never_fall_back_to_rows(monkeypatch: pytest.MonkeyPatch, host: FakeHost) -> None:
    monkeypatch.setattr(sqlanswer, "_setting_enabled", lambda: False)
    off = _pane()
    assert off.status_line == ws_text.TABLE_REASONS["off"]
    assert off.rows == [] and off.controls is False

    monkeypatch.setattr(sqlanswer, "_setting_enabled", lambda: True)
    host.views_empty = True
    no_views = _pane()
    assert no_views.status_line == ws_text.TABLE_REASONS["no_views"]
    assert no_views.rows == [] and no_views.controls is False

    assert host.sql == []  # neither outcome ran the saved SQL


def test_no_usable_column_gives_plain_rows_without_controls_or_paging(host: FakeHost) -> None:
    host.columns = ("FULL NAME", "E-MAIL")  # neither is a plain identifier, so no tool can use them

    pane = _pane()

    assert pane.controls is False
    assert pane.paging is False
    assert pane.unusable == 2
    assert [header.label for header in pane.headers] == ["FULL NAME", "E-MAIL"]
    assert all(not header.sortable for header in pane.headers)
    assert [cell.text for cell in pane.rows[0]] == ["1", "Aigerim"]
    assert pane.rows[2][1].text == ""  # a None value is an empty cell
    assert pane.rows[0][1].label == "E-MAIL"
    assert pane.status_line == ""
    assert not any("COUNT(*)" in text for text in host.sql)


@pytest.mark.parametrize(
    ("chart", "expected"),
    [
        (chart_spec_to_json(ChartSpec("bar", "FULL NAME", ("E-MAIL",))), True),
        ("", False),
        ("{not json", False),
        (chart_spec_to_json(ChartSpec("bar", "NOPE", ("E-MAIL",))), False),
    ],
)
def test_has_chart_is_true_only_for_a_valid_chart_spec(host: FakeHost, chart: str, expected: bool) -> None:
    host.columns = ("FULL NAME", "E-MAIL")  # the plain outcome, which still reports has_chart

    assert _pane(_source(chart=chart)).has_chart is expected


@pytest.fixture
def counts(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """The whole-query total and the group counts the table pane asks for. A test sets `total` and `groups`; the default
    total is 3 (the three ROWS)."""
    state = SimpleNamespace(total=3, groups={})
    monkeypatch.setattr(ws_run, "run_count", lambda user, sql, columns, spec, host=None: state.total)
    monkeypatch.setattr(ws_run, "run_group_counts", lambda user, sql, columns, spec, host=None: state.groups)
    return state


def test_page_rows_headers_and_paging_flags(host: FakeHost, counts: SimpleNamespace) -> None:
    pane = _pane()

    assert pane.controls is True and pane.paging is True
    assert [header.name for header in pane.headers] == ["ID", "NAME"]
    assert [[cell.text for cell in row] for row in pane.rows] == [["1", "Aigerim"], ["2", "Bat"], ["3", ""]]
    assert (pane.first, pane.last, pane.total, pane.unit, pane.page) == (1, 3, 3, "мөр", 0)
    assert pane.has_prev is False and pane.has_next is False
    assert pane.sections == [] and pane.group_label == ""
    assert [option.name for option in pane.column_options] == ["ID", "NAME"]
    assert pane.unusable == 0


def test_sort_dir_and_group_column_is_not_sortable(host: FakeHost, counts: SimpleNamespace) -> None:
    host.rows = [(1, "Bat"), (1, "Aigerim")]  # one group, so the group column stays a heading
    counts.total, counts.groups = 2, {1: 2}

    pane = _pane(query=TableQuery(sort=("NAME:desc",), group="ID"))
    by_name = {header.name: header for header in pane.headers}

    assert by_name["NAME"].sortable is True and by_name["NAME"].sort_dir == "desc"
    assert by_name["ID"].sortable is False and by_name["ID"].sort_dir == ""


def test_sections_counts_come_from_group_counts_not_the_page(host: FakeHost, counts: SimpleNamespace) -> None:
    host.rows = [(1, "A"), (1, "B"), (2, "C")]  # the page holds 2 and 1 rows, the groups hold 50 and 7
    counts.total, counts.groups = 57, {1: 50, 2: 7}

    pane = _pane(query=TableQuery(group="ID"))

    assert [(section.title, section.count) for section in pane.sections] == [("1", 50), ("2", 7)]
    assert [len(section.rows) for section in pane.sections] == [2, 1]
    assert [[len(row) for row in section.rows] for section in pane.sections] == [[1, 1], [1]]
    assert [header.name for header in pane.headers] == ["NAME"]
    assert pane.group_label != ""
    assert pane.rows[0][0].text == "1"  # the page's own rows keep every cell


def test_single_group_collapses_to_plain_rows(host: FakeHost, counts: SimpleNamespace) -> None:
    host.rows = [(1, "A"), (1, "B")]
    counts.total, counts.groups = 2, {1: 2}

    pane = _pane(query=TableQuery(group="ID"))

    assert pane.sections == [] and pane.group_label == ""
    assert [header.name for header in pane.headers] == ["ID", "NAME"]
    assert len(pane.rows[0]) == 2


def test_empty_group_title_and_muted_flag(host: FakeHost, counts: SimpleNamespace) -> None:
    host.rows = [(None, "A"), (1, "B")]
    counts.total, counts.groups = 2, {None: 1, 1: 1}

    pane = _pane(query=TableQuery(group="ID"))

    assert [section.title for section in pane.sections] == [ws_pane.EMPTY_GROUP_TEXT, "1"]
    assert [section.empty for section in pane.sections] == [True, False]


def test_person_group_title_and_name_columns_left_out(
    monkeypatch: pytest.MonkeyPatch, host: FakeHost, counts: SimpleNamespace
) -> None:
    people = View(
        name="GOV_EMPLOYEES",
        description="Employees you may see, with their names and ids",
        columns=(
            Column("ID", "employee id"),
            Column("NAME", "full name"),
            Column("EMP_ID", "employee id"),
            Column("LAST_NAME", "family name"),
            Column("FIRST_NAME", "given name"),
            Column("POSITION", "position"),
        ),
    )
    monkeypatch.setattr(host, "catalogue_for", lambda user: Catalogue(views=(people,)))
    host.columns = ("EMP_ID", "LAST_NAME", "FIRST_NAME", "POSITION")
    host.rows = [
        (7, "Туяа", "Номин", "Нягтлан"),
        (7, "Туяа", "Номин", "Ахлах"),
        (8, "Бат", "Болд", "Менежер"),
    ]
    counts.total, counts.groups = 3, {7: 2, 8: 1}

    source = _source(sql="SELECT EMP_ID, LAST_NAME, FIRST_NAME, POSITION FROM GOV_EMPLOYEES")
    pane = _pane(source, TableQuery(group="EMP_ID"))

    assert [section.title for section in pane.sections] == ["Туяа Номин · 7", "Бат Болд · 8"]
    assert [header.name for header in pane.headers] == ["POSITION"]
    assert [[cell.text for cell in row] for row in pane.sections[0].rows] == [["Нягтлан"], ["Ахлах"]]


def test_refused_wrapped_run_with_a_filter_keeps_the_controls_to_clear_it(
    monkeypatch: pytest.MonkeyPatch, host: FakeHost, counts: SimpleNamespace
) -> None:
    monkeypatch.setattr(ws_run, "run_page", lambda *args, **kwargs: ws_run.RunResult(status="refused", reason="x"))

    pane = _pane(query=TableQuery(f=("NAME|contains|a",)))

    assert pane.controls is True
    assert pane.status_line == ws_text.TABLE_REASONS["refused"]
    assert pane.rows == [] and pane.headers == [] and pane.paging is False
    assert len(pane.spec.filters) == 1 and len(pane.filters) == 1
    assert [option.name for option in pane.column_options] == ["ID", "NAME"]


def test_refused_wrapped_run_with_no_tool_falls_back_to_base_rows(
    monkeypatch: pytest.MonkeyPatch, host: FakeHost, counts: SimpleNamespace
) -> None:
    monkeypatch.setattr(ws_run, "run_page", lambda *args, **kwargs: ws_run.RunResult(status="refused", reason="x"))

    pane = _pane()

    assert pane.controls is False and pane.paging is False
    assert pane.status_line == ""
    assert [[cell.text for cell in row] for row in pane.rows] == [["1", "Aigerim"], ["2", "Bat"], ["3", ""]]


def test_settings_written_back_only_for_persist_and_explicit_params(
    monkeypatch: pytest.MonkeyPatch, host: FakeHost, counts: SimpleNamespace
) -> None:
    writes: list[tuple[dict, dict]] = []

    class FakeFilter:
        def __init__(self, lookup: dict) -> None:
            self.lookup = lookup

        def update(self, **fields: object) -> None:
            writes.append((self.lookup, fields))

    class FakeManager:
        def filter(self, **lookup: object) -> FakeFilter:
            return FakeFilter(lookup)

    class FakeVersion(SimpleNamespace):
        objects = FakeManager()

    monkeypatch.setattr(ws_pane, "WorkspaceVersion", FakeVersion)
    saved = spec_to_json(Spec())

    def pane_for(persist: bool, query: TableQuery) -> ws_pane.PaneData:
        version = FakeVersion(sql=BASE_SQL, labels="", settings=saved, chart="", pk=5)
        source = PaneSource(kind="ws", pk=1, title="Тест", version=version, persist=persist)
        return pane_of(views_of, SimpleNamespace(pk=1), source, query)

    explicit = pane_for(True, TableQuery(sort=("NAME:desc",)))
    assert writes == [({"pk": 5}, {"settings": spec_to_json(explicit.spec)})]

    writes.clear()
    pane_for(True, TableQuery())  # no table parameter: the saved settings are restored, nothing is written
    assert writes == []

    writes.clear()
    pane_for(False, TableQuery(sort=("NAME:desc",)))  # not a workspace tab: never written
    assert writes == []


def test_total_none_is_kept_and_has_next_from_full_page(host: FakeHost, counts: SimpleNamespace) -> None:
    host.rows = [(number, "x") for number in range(PAGE_SIZE)]
    counts.total = None

    pane = _pane()

    assert pane.total is None
    assert pane.has_next is True and pane.last == PAGE_SIZE

    host.rows = [(1, "x")]
    short = _pane()
    assert short.total is None and short.has_next is False


def test_page_param_above_max_is_page_zero(host: FakeHost, counts: SimpleNamespace) -> None:
    pane = _pane(query=TableQuery(page="999999999"))

    assert pane.page == 0 and pane.first == 1


def test_base_run_is_made_once_and_not_again_when_passed(
    monkeypatch: pytest.MonkeyPatch, host: FakeHost, counts: SimpleNamespace
) -> None:
    calls: list[str] = []
    original = ws_run.base_columns

    def counting(user: object, sql: str, *args: object, **kwargs: object) -> ws_run.RunResult:
        calls.append(sql)
        return original(user, sql, *args, **kwargs)

    monkeypatch.setattr(ws_run, "base_columns", counting)
    source = _source()
    user = SimpleNamespace(pk=1)
    base = original(user, BASE_SQL)

    calls.clear()
    with_base = pane_of(views_of, user, source, TableQuery(), base=base)
    assert calls == []  # the caller's base run is used; pane_of makes no base run of its own

    calls.clear()
    without_base = pane_of(views_of, user, source, TableQuery())
    assert len(calls) == 1  # with no base given, pane_of makes exactly one base run
    assert [[cell.text for cell in row] for row in with_base.rows] == [
        [cell.text for cell in row] for row in without_base.rows
    ]
