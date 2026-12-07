"""The assistant workspace's read routes under /api/v1/assistant/workspace and /api/v1/assistant/saved: the gate, the
rights (a tab or a saved table that is not the viewer's is a 404 like a missing one), the table pane as ws_pane builds
it, the remembered settings, hostile address parameters, and the no-store header.

No Firebird: the gate's switch and database seams are monkeypatched on assistant.sqlanswer, the catalogue seam is
assistant.ws_gate.catalogue_views, and HrHost is patched in ws_run, as in assistant/tests/test_ws_views_table.py.
"""

import io
import json
import re
from datetime import UTC, datetime
from urllib.parse import unquote

import pytest
from accounts.models import User
from assistant import sqlanswer, ws_actions, ws_gate, ws_run, ws_service, ws_text, ws_views
from assistant.models import HelpQuestion, Outcome, SavedTable, WorkspaceMessage, WorkspaceTab, WorkspaceVersion
from assistant.ws_actions import EMPTY_TITLE_TEXT
from assistant.ws_chart import CHART_MAX_ROWS, KINDS, ChartSpec, chart_spec_to_json
from assistant.ws_limits import MAX_TABS
from assistant.ws_service import DEFAULT_TITLE, PROVIDER_LINE, RefineResult, add_version, new_tab
from assistant.ws_sql import Spec, spec_to_json
from assistant.ws_suggest import AGE, chips_of
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.test import Client
from django.utils import timezone
from openpyxl import load_workbook
from sqlcore.catalogue import Catalogue, Column, View
from sqlcore.check import CheckedQuery
from sqlcore.limits import Limits, Result

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
EMPLOYEES = View(
    name="GOV_EMPLOYEES",
    description="Employees you may see",
    columns=(Column("ID", "employee id"), Column("NAME", "full name")),
)
CATALOGUE = Catalogue(views=(EMPLOYEES,))
BASE_SQL = "SELECT ID, NAME FROM GOV_EMPLOYEES"
BASE_COLUMNS = ("ID", "NAME")
ROWS = [(1, "Aigerim"), (2, "Bat"), (3, None)]
WINDOW = re.compile(r"FIRST (\d+)(?: SKIP (\d+))?")  # the window the checker renders for a page
WS = "/api/v1/assistant/workspace"
SAVED = "/api/v1/assistant/saved"
NO_STORE = "no-store"


class FakeHost:
    """Records every SQL it is asked to run. Applies the Firebird window when the SQL has one."""

    def __init__(self) -> None:
        self.sql: list[str] = []
        self.total = 3
        self.rows: list[tuple[object, ...]] = list(ROWS)
        self.group_rows: tuple[tuple[object, ...], ...] = ()  # (group value, count) pairs for a grouped run
        self.refuse_filtered = False  # True: a run with a WHERE clause fails, as a refused tool run does

    def catalogue_for(self, user: object) -> Catalogue:
        return CATALOGUE

    def execute(self, user: object, query: CheckedQuery, limits: Limits) -> Result:
        self.sql.append(query.sql)
        if self.refuse_filtered and " WHERE " in query.sql:
            raise RuntimeError("the stub refuses a filtered run")  # ws_run reports this as a refusal
        if "GROUP BY" in query.sql:
            return Result(columns=("NAME", "N"), rows=self.group_rows, truncated=False)
        if "COUNT(*)" in query.sql:
            return Result(columns=("N",), rows=((self.total,),), truncated=False)
        rows = list(self.rows)
        match = WINDOW.search(query.sql)
        if match:
            skip = int(match.group(2) or 0)
            rows = rows[skip : skip + int(match.group(1))]
        return Result(columns=BASE_COLUMNS, rows=tuple(rows[: limits.max_rows + 1]), truncated=False)

    def cancel(self, user: object) -> None:
        pass


@pytest.fixture(autouse=True)
def _clear_gate_cache() -> None:
    """The gate answer is cached per user for a minute: every test starts with an empty cache."""
    cache.clear()


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """The gate is closed (no views) until a test sets state["views"]; the switch and database are on."""
    state: dict[str, object] = {"views": ()}
    monkeypatch.setattr(sqlanswer, "_setting_enabled", lambda: True)
    monkeypatch.setattr(sqlanswer, "_database_ready", lambda: True)
    monkeypatch.setattr(ws_gate, "catalogue_views", lambda user: state["views"])
    return state


def open_gate(state: dict[str, object]) -> None:
    """Open the gate for every user. Clears the cached answers, since the gate changed within the test."""
    state["views"] = (EMPLOYEES,)
    cache.clear()


@pytest.fixture
def host(monkeypatch: pytest.MonkeyPatch) -> FakeHost:
    fake = FakeHost()
    monkeypatch.setattr(ws_run, "HrHost", lambda: fake)
    return fake


def _user(name: str) -> User:
    return User.objects.create_user(name, password=PASSWORD)


def _tab(user: User, sql: str = BASE_SQL, settings: str = "") -> WorkspaceTab:
    tab = new_tab(user, "Тест хүснэгт")
    add_version(tab, "Асуулт", sql, settings)
    return tab


def _saved(author: User, name: str = "Shared list", visibility: str = "shared") -> SavedTable:
    return SavedTable.objects.create(
        name=name, sql=BASE_SQL, labels="", settings="", author=author, visibility=visibility
    )


def _no_store(response: object) -> bool:
    return response.headers.get("Cache-Control") == NO_STORE  # type: ignore[attr-defined]


def test_gate_closed_is_404_workspace_off_on_every_route(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    user = _user("ws_closed")
    tab = _tab(user)
    table = _saved(user)
    client.force_login(user)
    urls = [
        WS,
        f"{WS}/tabs/{tab.pk}",
        f"{WS}/tabs/{tab.pk}/table",
        SAVED,
        f"{SAVED}/{table.pk}",
        f"{SAVED}/{table.pk}/table",
    ]

    for url in urls:
        response = client.get(url)
        assert response.status_code == 404, url
        assert response.json()["code"] == "workspace_off", url
        assert _no_store(response), url
    assert host.sql == []


def test_anonymous_is_401(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    owner = _user("ws_anon_owner")
    tab = _tab(owner)

    for url in (WS, f"{WS}/tabs/{tab.pk}/table", SAVED):
        response = client.get(url)
        assert response.status_code == 401, url
        assert response.json()["code"] == "not_authenticated", url


def test_list_returns_tabs_oldest_first_and_max_tabs(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    user = _user("ws_list")
    first = new_tab(user, "Эхний")
    second = new_tab(user, "Хоёр")
    new_tab(_user("ws_list_other"), "Бусдын")  # another viewer's tab is not listed
    client.force_login(user)

    response = client.get(WS)

    assert response.status_code == 200
    body = response.json()
    assert body["tabs"] == [{"id": first.pk, "title": "Эхний"}, {"id": second.pk, "title": "Хоёр"}]
    assert body["newest_id"] == second.pk
    assert body["max_tabs"] == MAX_TABS
    assert _no_store(response)


def test_tab_returns_chat_lines_oldest_first(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    user = _user("ws_chat")
    tab = _tab(user)
    WorkspaceMessage.objects.create(tab=tab, role=WorkspaceMessage.Role.USER, text="first line")
    WorkspaceMessage.objects.create(tab=tab, role=WorkspaceMessage.Role.ASSISTANT, text="second line")
    client.force_login(user)

    response = client.get(f"{WS}/tabs/{tab.pk}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == tab.pk
    assert body["chat"]["messages"] == [
        {"role": "user", "text": "first line"},
        {"role": "assistant", "text": "second line"},
    ]
    assert body["chat"]["sql"] == BASE_SQL
    assert body["chat"]["version_count"] == 1
    assert body["chat"]["can_undo"] is False
    assert _no_store(response)


def test_other_users_tab_is_404_same_as_missing(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    owner = _user("ws_owner")
    intruder = _user("ws_intruder")
    tab = _tab(owner)
    client.force_login(intruder)

    other = client.get(f"{WS}/tabs/{tab.pk}")
    missing = client.get(f"{WS}/tabs/{tab.pk + 99999}")
    other_pane = client.get(f"{WS}/tabs/{tab.pk}/table")
    missing_pane = client.get(f"{WS}/tabs/{tab.pk + 99999}/table")

    assert other.status_code == missing.status_code == 404
    assert other.json() == missing.json()
    assert other_pane.status_code == missing_pane.status_code == 404
    assert other_pane.json() == missing_pane.json()
    assert _no_store(other)


PLAIN_PANE_FIELDS = {
    "status_line",
    "empty_note",
    "unusable",
    "controls",
    "has_chart",
    "spec",
    "column_options",
    "filters",
    "headers",
    "rows",
    "sections",
    "conditions",
    "group_label",
    "cut",
    "total",
    "unit",
    "first",
    "last",
    "page",
    "paging",
    "has_prev",
    "has_next",
}
GROUP_LABEL = "NAME"  # the catalogue gives NAME no Mongolian label here, so the column name is shown
FILTER_LABEL = "NAME тэнцүү «Bat»"  # column, then the operator's word (OP_LABELS "eq"), then the value in «»
CONDITION_TEXT = "«NAME» = Bat"  # a plain comparison: the column label in «», the operator, the literal value
REFUSED_LINE = "Энэ хүснэгтийг одоо харуулах боломжгүй байна. Шүүлтүүрээ арилгаад үзнэ үү."  # TABLE_REASONS["refused"]


def _pane_json(client: Client, url: str, params: dict[str, object] | None = None) -> dict[str, object]:
    response = client.get(url, params or {})
    assert response.status_code == 200
    assert _no_store(response)
    return response.json()


def test_plain_pane_has_every_pane_field_and_the_sort_is_applied(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("ws_pane")
    tab = _tab(user)
    client.force_login(user)

    body = _pane_json(client, f"{WS}/tabs/{tab.pk}/table", {"sort": "NAME:desc", "page": "0"})

    assert set(body) == PLAIN_PANE_FIELDS
    assert body["spec"] == {
        "columns": [],
        "filters": [],
        "sort": [{"column": "NAME", "dir": "desc"}],
        "group": "",
    }
    assert body["controls"] is True
    assert body["paging"] is True
    assert body["total"] == 3
    assert body["first"] == 1 and body["last"] == 3
    assert body["page"] == 0 and body["has_prev"] is False and body["has_next"] is False
    assert body["unit"] == "мөр"
    assert [[cell["text"] for cell in row] for row in body["rows"]] == [["1", "Aigerim"], ["2", "Bat"], ["3", ""]]
    assert [(header["name"], header["sortable"]) for header in body["headers"]] == [("ID", True), ("NAME", True)]
    assert [header["sort_dir"] for header in body["headers"]] == ["", "desc"]


def test_grouped_pane_pins_sections_counts_and_the_heading_column(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("ws_group")
    tab = _tab(user)
    host.rows = [(1, "Aigerim"), (2, "Aigerim"), (3, "Bat"), (4, None)]
    host.total = 4
    host.group_rows = (("Aigerim", 2), ("Bat", 1), (None, 1))
    client.force_login(user)

    body = _pane_json(client, f"{WS}/tabs/{tab.pk}/table", {"group": "NAME"})

    assert body["spec"]["group"] == "NAME"
    assert body["group_label"] == GROUP_LABEL
    assert [header["name"] for header in body["headers"]] == ["ID"]  # the group column is the heading, not a column
    assert [
        (section["title"], section["count"], section["empty"], len(section["rows"])) for section in body["sections"]
    ] == [("Aigerim", 2, False, 2), ("Bat", 1, False, 1), ("Тодорхойгүй", 1, True, 1)]
    assert [[cell["text"] for cell in row] for row in body["sections"][0]["rows"]] == [["1"], ["2"]]
    assert [[cell["text"] for cell in row] for row in body["sections"][2]["rows"]] == [["4"]]


def test_second_page_pins_the_window_and_the_paging_flags(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("ws_pages")
    tab = _tab(user)
    host.rows = [(number, f"Name {number:03d}") for number in range(1, 151)]
    host.total = 150
    client.force_login(user)

    last_page = _pane_json(client, f"{WS}/tabs/{tab.pk}/table", {"page": "1"})
    assert last_page["page"] == 1
    assert (last_page["first"], last_page["last"], last_page["total"]) == (101, 150, 150)
    assert (last_page["has_prev"], last_page["has_next"], last_page["paging"]) == (True, False, True)
    assert len(last_page["rows"]) == 50
    assert [last_page["rows"][0][0]["text"], last_page["rows"][-1][0]["text"]] == ["101", "150"]

    first_page = _pane_json(client, f"{WS}/tabs/{tab.pk}/table", {"page": "0"})
    assert (first_page["first"], first_page["last"], first_page["page"]) == (1, 100, 0)
    assert (first_page["has_prev"], first_page["has_next"]) == (False, True)
    assert len(first_page["rows"]) == 100


def test_filtered_pane_echoes_the_filter_and_names_it_in_words(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("ws_filter")
    tab = _tab(user)
    host.total = 1
    client.force_login(user)

    body = _pane_json(client, f"{WS}/tabs/{tab.pk}/table", {"f": "NAME|eq|Bat"})

    assert body["spec"]["filters"] == [{"column": "NAME", "op": "eq", "value": "Bat"}]
    assert body["filters"] == [FILTER_LABEL]
    assert body["total"] == 1
    assert body["controls"] is True


def test_conditions_of_the_saved_sql_are_said_in_words(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("ws_conditions")
    tab = _tab(user, sql=f"{BASE_SQL} WHERE NAME = 'Bat'")
    client.force_login(user)

    body = _pane_json(client, f"{WS}/tabs/{tab.pk}/table")

    assert body["conditions"] == [CONDITION_TEXT]


def test_refused_filtered_pane_gives_the_reason_line_and_keeps_the_tools(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("ws_refused")
    tab = _tab(user)
    host.refuse_filtered = True
    client.force_login(user)

    body = _pane_json(client, f"{WS}/tabs/{tab.pk}/table", {"f": "NAME|eq|Bat"})

    assert body["status_line"] == REFUSED_LINE
    assert body["rows"] == [] and body["sections"] == [] and body["headers"] == []
    assert body["controls"] is True  # a tool is applied, so the viewer can clear it
    assert body["paging"] is False
    assert body["spec"]["filters"] == [{"column": "NAME", "op": "eq", "value": "Bat"}]


def test_table_without_params_restores_saved_settings_and_with_params_writes_them(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("ws_settings")
    saved_spec = spec_to_json(Spec(sort=(("NAME", "asc"),)))
    tab = _tab(user, settings=saved_spec)
    client.force_login(user)

    restored = client.get(f"{WS}/tabs/{tab.pk}/table").json()
    assert restored["spec"]["sort"] == [{"column": "NAME", "dir": "asc"}]

    written = client.get(f"{WS}/tabs/{tab.pk}/table", {"sort": "ID:desc", "page": "0"}).json()
    assert written["spec"]["sort"] == [{"column": "ID", "dir": "desc"}]
    stored = json.loads(WorkspaceVersion.objects.get(pk=tab.current().pk).settings)
    assert stored["sort"] == [["ID", "desc"]]


def test_hostile_params_never_500(db: None, client: Client, gate: dict[str, object], host: FakeHost) -> None:
    open_gate(gate)
    user = _user("ws_hostile")
    tab = _tab(user)
    saved = _saved(user)
    client.force_login(user)
    address = [
        {"sort": "NOPE:up"},
        {"f": "a|b"},
        {"f": "NAME|eq|a\x00b"},
        {"cols": ""},
        {"cols": "NOPE,ID"},
        {"page": "999999999"},
        {"page": "abc"},
        {"page": "-1"},
        {"page": ["1", "2"]},
        {"group": "N"},
        {"f": ["ID|eq|1"] * 11},
        {"sort": ["ID:desc", "ID:asc"]},
    ]

    for params in address:
        for url in (f"{WS}/tabs/{tab.pk}/table", f"{SAVED}/{saved.pk}/table"):
            response = client.get(url, params)
            assert response.status_code == 200, (url, params)
            assert _no_store(response), (url, params)

    # A NUL in the saved-list search is dropped, not sent to the database.
    response = client.get(SAVED, {"q": "Shared\x00"})
    assert response.status_code == 200
    assert _no_store(response)
    assert [row["id"] for row in response.json()["rows"]] == [saved.pk]
    # A non-integer tab id is a refusal of the address, never a server error.
    response = client.get(f"{WS}/tabs/abc/table")
    assert response.status_code < 500
    assert response.status_code != 200
    # The NUL in a filter value never reaches the database: no captured statement contains it.
    assert host.sql, "the hostile addresses ran at least one statement"
    assert all("\x00" not in sql for sql in host.sql)


def test_saved_table_pane_never_writes_settings(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("saved_pane")
    table = _saved(user)
    client.force_login(user)

    response = client.get(f"{SAVED}/{table.pk}/table", {"sort": "NAME:asc", "page": "0"})

    assert response.status_code == 200
    assert response.json()["spec"]["sort"] == [{"column": "NAME", "dir": "asc"}]
    assert SavedTable.objects.get(pk=table.pk).settings == ""


def test_saved_list_filters_and_private_table_hidden(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    me = _user("saved_me")
    other = _user("saved_other")
    shared = _saved(other, "Shared list", "shared")
    mine = _saved(me, "Mine private", "private")
    theirs = _saved(other, "Theirs private", "private")
    client.force_login(me)

    everything = client.get(SAVED).json()
    assert {row["id"] for row in everything["rows"]} == {shared.pk, mine.pk}
    assert everything["q"] == "" and everything["visibility"] == ""

    private_only = client.get(SAVED, {"visibility": "private"}).json()
    assert {row["id"] for row in private_only["rows"]} == {mine.pk}
    assert private_only["visibility"] == "private"

    searched = client.get(SAVED, {"q": "  shared  "}).json()
    assert {row["id"] for row in searched["rows"]} == {shared.pk}
    assert searched["q"] == "shared"

    unknown = client.get(SAVED, {"visibility": "nope"}).json()
    assert unknown["visibility"] == ""
    assert theirs.pk not in {row["id"] for row in unknown["rows"]}


def test_saved_list_row_date_is_the_site_time_zone_date(db: None, client: Client, gate: dict[str, object]) -> None:
    # 18:30 UTC on the 29th is 02:30 on the 30th in Asia/Ulaanbaatar (UTC+8): the list shows the site's date.
    open_gate(gate)
    user = _user("saved_date")
    table = _saved(user)
    SavedTable.objects.filter(pk=table.pk).update(updated_at=datetime(2026, 11, 29, 18, 30, tzinfo=UTC))
    client.force_login(user)

    row = client.get(SAVED).json()["rows"][0]
    assert row["updated_on"] == "2026-11-30"
    assert row["updated"].startswith("2026-11-29T18:30")


def test_saved_other_users_private_is_404(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    owner = _user("saved_owner")
    intruder = _user("saved_intruder")
    private = _saved(owner, "Owner private", "private")
    client.force_login(intruder)

    hidden = client.get(f"{SAVED}/{private.pk}")
    missing = client.get(f"{SAVED}/{private.pk + 99999}")
    hidden_pane = client.get(f"{SAVED}/{private.pk}/table")
    missing_pane = client.get(f"{SAVED}/{private.pk + 99999}/table")

    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()
    assert hidden_pane.status_code == missing_pane.status_code == 404
    assert hidden_pane.json() == missing_pane.json()
    assert _no_store(hidden)


def test_meta_workspace_enabled_follows_the_gate(db: None, client: Client, gate: dict[str, object]) -> None:
    user = _user("ws_meta")
    assert client.get("/api/v1/meta").json()["workspace_enabled"] is False  # anonymous
    client.force_login(user)
    assert client.get("/api/v1/meta").json()["workspace_enabled"] is False  # signed in, gate closed
    open_gate(gate)
    assert client.get("/api/v1/meta").json()["workspace_enabled"] is True


def test_answers_are_no_store(db: None, client: Client, gate: dict[str, object], host: FakeHost) -> None:
    open_gate(gate)
    user = _user("ws_nostore")
    tab = _tab(user)
    table = _saved(user)
    client.force_login(user)

    for url in (
        WS,
        f"{WS}/tabs/{tab.pk}",
        f"{WS}/tabs/{tab.pk}/table",
        SAVED,
        f"{SAVED}/{table.pk}",
        f"{SAVED}/{table.pk}/table",
        f"{SAVED}/{table.pk + 99999}",
    ):
        response = client.get(url)
        assert _no_store(response), url


def test_tab_count_limit_is_reported_not_changed(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    user = _user("ws_limit")
    for index in range(MAX_TABS):
        new_tab(user, f"Таб {index}")
    client.force_login(user)

    body = client.get(WS).json()

    assert len(body["tabs"]) == MAX_TABS
    assert WorkspaceTab.objects.filter(owner=user).count() == MAX_TABS


def _post_json(client: Client, url: str, body: dict[str, object] | None = None) -> object:
    return client.post(url, json.dumps(body or {}, ensure_ascii=False), content_type="application/json")


@pytest.fixture
def checked(monkeypatch: pytest.MonkeyPatch) -> None:
    """The checker's catalogue for a tab made from a question (ws_service.catalogue_for): the employee view only."""
    monkeypatch.setattr(ws_service, "catalogue_for", lambda user: CATALOGUE)


def _question(user: User, sql: str = BASE_SQL) -> HelpQuestion:
    return HelpQuestion.objects.create(user=user, question="Хэдэн ажилтан бэ?", outcome=Outcome.SQL, sql=sql)


def test_new_tab_creates_and_returns_201(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    user = _user("ws_new")
    client.force_login(user)

    response = _post_json(client, f"{WS}/tabs")

    assert response.status_code == 201
    tab = WorkspaceTab.objects.get(owner=user)
    assert response.json() == {"id": tab.pk, "title": DEFAULT_TITLE}
    assert _no_store(response)


def test_new_tab_past_the_limit_is_409_limit_with_the_text(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    user = _user("ws_new_limit")
    for index in range(MAX_TABS):
        new_tab(user, f"Таб {index}")
    client.force_login(user)

    response = _post_json(client, f"{WS}/tabs")

    assert response.status_code == 409
    assert response.json() == {
        "code": "limit",
        "detail": f"Нээлттэй хүснэгт {MAX_TABS} байна. Нэгийг хаагаад дахин оролдоно уу.",
    }
    assert WorkspaceTab.objects.filter(owner=user).count() == MAX_TABS
    assert _no_store(response)


def test_from_question_reuses_the_same_tab_on_a_second_call(
    db: None, client: Client, gate: dict[str, object], checked: None
) -> None:
    open_gate(gate)
    user = _user("ws_fromq")
    question = _question(user)
    client.force_login(user)

    first = _post_json(client, f"{WS}/tabs/from-question/{question.pk}")
    second = _post_json(client, f"{WS}/tabs/from-question/{question.pk}")

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert WorkspaceTab.objects.filter(owner=user, source=question).count() == 1
    assert _no_store(second)


def test_from_question_of_another_user_is_404(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    owner = _user("ws_fromq_owner")
    question = _question(owner)
    intruder = _user("ws_fromq_intruder")
    client.force_login(intruder)

    response = _post_json(client, f"{WS}/tabs/from-question/{question.pk}")

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    assert not WorkspaceTab.objects.filter(owner=intruder).exists()
    assert _no_store(response)


def test_rename_changes_title_and_blank_is_400(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    user = _user("ws_rename")
    tab = new_tab(user, "Эхний")
    client.force_login(user)

    renamed = _post_json(client, f"{WS}/tabs/{tab.pk}/rename", {"title": "  Жил  "})
    blank = _post_json(client, f"{WS}/tabs/{tab.pk}/rename", {"title": "   "})

    assert renamed.status_code == 200
    assert renamed.json() == {"id": tab.pk, "title": "Жил"}
    assert _no_store(renamed)
    assert blank.status_code == 400
    assert blank.json() == {"code": "bad_input", "detail": EMPTY_TITLE_TEXT}
    assert _no_store(blank)
    tab.refresh_from_db()
    assert tab.title == "Жил"


def test_rename_cuts_the_title_to_80_characters(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    user = _user("ws_rename_cut")
    tab = new_tab(user, "Эхний")
    client.force_login(user)

    response = _post_json(client, f"{WS}/tabs/{tab.pk}/rename", {"title": "а" * 81})

    assert response.status_code == 200
    assert response.json()["title"] == "а" * 80
    tab.refresh_from_db()
    assert tab.title == "а" * 80


def test_rename_another_users_tab_is_404_and_unchanged(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    owner = _user("ws_rename_owner")
    tab = new_tab(owner, "Эзэнийх")
    intruder = _user("ws_rename_intruder")
    client.force_login(intruder)

    response = _post_json(client, f"{WS}/tabs/{tab.pk}/rename", {"title": "Хулгай"})

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    tab.refresh_from_db()
    assert tab.title == "Эзэнийх"


def test_close_returns_next_id_current_when_another_tab_else_newest(
    db: None, client: Client, gate: dict[str, object]
) -> None:
    open_gate(gate)
    user = _user("ws_close")
    first = new_tab(user, "Нэг")
    second = new_tab(user, "Хоёр")
    third = new_tab(user, "Гурав")
    client.force_login(user)

    # Closing the first tab while the viewer is on the second: the viewer stays on the second.
    kept = _post_json(client, f"{WS}/tabs/{first.pk}/close", {"current": second.pk})
    assert kept.status_code == 200
    assert kept.json() == {"text": "«Нэг» хүснэгт хаагдлаа.", "next_id": second.pk}
    assert _no_store(kept)

    # Closing the current tab itself: the newest remaining tab opens.
    newest = _post_json(client, f"{WS}/tabs/{second.pk}/close", {"current": second.pk})
    assert newest.json()["next_id"] == third.pk

    # The last tab closed: nothing remains, so there is no next tab.
    last = _post_json(client, f"{WS}/tabs/{third.pk}/close", {"current": None})
    assert last.json() == {"text": "«Гурав» хүснэгт хаагдлаа.", "next_id": None}
    assert not WorkspaceTab.objects.filter(owner=user).exists()


def test_close_with_a_foreign_current_opens_the_newest_tab(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    user = _user("ws_close_foreign_current")
    older = new_tab(user, "Хуучин")
    newer = new_tab(user, "Шинэ")
    other = _user("ws_close_foreign_current_other")
    foreign = new_tab(other, "Бусдын")
    client.force_login(user)

    response = _post_json(client, f"{WS}/tabs/{older.pk}/close", {"current": foreign.pk})

    assert response.status_code == 200
    assert response.json()["next_id"] == newer.pk  # another viewer's tab is never the next tab
    assert WorkspaceTab.objects.filter(pk=foreign.pk).exists()


def test_close_foreign_tab_is_404_and_tab_remains(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    owner = _user("ws_close_owner")
    tab = new_tab(owner, "Эзэнийх")
    intruder = _user("ws_close_intruder")
    client.force_login(intruder)

    response = _post_json(client, f"{WS}/tabs/{tab.pk}/close", {"current": None})

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    assert WorkspaceTab.objects.filter(pk=tab.pk).exists()
    assert _no_store(response)


def test_writes_on_closed_gate_are_404_workspace_off(db: None, client: Client, gate: dict[str, object]) -> None:
    owner = _user("ws_writes_closed")
    tab = new_tab(owner, "Тест")
    question = _question(owner)
    client.force_login(owner)
    urls = [
        (f"{WS}/tabs", {}),
        (f"{WS}/tabs/from-question/{question.pk}", {}),
        (f"{WS}/tabs/{tab.pk}/rename", {"title": "Шинэ"}),
        (f"{WS}/tabs/{tab.pk}/close", {"current": None}),
    ]

    for url, body in urls:
        response = _post_json(client, url, body)
        assert response.status_code == 404, url
        assert response.json()["code"] == "workspace_off", url
        assert _no_store(response), url
    assert WorkspaceTab.objects.filter(owner=owner).count() == 1
    assert WorkspaceTab.objects.get(pk=tab.pk).title == "Тест"


def test_writes_are_no_store(db: None, client: Client, gate: dict[str, object], checked: None) -> None:
    open_gate(gate)
    user = _user("ws_writes_nostore")
    tab = new_tab(user, "Тест")
    question = _question(user)
    client.force_login(user)

    responses = [
        _post_json(client, f"{WS}/tabs"),
        _post_json(client, f"{WS}/tabs/from-question/{question.pk}"),
        _post_json(client, f"{WS}/tabs/{tab.pk}/rename", {"title": "  "}),
        _post_json(client, f"{WS}/tabs/{tab.pk}/rename", {"title": "Шинэ"}),
        _post_json(client, f"{WS}/tabs/{tab.pk + 99999}/close", {"current": None}),
        _post_json(client, f"{WS}/tabs/{tab.pk}/close", {"current": None}),
    ]

    for response in responses:
        assert _no_store(response), response.status_code


def test_anonymous_writes_are_401(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    owner = _user("ws_writes_anon")
    tab = new_tab(owner, "Тест")
    question = _question(owner)

    for url, body in [
        (f"{WS}/tabs", {}),
        (f"{WS}/tabs/from-question/{question.pk}", {}),
        (f"{WS}/tabs/{tab.pk}/rename", {"title": "Шинэ"}),
        (f"{WS}/tabs/{tab.pk}/close", {"current": None}),
    ]:
        response = _post_json(client, url, body)
        assert response.status_code == 401, url
        assert response.json()["code"] == "not_authenticated", url
    assert WorkspaceTab.objects.get(pk=tab.pk).title == "Тест"


# --- Task 3: chat (ask, undo), save and saved delete ---------------------------------------------------------------

SAVE_LIST = "Жагсаалт"
NEW_SQL = "SELECT ID, NAME FROM GOV_EMPLOYEES"


class FakeRefine:
    """Stands in for ws_service.refine_tab. `mode` picks the outcome; every call is recorded."""

    def __init__(self, mode: str = "ok", total: int | None = 2) -> None:
        self.mode = mode
        self.total = total
        self.calls: list[str] = []

    def __call__(self, user: object, tab: WorkspaceTab, text: str, today: object, provider: object) -> RefineResult:
        self.calls.append(text)
        if self.mode == "gone":
            return RefineResult(status="refused", reason=ws_service.TAB_GONE_REASON, version=None)
        if self.mode == "refused":
            WorkspaceMessage.objects.create(tab=tab, role="user", text=text)
            WorkspaceMessage.objects.create(tab=tab, role="assistant", text=ws_service.REFUSED_LINE)
            return RefineResult(status="refused", reason="refused", version=None)
        version = add_version(tab, text, NEW_SQL, "")
        WorkspaceTab.objects.filter(pk=tab.pk).update(title="Шинэ нэр")
        return RefineResult(status="ok", reason="", version=version, total=self.total)


@pytest.fixture
def refine(monkeypatch: pytest.MonkeyPatch) -> FakeRefine:
    fake = FakeRefine()
    monkeypatch.setattr("api.assistant_workspace.refine_tab", fake)
    monkeypatch.setattr("api.assistant_workspace.get_provider", lambda: object())
    return fake


def _chat_post(client: Client, pk: int, text: str) -> object:
    return _post_json(client, f"{WS}/tabs/{pk}/ask", {"q": text})


def test_ask_empty_501_chars_and_no_provider_codes_and_texts(
    db: None, client: Client, gate: dict[str, object], refine: FakeRefine, monkeypatch: pytest.MonkeyPatch
) -> None:
    open_gate(gate)
    user = _user("ws_ask_bad")
    tab = _tab(user)
    client.force_login(user)

    empty = _chat_post(client, tab.pk, "   ")
    long_line = _chat_post(client, tab.pk, "а" * 501)
    monkeypatch.setattr("api.assistant_workspace.get_provider", lambda: None)
    off = _chat_post(client, tab.pk, "Сайн уу")

    assert empty.status_code == 400
    assert empty.json() == {"code": "bad_input", "detail": ws_actions.CHAT_EMPTY_TEXT}
    assert long_line.status_code == 400
    assert long_line.json() == {"code": "bad_input", "detail": ws_actions.CHAT_TOO_LONG_TEXT}
    assert off.status_code == 404
    assert off.json() == {"code": "provider_off", "detail": PROVIDER_LINE}
    assert all(_no_store(r) for r in (empty, long_line, off))
    assert refine.calls == []


def test_ask_ok_returns_updated_chat_and_flags(
    db: None, client: Client, gate: dict[str, object], refine: FakeRefine
) -> None:
    open_gate(gate)
    user = _user("ws_ask_ok")
    tab = _tab(user)
    client.force_login(user)

    response = _chat_post(client, tab.pk, "Хэн хэн бэ?")

    assert response.status_code == 200
    body = response.json()
    assert body["table_changed"] is True
    assert body["title_changed"] is True
    assert body["zero_rows"] is False
    assert body["chat"]["sql"] == NEW_SQL
    assert body["chat"]["version_count"] == 2
    assert refine.calls == ["Хэн хэн бэ?"]
    assert _no_store(response)


def test_ask_zero_rows_flag_only_for_total_zero(
    db: None, client: Client, gate: dict[str, object], refine: FakeRefine
) -> None:
    open_gate(gate)
    user = _user("ws_ask_zero")
    tab = _tab(user)
    refine.total = 0
    client.force_login(user)

    body = _chat_post(client, tab.pk, "Хоосон").json()

    assert body["table_changed"] is True
    assert body["zero_rows"] is True


def test_ask_refused_by_the_guard_is_200_with_the_stored_line(
    db: None, client: Client, gate: dict[str, object], refine: FakeRefine
) -> None:
    open_gate(gate)
    user = _user("ws_ask_refused")
    tab = _tab(user)
    refine.mode = "refused"
    client.force_login(user)

    response = _chat_post(client, tab.pk, "Устгаад өг")

    assert response.status_code == 200
    body = response.json()
    assert body["table_changed"] is False
    assert body["title_changed"] is False
    assert body["zero_rows"] is False
    assert body["chat"]["messages"][-1] == {"role": "assistant", "text": ws_service.REFUSED_LINE}
    assert body["chat"]["version_count"] == 1
    assert _no_store(response)


def test_ask_foreign_tab_is_404_and_calls_nothing(
    db: None, client: Client, gate: dict[str, object], refine: FakeRefine
) -> None:
    open_gate(gate)
    owner = _user("ws_ask_owner")
    tab = _tab(owner)
    intruder = _user("ws_ask_intruder")
    client.force_login(intruder)

    response = _chat_post(client, tab.pk, "Хулгай")

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    assert refine.calls == []
    assert _no_store(response)


def test_ask_tab_closed_during_the_ask_is_404_not_found(
    db: None, client: Client, gate: dict[str, object], refine: FakeRefine
) -> None:
    open_gate(gate)
    user = _user("ws_ask_gone")
    tab = _tab(user)
    refine.mode = "gone"
    client.force_login(user)

    response = _chat_post(client, tab.pk, "Сайн уу")

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_chat_lines_in_answer_are_oldest_first(
    db: None, client: Client, gate: dict[str, object], refine: FakeRefine
) -> None:
    open_gate(gate)
    user = _user("ws_ask_order")
    tab = _tab(user)
    WorkspaceMessage.objects.create(tab=tab, role="user", text="Нэг")
    WorkspaceMessage.objects.create(tab=tab, role="assistant", text="Хоёр")
    refine.mode = "refused"
    client.force_login(user)

    body = _chat_post(client, tab.pk, "Гурав").json()

    assert [m["text"] for m in body["chat"]["messages"]] == ["Нэг", "Хоёр", "Гурав", ws_service.REFUSED_LINE]


def test_undo_flags_and_chat_after(
    db: None, client: Client, gate: dict[str, object], host: FakeHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    open_gate(gate)
    monkeypatch.setattr(ws_service, "HrHost", lambda: host)  # note_undo reads the row count through ws_service
    user = _user("ws_undo")
    tab = _tab(user)
    add_version(tab, "Хоёр", NEW_SQL, "")
    client.force_login(user)

    response = _post_json(client, f"{WS}/tabs/{tab.pk}/undo")

    assert response.status_code == 200
    body = response.json()
    assert body["table_changed"] is True
    assert body["chat"]["version_count"] == 1
    assert body["chat"]["sql"] == BASE_SQL
    assert body["chat"]["messages"][-1]["role"] == "assistant"
    assert _no_store(response)


def test_undo_one_version_is_200_table_changed_false(
    db: None, client: Client, gate: dict[str, object], host: FakeHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    open_gate(gate)
    monkeypatch.setattr(ws_service, "HrHost", lambda: host)
    user = _user("ws_undo_one")
    tab = _tab(user)
    client.force_login(user)

    response = _post_json(client, f"{WS}/tabs/{tab.pk}/undo")

    assert response.status_code == 200
    assert response.json()["table_changed"] is False
    assert response.json()["chat"]["messages"] == []
    assert response.json()["chat"]["version_count"] == 1


def test_save_uses_the_posted_tool_settings_and_current_sql(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("ws_save")
    tab = _tab(user)
    client.force_login(user)

    response = _post_json(
        client,
        f"{WS}/tabs/{tab.pk}/save",
        {"name": SAVE_LIST, "visibility": "private", "sort": ["NAME:desc"], "cols": ["ID"]},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == SAVE_LIST
    assert body["visibility"] == "private"
    table = SavedTable.objects.get(pk=body["id"])
    assert table.sql == BASE_SQL
    assert table.author == user
    stored = json.loads(table.settings)
    assert stored["columns"] == ["ID"]
    assert stored["sort"] == [["NAME", "desc"]]
    assert _no_store(response)


def test_save_hostile_visibility_and_80_81_char_names(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("ws_save_names")
    tab = _tab(user)
    client.force_login(user)

    hostile = _post_json(client, f"{WS}/tabs/{tab.pk}/save", {"name": "Нэр", "visibility": "admin"})
    eighty = _post_json(client, f"{WS}/tabs/{tab.pk}/save", {"name": "а" * 80})
    too_long = _post_json(client, f"{WS}/tabs/{tab.pk}/save", {"name": "а" * 81})

    assert hostile.status_code == 201
    assert hostile.json()["visibility"] == "shared"
    assert eighty.status_code == 201
    assert too_long.status_code == 400
    assert too_long.json() == {"code": "bad_input", "detail": ws_actions.SAVE_NAME_TEXT}


def test_save_empty_tab_and_refused_base_are_400_with_django_text(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("ws_save_bad")
    empty = new_tab(user, "Хоосон")
    refused = _tab(user, sql="SELECT NAME FROM NO_SUCH_VIEW")
    client.force_login(user)

    empty_response = _post_json(client, f"{WS}/tabs/{empty.pk}/save", {"name": "Нэр"})
    refused_response = _post_json(client, f"{WS}/tabs/{refused.pk}/save", {"name": "Нэр"})

    assert empty_response.status_code == 400
    assert empty_response.json() == {"code": "bad_input", "detail": ws_actions.SAVE_EMPTY_TEXT}
    assert refused_response.status_code == 400
    assert refused_response.json()["code"] == "bad_input"
    assert refused_response.json()["detail"]
    assert not SavedTable.objects.filter(author=user).exists()
    assert _no_store(refused_response)


def test_saved_delete_author_ok_other_403_missing_or_private_404_and_manager_ok(
    db: None, client: Client, gate: dict[str, object]
) -> None:
    open_gate(gate)
    author = _user("ws_del_author")
    other = _user("ws_del_other")
    manager = _user("ws_del_manager")
    manager.user_permissions.add(Permission.objects.get(codename="manage_saved_tables"))
    mine = _saved(author, "Миний")
    shared = _saved(author, "Нийтлэг")
    private = _saved(author, "Хувийн", visibility="private")
    managed = _saved(author, "Менежер")

    client.force_login(author)
    ok = _post_json(client, f"{SAVED}/{mine.pk}/delete")
    assert ok.status_code == 200
    assert ok.json() == {"text": ws_actions.DELETED_TEXT}
    assert _no_store(ok)
    assert not SavedTable.objects.filter(pk=mine.pk).exists()

    client.force_login(other)
    forbidden = _post_json(client, f"{SAVED}/{shared.pk}/delete")
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "forbidden"
    assert _no_store(forbidden)
    assert SavedTable.objects.filter(pk=shared.pk).exists()
    hidden = _post_json(client, f"{SAVED}/{private.pk}/delete")
    assert hidden.status_code == 404
    assert hidden.json()["code"] == "not_found"
    missing = _post_json(client, f"{SAVED}/{private.pk + 99999}/delete")
    assert missing.status_code == 404

    client.force_login(manager)
    allowed = _post_json(client, f"{SAVED}/{managed.pk}/delete")
    assert allowed.status_code == 200
    assert not SavedTable.objects.filter(pk=managed.pk).exists()


def test_chat_save_undo_and_saved_delete_on_closed_gate_are_404_workspace_off(
    db: None, client: Client, gate: dict[str, object], refine: FakeRefine
) -> None:
    owner = _user("ws_closed_new")
    tab = _tab(owner)
    table = _saved(owner)
    client.force_login(owner)

    for url, body in [
        (f"{WS}/tabs/{tab.pk}/ask", {"q": "Сайн"}),
        (f"{WS}/tabs/{tab.pk}/undo", {}),
        (f"{WS}/tabs/{tab.pk}/save", {"name": "Нэр"}),
        (f"{SAVED}/{table.pk}/delete", {}),
    ]:
        response = _post_json(client, url, body)
        assert response.status_code == 404, url
        assert response.json()["code"] == "workspace_off", url
        assert _no_store(response), url
    assert refine.calls == []
    assert SavedTable.objects.filter(pk=table.pk).exists()


# --- Output routes: Excel, print and copy of a tab and of a saved table ---

EXPORT_HEADERS = ["ID", "NAME"]  # the columns of BASE_SQL, as the header line shows them (no label is saved)
ROW_FILTER = {"f": "NAME|eq|Bat"}  # the FakeHost refuses a run with a WHERE clause when refuse_filtered is set


def _outs(kind: str, pk: int) -> dict[str, str]:
    """The Excel, print and copy addresses of a tab ("ws") or a saved table ("saved")."""
    base = f"{WS}/tabs/{pk}" if kind == "ws" else f"{SAVED}/{pk}"
    return {what: f"{base}/{what}" for what in ("excel", "print", "copy")}


def _all_outs(tab: WorkspaceTab, table: SavedTable) -> list[str]:
    return [*_outs("ws", tab.pk).values(), *_outs("saved", table.pk).values()]


def test_tab_excel_returns_a_workbook_with_header_and_rows(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("out_excel")
    tab = _tab(user)
    client.force_login(user)

    response = client.get(_outs("ws", tab.pk)["excel"])

    assert response.status_code == 200
    assert response["Content-Type"] == ws_views.XLSX_TYPE
    assert _no_store(response)
    rows = [list(row) for row in load_workbook(io.BytesIO(response.content)).active.iter_rows(values_only=True)]
    assert rows[0] == EXPORT_HEADERS
    assert rows[1][:2] == [1, "Aigerim"]


def test_tab_excel_filename_is_the_cleaned_title(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("out_name")
    tab = new_tab(user, 'Отчёт/"2026" Тест')
    add_version(tab, "Асуулт", BASE_SQL)
    client.force_login(user)

    disposition = client.get(_outs("ws", tab.pk)["excel"])["Content-Disposition"]

    assert disposition.startswith('attachment; filename="')
    name = unquote(disposition.split("filename*=UTF-8''", 1)[1])
    assert name.endswith(".xlsx")
    assert "/" not in name and '"' not in name
    assert "Тест" in name


def test_tab_print_returns_title_lines_headers_rows_count(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("out_print")
    tab = _tab(user)
    client.force_login(user)

    body = _pane_json(client, _outs("ws", tab.pk)["print"])

    assert body["title"] == "Тест хүснэгт"
    assert body["today"] == timezone.localdate().isoformat()
    assert body["lines"] == []
    assert body["headers"] == EXPORT_HEADERS
    assert body["count"] == 3 and body["cut"] is False
    assert len(body["rows"]) == 3
    assert body["rows"][0][0]["text"] == "1" and body["rows"][0][0]["numeric"] is True
    assert body["rows"][0][1]["text"] == "Aigerim" and body["rows"][0][1]["numeric"] is False


def test_tab_print_cut_flag_and_count_at_the_ceiling(
    db: None, client: Client, gate: dict[str, object], host: FakeHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    open_gate(gate)
    monkeypatch.setattr(ws_gate, "EXPORT_MAX_ROWS", 2)
    monkeypatch.setattr(ws_run, "EXPORT_MAX_ROWS", 2)
    user = _user("out_cut")
    tab = _tab(user)
    client.force_login(user)

    body = _pane_json(client, _outs("ws", tab.pk)["print"])

    assert body["cut"] is True
    assert body["count"] == 2
    assert len(body["rows"]) == 2


def test_tab_copy_text_header_plus_rows_and_rows_count(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("out_copy")
    tab = _tab(user)
    client.force_login(user)

    body = _pane_json(client, _outs("ws", tab.pk)["copy"])

    lines = body["text"].splitlines()
    assert len(lines) == 4
    assert lines[0] == "ID\tNAME"
    assert lines[1] == "1\tAigerim"
    assert body["rows"] == 3
    assert body["cut"] is False


def test_tab_copy_cut_flag(
    db: None, client: Client, gate: dict[str, object], host: FakeHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    open_gate(gate)
    monkeypatch.setattr(ws_gate, "EXPORT_MAX_ROWS", 2)
    monkeypatch.setattr(ws_run, "EXPORT_MAX_ROWS", 2)
    user = _user("out_copy_cut")
    tab = _tab(user)
    client.force_login(user)

    body = _pane_json(client, _outs("ws", tab.pk)["copy"])

    assert body["cut"] is True
    assert body["rows"] == 2


def test_refused_run_is_409_refused_with_the_line_on_all_three(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("out_refused")
    tab = _tab(user)
    host.refuse_filtered = True
    client.force_login(user)

    for what, url in _outs("ws", tab.pk).items():
        response = client.get(url, ROW_FILTER)
        assert response.status_code == 409, what
        assert response.json() == {"code": "refused", "detail": REFUSED_LINE}, what
        assert _no_store(response), what


def test_empty_tab_is_409_with_the_empty_tab_line(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("out_empty")
    tab = new_tab(user, "Хоосон")
    client.force_login(user)

    for what, url in _outs("ws", tab.pk).items():
        response = client.get(url)
        assert response.status_code == 409, what
        assert response.json() == {"code": "refused", "detail": ws_text.EMPTY_TAB_TEXT}, what


def test_saved_excel_print_copy_follow_the_saved_settings_and_the_address(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("out_saved")
    table = SavedTable.objects.create(
        name="Saved list",
        sql=BASE_SQL,
        labels="",
        settings=spec_to_json(Spec(sort=(("NAME", "asc"),))),
        author=user,
        visibility="shared",
    )
    client.force_login(user)
    outs = _outs("saved", table.pk)

    printed = _pane_json(client, outs["print"])
    assert printed["lines"][0].startswith("Эрэмбэ: ")  # the saved sort, with no address given
    assert any("ORDER BY" in sql for sql in host.sql)
    assert _pane_json(client, outs["copy"])["text"].splitlines()[0] == "ID\tNAME"

    filtered = _pane_json(client, outs["print"], ROW_FILTER)
    assert len(filtered["lines"]) == 1 and filtered["lines"][0].startswith("Шүүлтүүр:")
    excel = client.get(outs["excel"], ROW_FILTER)
    assert excel.status_code == 200
    assert excel["Content-Disposition"].startswith('attachment; filename="')


def test_private_saved_table_of_another_user_is_404_on_all_three(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    owner = _user("out_private_owner")
    intruder = _user("out_private_intruder")
    private = _saved(owner, "Owner private", "private")
    client.force_login(intruder)

    for what, url in _outs("saved", private.pk).items():
        missing = client.get(_outs("saved", private.pk + 99999)[what])
        hidden = client.get(url)
        assert hidden.status_code == missing.status_code == 404, what
        assert hidden.json() == missing.json(), what
        assert hidden.json()["code"] == "not_found", what
        assert b"Aigerim" not in hidden.content, what
    assert host.sql == []


def test_foreign_tab_is_404_on_all_three_and_no_rows_in_the_body(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    owner = _user("out_tab_owner")
    intruder = _user("out_tab_intruder")
    foreign = _tab(owner)
    client.force_login(intruder)

    for what, url in _outs("ws", foreign.pk).items():
        missing = client.get(_outs("ws", foreign.pk + 99999)[what])
        hidden = client.get(url)
        assert hidden.status_code == missing.status_code == 404, what
        assert hidden.json() == missing.json(), what
        assert hidden.json()["code"] == "not_found", what
        assert b"Aigerim" not in hidden.content, what
    assert host.sql == []


def test_closed_gate_is_404_workspace_off(db: None, client: Client, gate: dict[str, object], host: FakeHost) -> None:
    user = _user("out_closed")
    tab = _tab(user)
    table = _saved(user)
    client.force_login(user)

    for url in _all_outs(tab, table):
        response = client.get(url)
        assert response.status_code == 404, url
        assert response.json()["code"] == "workspace_off", url
        assert _no_store(response), url
    assert host.sql == []


def test_outputs_are_no_store(db: None, client: Client, gate: dict[str, object], host: FakeHost) -> None:
    open_gate(gate)
    user = _user("out_nostore")
    tab = _tab(user)
    table = _saved(user)
    client.force_login(user)

    for url in _all_outs(tab, table):
        assert _no_store(client.get(url)), url
    host.refuse_filtered = True
    for url in _all_outs(tab, table):
        assert _no_store(client.get(url, ROW_FILTER)), url


def test_anonymous_is_401_on_the_output_routes(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("out_anon")
    tab = _tab(user)
    table = _saved(user)

    for url in _all_outs(tab, table):
        response = client.get(url)
        assert response.status_code == 401, url
        assert response.json()["code"] == "not_authenticated", url


def test_exports_do_not_write_the_spec_back(db: None, client: Client, gate: dict[str, object], host: FakeHost) -> None:
    open_gate(gate)
    user = _user("out_no_write")
    tab = _tab(user, settings=spec_to_json(Spec(sort=(("NAME", "asc"),))))
    client.force_login(user)

    response = client.get(_outs("ws", tab.pk)["excel"], {"sort": "ID:desc"})

    assert response.status_code == 200
    stored = json.loads(WorkspaceVersion.objects.get(pk=tab.current().pk).settings)
    assert stored["sort"] == [["NAME", "asc"]]


# --- Step 6e task 1: the follow-up chips on the tab read, the ask answer and the undo answer ----------------------

BIRTH_SQL = "SELECT ID, NAME, BIRTH_DATE FROM GOV_EMPLOYEES"


def test_tab_read_ask_and_undo_answers_carry_chips(
    db: None,
    client: Client,
    gate: dict[str, object],
    refine: FakeRefine,
    host: FakeHost,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    open_gate(gate)
    monkeypatch.setattr(ws_service, "HrHost", lambda: host)
    user = _user("ws_chips")
    tab = _tab(user, BIRTH_SQL)
    client.force_login(user)
    age_chip = [{"label": AGE[0], "text": AGE[1]}]

    read = client.get(f"{WS}/tabs/{tab.pk}").json()
    assert read["chat"]["chips"] == age_chip

    asked = _chat_post(client, tab.pk, "Сайн уу").json()
    assert asked["chat"]["chips"] == []  # the refined table (NEW_SQL) has no chip to offer
    assert asked["chat"]["chips"] == [{"label": a, "text": b} for a, b in chips_of(tab.current())]

    undone = _post_json(client, f"{WS}/tabs/{tab.pk}/undo").json()
    assert undone["chat"]["chips"] == age_chip
    assert undone["chat"]["chips"] == [{"label": a, "text": b} for a, b in chips_of(tab.current())]


# --- Step 6e task 3: the chart route of a tab (GET /tabs/{pk}/chart) -------------------------------------------------

BAR = ChartSpec("bar", "NAME", ("ID",))  # the category is the name, the value the id: both are real columns of BASE_SQL


class ChartRefusingHost(FakeHost):
    """Refuses the chart's own run (up to CHART_MAX_ROWS rows); the one-row base run passes, as a stopped run does."""

    def execute(self, user: object, query: CheckedQuery, limits: Limits) -> Result:
        if limits.max_rows == CHART_MAX_ROWS:
            raise RuntimeError("the stub refuses the chart run")
        return super().execute(user, query, limits)


def _chart_tab(user: User, chart: ChartSpec | None = None, settings: str = "") -> WorkspaceTab:
    tab = new_tab(user, "График хүснэгт")
    add_version(tab, "Асуулт", BASE_SQL, settings, chart=chart_spec_to_json(chart))
    return tab


def test_chart_route_returns_payload_heads_and_lines(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("chart_payload")
    tab = _chart_tab(user, BAR)
    client.force_login(user)

    response = client.get(f"{WS}/tabs/{tab.pk}/chart")

    assert response.status_code == 200
    body = response.json()
    assert body["has_chart"] is True
    assert body["status_line"] == ""
    assert set(body["chart"]) == {"kind", "labels", "values", "money", "percent", "value_label", "series", "hrefs"}
    assert body["chart"]["kind"] == "bar"
    assert body["chart"]["labels"][:2] == ["Aigerim", "Bat"]
    assert body["chart"]["values"][:2] == [1, 2]
    assert body["chart"]["series"] == []
    assert body["chart"]["hrefs"] == []
    assert body["chart"]["value_label"] == body["heads"][0]
    assert body["heads"] == ["ID"]  # the catalogue gives these columns no Mongolian label: the column name shows
    assert body["category"] == "NAME"
    assert body["lines"][:2] == [{"label": "Aigerim", "cells": ["1"]}, {"label": "Bat", "cells": ["2"]}]
    assert len(body["lines"]) == len(body["chart"]["labels"]) == len(body["chart"]["values"])
    assert host.sql  # the chart reads the saved SQL once, through the governed run


def test_chart_route_kind_matches_ws_chart_for_the_six_plain_types(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    assert len(set(KINDS.values())) == 7
    user = _user("chart_kinds")
    client.force_login(user)

    for chart_type in ("bar", "hbar", "line", "area", "donut", "pie"):
        tab = _chart_tab(user, ChartSpec(chart_type, "NAME", ("ID",)))
        body = client.get(f"{WS}/tabs/{tab.pk}/chart").json()
        assert body["has_chart"] is True, chart_type
        assert body["chart"]["kind"] == KINDS[chart_type], chart_type
        assert body["chart"]["kind"] in set(KINDS.values()), chart_type


def test_chart_route_refused_run_gives_the_line_and_no_chart(
    db: None, client: Client, gate: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    open_gate(gate)
    monkeypatch.setattr(ws_run, "HrHost", lambda: ChartRefusingHost())
    user = _user("chart_refused")
    tab = _chart_tab(user, BAR)
    client.force_login(user)

    response = client.get(f"{WS}/tabs/{tab.pk}/chart")

    assert response.status_code == 200
    assert response.json() == {
        "has_chart": True,
        "status_line": REFUSED_LINE,
        "chart": None,
        "category": "",
        "heads": [],
        "lines": [],
    }


def test_chart_route_no_chart_gives_has_chart_false(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("chart_none")
    tab = _chart_tab(user, None)
    client.force_login(user)

    body = client.get(f"{WS}/tabs/{tab.pk}/chart").json()

    assert body == {"has_chart": False, "status_line": "", "chart": None, "category": "", "heads": [], "lines": []}


def test_chart_route_unusable_rows_give_has_chart_false(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("chart_unusable")
    client.force_login(user)
    text_value = _chart_tab(user, ChartSpec("bar", "ID", ("NAME",)))  # the value column holds text only
    no_rows = _chart_tab(user, BAR)
    host.rows = [(1, "Aigerim"), (2, "Bat")]
    text_body = client.get(f"{WS}/tabs/{text_value.pk}/chart").json()
    host.rows = []  # no rows at all
    empty_body = client.get(f"{WS}/tabs/{no_rows.pk}/chart").json()

    expected = {"has_chart": False, "status_line": "", "chart": None, "category": "", "heads": [], "lines": []}
    assert text_body == expected
    assert empty_body == expected


def test_chart_route_hostile_label_is_returned_as_plain_text(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    user = _user("chart_hostile")
    host.rows = [(1, "<img src=x onerror=alert(1)>"), (2, '"><script>alert(2)</script>')]
    tab = _chart_tab(user, BAR)
    client.force_login(user)

    body = client.get(f"{WS}/tabs/{tab.pk}/chart").json()

    assert body["has_chart"] is True
    assert body["chart"]["labels"] == ["<img src=x onerror=alert(1)>", '"><script>alert(2)</script>']
    assert body["lines"][0]["label"] == "<img src=x onerror=alert(1)>"


def test_chart_route_foreign_tab_is_404_without_data(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    open_gate(gate)
    owner = _user("chart_owner")
    tab = _chart_tab(owner, BAR)
    intruder = _user("chart_intruder")
    client.force_login(intruder)

    foreign = client.get(f"{WS}/tabs/{tab.pk}/chart")
    missing = client.get(f"{WS}/tabs/{tab.pk + 99999}/chart")

    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert foreign.json()["code"] == "not_found"
    assert host.sql == []


def test_chart_route_closed_gate_is_404_workspace_off(
    db: None, client: Client, gate: dict[str, object], host: FakeHost
) -> None:
    user = _user("chart_closed")
    tab = _chart_tab(user, BAR)
    client.force_login(user)

    response = client.get(f"{WS}/tabs/{tab.pk}/chart")

    assert response.status_code == 404
    assert response.json()["code"] == "workspace_off"
    assert _no_store(response)
    assert host.sql == []


def test_chart_route_is_no_store(db: None, client: Client, gate: dict[str, object], host: FakeHost) -> None:
    open_gate(gate)
    user = _user("chart_nostore")
    tab = _chart_tab(user, BAR)
    client.force_login(user)

    assert _no_store(client.get(f"{WS}/tabs/{tab.pk}/chart"))
    assert _no_store(client.get(f"{WS}/tabs/{tab.pk + 99999}/chart"))


def test_chart_route_anonymous_is_401(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    owner = _user("chart_anon_owner")
    tab = _chart_tab(owner, BAR)

    response = client.get(f"{WS}/tabs/{tab.pk}/chart")

    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"


def test_chart_route_does_not_write_the_spec(db: None, client: Client, gate: dict[str, object], host: FakeHost) -> None:
    open_gate(gate)
    user = _user("chart_no_write")
    settings = spec_to_json(Spec(sort=(("NAME", "asc"),)))
    tab = _chart_tab(user, BAR, settings=settings)
    client.force_login(user)
    versions = WorkspaceVersion.objects.filter(tab=tab).count()
    plain = client.get(f"{WS}/tabs/{tab.pk}/chart").json()

    response = client.get(f"{WS}/tabs/{tab.pk}/chart", {"sort": "ID:desc", "page": "2", "group": "NAME"})

    assert response.status_code == 200
    assert response.json() == plain  # the address does not change the chart
    assert WorkspaceVersion.objects.filter(tab=tab).count() == versions
    assert WorkspaceVersion.objects.get(pk=tab.current().pk).settings == settings
