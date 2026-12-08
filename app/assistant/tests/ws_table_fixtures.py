"""Shared fixtures and the fake host of the workspace table tests.

The Django table pages are gone (P5); the service tests of the table (ws_outputs, ws_run, ws_labels, the exports) still
need the same fake Firebird host, gate seams and tab helper. This module is not collected by pytest (its name does not
start with test_); test modules import the names they use from here.
"""

import re

import pytest
from django.core.cache import cache
from sqlcore.catalogue import Catalogue, Column, View
from sqlcore.check import CheckedQuery
from sqlcore.limits import Limits, Result

from assistant import sqlanswer, ws_gate, ws_run
from assistant.models import WorkspaceTab
from assistant.ws_service import add_version, new_tab

EMPLOYEES = View(
    name="GOV_EMPLOYEES",
    description="Employees you may see",
    columns=(Column("ID", "employee id"), Column("NAME", "full name")),
)
CATALOGUE = Catalogue(views=(EMPLOYEES,))
WITH_N = Catalogue(
    views=(
        View(
            name="GOV_EMPLOYEES",
            description="Employees you may see",
            columns=(Column("ID", "employee id"), Column("NAME", "full name"), Column("N", "a count column")),
        ),
    )
)
EMPTY_CATALOGUE = Catalogue(views=())
BASE_SQL = "SELECT ID, NAME FROM GOV_EMPLOYEES"
BASE_COLUMNS = ("ID", "NAME")
ROWS = [(1, "Aigerim"), (2, "Bat"), (3, None)]
WINDOW = re.compile(r"FIRST (\d+)(?: SKIP (\d+))?")  # the window the checker renders for a page


class FakeHost:
    """Records every SQL it is asked to run. Applies the Firebird window when the SQL has one, so a page past the end
    is empty. Each failure switch makes that kind of run raise (the runner reports it as a refusal)."""

    def __init__(self) -> None:
        self.columns: tuple[str, ...] = BASE_COLUMNS
        self.rows: list[tuple[object, ...]] = list(ROWS)
        self.total = 3
        self.sql: list[str] = []
        self.page_fails = False
        self.count_fails = False
        self.views_empty = False
        self.with_n = False

    def catalogue_for(self, user: object) -> Catalogue:
        if self.views_empty:
            return EMPTY_CATALOGUE
        return WITH_N if self.with_n else CATALOGUE

    def execute(self, user: object, query: CheckedQuery, limits: Limits) -> Result:
        self.sql.append(query.sql)
        if "COUNT(*)" in query.sql:
            if self.count_fails:
                raise RuntimeError("count failed")
            return Result(columns=("N",), rows=((self.total,),), truncated=False)
        if self.page_fails and "FIRST " in query.sql:
            raise RuntimeError("page failed")
        rows = list(self.rows)
        match = WINDOW.search(query.sql)
        if match:
            skip = int(match.group(2) or 0)
            rows = rows[skip : skip + int(match.group(1))]
        return Result(columns=self.columns, rows=tuple(rows[: limits.max_rows + 1]), truncated=False)

    def cancel(self, user: object) -> None:
        pass

    def page_sql(self) -> str:
        """The last SQL that asked for a page of rows (the checker renders the window as FIRST n SKIP m)."""
        return [text for text in self.sql if "FIRST " in text][-1]


@pytest.fixture(autouse=True)
def _clear_gate_cache() -> None:
    """The gate answer is cached per user for a minute: every test starts with an empty cache."""
    cache.clear()


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """The gate is open for every user: switch on, database ready, one view. A test may change the switch."""
    state: dict[str, object] = {"views": (EMPLOYEES,)}
    monkeypatch.setattr(sqlanswer, "_setting_enabled", lambda: True)
    monkeypatch.setattr(sqlanswer, "_database_ready", lambda: True)
    monkeypatch.setattr(ws_gate, "catalogue_views", lambda user: state["views"])
    return state


@pytest.fixture
def host(monkeypatch: pytest.MonkeyPatch) -> FakeHost:
    """The fake host, used by every run the workspace makes."""
    fake = FakeHost()
    monkeypatch.setattr(ws_run, "HrHost", lambda: fake)
    return fake


def _tab(user, sql: str = BASE_SQL, settings: str = "") -> WorkspaceTab:
    tab = new_tab(user, "Тест хүснэгт")
    add_version(tab, "Асуулт", sql, settings)
    return tab
