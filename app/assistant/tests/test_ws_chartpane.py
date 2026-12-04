"""The chart view as a request-free module (ws_chartpane): the page of a version's chart, its plain numbers and the
figure text. ws_run's two reads are patched, so no Firebird is needed; the version is a real WorkspaceVersion.
"""

import pytest

from assistant import ws_run, ws_text
from assistant.models import WorkspaceVersion
from assistant.ws_chart import CHART_MAX_ROWS, ChartSpec, chart_spec_to_json
from assistant.ws_chartpane import chart_page_of, chart_table, figure_text
from assistant.ws_service import add_version, new_tab

BASE_SQL = "SELECT NAME, AMOUNT FROM GOV_EMPLOYEES"
COLUMNS = ("NAME", "AMOUNT")
ROWS = [("Aigerim", 1234), ("Bat", 1.5), ("Ceren", None)]


def _no_views(user: object) -> tuple:
    return ()


def _version(user, chart: str, sql: str = BASE_SQL, labels: str = "") -> WorkspaceVersion:
    tab = new_tab(user, "Test tab")
    return add_version(tab, "Question", sql, "", labels=labels, chart=chart)


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """ws_run.base_columns and ws_run.run_base answer from this state; run_base records the limit it was given."""
    state: dict[str, object] = {
        "base": ws_run.RunResult(status="ok", columns=COLUMNS),
        "run": ws_run.RunResult(status="ok", columns=COLUMNS, rows=tuple(ROWS)),
        "limits": [],
    }

    def base_columns(user: object, base_sql: str, host: object = None) -> ws_run.RunResult:
        return state["base"]  # type: ignore[return-value]

    def run_base(user: object, base_sql: str, host: object = None, limit: int = 0, timeout_s: float = 0) -> object:
        state["limits"].append(limit)  # type: ignore[attr-defined]
        return state["run"]

    monkeypatch.setattr(ws_run, "base_columns", base_columns)
    monkeypatch.setattr(ws_run, "run_base", run_base)
    return state


def test_none_version_gives_none(db: None, role_user, runs: dict[str, object]) -> None:
    user = role_user("staff")
    assert chart_page_of(_no_views, user, None) is None


def test_no_chart_saved_gives_none(db: None, role_user, runs: dict[str, object]) -> None:
    user = role_user("staff")
    assert chart_page_of(_no_views, user, _version(user, chart="")) is None


def test_invalid_spec_for_the_columns_gives_none(db: None, role_user, runs: dict[str, object]) -> None:
    user = role_user("staff")
    chart = chart_spec_to_json(ChartSpec("bar", "MISSING", ("AMOUNT",)))
    assert chart_page_of(_no_views, user, _version(user, chart=chart)) is None


def test_refused_base_run_gives_none(db: None, role_user, runs: dict[str, object]) -> None:
    user = role_user("staff")
    runs["base"] = ws_run.RunResult(status="refused", reason="sql error")
    chart = chart_spec_to_json(ChartSpec("bar", "NAME", ("AMOUNT",)))
    assert chart_page_of(_no_views, user, _version(user, chart=chart)) is None


def test_refused_run_gives_the_reason_line_and_no_payload(db: None, role_user, runs: dict[str, object]) -> None:
    user = role_user("staff")
    runs["run"] = ws_run.RunResult(status="refused", reason="sql error")
    chart = chart_spec_to_json(ChartSpec("bar", "NAME", ("AMOUNT",)))
    page = chart_page_of(_no_views, user, _version(user, chart=chart))
    assert page is not None
    assert page.status_line == ws_text.reason_line("refused", "sql error")
    assert page.status_line != ""
    assert page.payload is None
    assert page.heads == [] and page.lines == []


def test_text_values_give_no_payload_and_no_line(db: None, role_user, runs: dict[str, object]) -> None:
    user = role_user("staff")
    chart = chart_spec_to_json(ChartSpec("bar", "AMOUNT", ("NAME",)))  # the value column holds text only
    page = chart_page_of(_no_views, user, _version(user, chart=chart))
    assert page is not None
    assert page.payload is None
    assert page.status_line == ""


def test_payload_heads_and_lines_for_a_plain_chart(db: None, role_user, runs: dict[str, object]) -> None:
    user = role_user("staff")
    chart = chart_spec_to_json(ChartSpec("bar", "NAME", ("AMOUNT",)))
    page = chart_page_of(_no_views, user, _version(user, chart=chart))
    assert page is not None
    assert page.payload is not None
    assert page.status_line == ""
    assert page.category == "NAME"
    assert page.heads == ["AMOUNT"]
    assert page.lines == [
        ("Aigerim", ["1,234"]),
        ("Bat", ["1.50"]),
        ("Ceren", ["—"]),
    ]


def test_series_chart_has_one_head_per_series(db: None, role_user, runs: dict[str, object]) -> None:
    user = role_user("staff")
    runs["base"] = ws_run.RunResult(status="ok", columns=("NAME", "AMOUNT", "TEAM"))
    runs["run"] = ws_run.RunResult(
        status="ok",
        columns=("NAME", "AMOUNT", "TEAM"),
        rows=(("Aigerim", 10, "A"), ("Aigerim", 5, "B"), ("Bat", 7, "A")),
    )
    chart = chart_spec_to_json(ChartSpec("bar", "NAME", ("AMOUNT",), series_by="TEAM"))
    page = chart_page_of(_no_views, user, _version(user, chart=chart))
    assert page is not None
    assert page.heads == ["A", "B"]
    assert page.lines == [("Aigerim", ["10", "5"]), ("Bat", ["7", "—"])]


def test_figure_text_whole_two_places_and_dash() -> None:
    assert figure_text(1234.0) == "1,234"
    assert figure_text(1.5) == "1.50"
    assert figure_text(None) == "—"


def test_chart_table_plain_payload_uses_the_value_heading() -> None:
    payload = {"labels": ["a", "b"], "values": [1.0, None], "value_label": "Sum", "series": []}
    assert chart_table(payload) == (["Sum"], [("a", ["1"]), ("b", ["—"])])


def test_labels_use_the_version_labels_for_headings(db: None, role_user, runs: dict[str, object]) -> None:
    user = role_user("staff")
    chart = chart_spec_to_json(ChartSpec("bar", "NAME", ("AMOUNT",)))
    page = chart_page_of(_no_views, user, _version(user, chart=chart, labels='{"AMOUNT": "Sum"}'))
    assert page is not None
    assert page.heads == ["Sum"]


def test_run_is_limited_to_the_chart_row_ceiling(db: None, role_user, runs: dict[str, object]) -> None:
    user = role_user("staff")
    chart = chart_spec_to_json(ChartSpec("bar", "NAME", ("AMOUNT",)))
    chart_page_of(_no_views, user, _version(user, chart=chart))
    assert runs["limits"] == [CHART_MAX_ROWS]
