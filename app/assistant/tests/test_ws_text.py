"""The workspace table's text helpers (ws_text.py): number and cell text, the reason lines, the operator words and
the column names. Pure functions: no database, no request. ws_views keeps the old private names as the same objects,
and the seam `_catalogue_views` is looked up at call time."""

from decimal import Decimal
from math import nan

from sqlcore.catalogue import Column, View

from assistant import sqlanswer, ws_gate, ws_text, ws_views
from assistant.ws_sql import Filter

PEOPLE = View(
    name="GOV_EMPLOYEES",
    description="Employees",
    columns=(Column("NAME", "full name", label_mn="Нэр"),),
)


def _broken(user: object) -> tuple:
    raise RuntimeError("catalogue down")


def test_number_text_whole_float_and_int() -> None:
    assert ws_text.number_text(121.0) == "121"
    assert ws_text.number_text(1905) == "1905"  # an int (an id, a year) is never changed
    assert ws_text.number_text(True) == "True"
    assert ws_text.number_text(None) == ""
    assert ws_text.number_text("x") == "x"


def test_number_text_two_decimals_and_tiny_value() -> None:
    assert ws_text.number_text(121.4795) == "121.48"
    assert ws_text.number_text(1e-7) == "1e-07"  # a tiny value does not read as zero


def test_number_text_nan_and_infinity_keep_their_text() -> None:
    assert ws_text.number_text(nan) == "nan"
    assert ws_text.number_text(float("inf")) == "inf"


def test_number_text_decimal_scale() -> None:
    assert ws_text.number_text(Decimal("2500000.00")) == "2500000.00"
    assert ws_text.number_text(Decimal("3.14159")) == "3.14"


def test_cell_of_marks_numbers() -> None:
    assert ws_text.cell_of(5) == {"text": "5", "numeric": True}
    assert ws_text.cell_of(True) == {"text": "True", "numeric": False}
    assert ws_text.cell_of("Бат") == {"text": "Бат", "numeric": False}


def test_cells_of_marks_after_number_and_label() -> None:
    cells = ws_text.cells_of([1, "a", None], ("ID", "NAME"))
    assert cells[0] == {"text": "1", "numeric": True, "label": "ID"}  # the first cell has no cell before it
    assert cells[1]["after_number"] is True  # the cell after a number gets left padding
    assert cells[1]["numeric"] is False and "label" not in cells[2]
    assert cells[2]["after_number"] is False


def test_reason_line_splits_unavailable_by_reason_constant() -> None:
    assert ws_text.reason_line("unavailable", sqlanswer.NO_VIEWS_REASON) == ws_text.TABLE_REASONS["no_views"]
    assert ws_text.reason_line("unavailable", sqlanswer.UNAVAILABLE_REASON) == ws_text.TABLE_REASONS["unavailable"]
    assert ws_text.reason_line("off", "") == ws_text.TABLE_REASONS["off"]
    assert ws_text.reason_line("weird", "echo <b>") == ws_text.TABLE_REASONS["refused"]


def test_operator_words_and_filter_label() -> None:
    assert ws_text.filter_label(Filter("NAME", "contains", "Бат"), {}) == "NAME агуулсан «Бат»"
    assert ws_text.filter_label(Filter("NAME", "empty", ""), {"NAME": "Нэр"}) == "Нэр хоосон"
    assert ws_text.OP_LABELS["notempty"] == "хоосон биш"


def test_shown_uses_label_or_name() -> None:
    assert ws_text.shown({"NAME": "Нэр"}, "name") == "Нэр"
    assert ws_text.shown({}, "name") == "name"


def test_model_labels_of_keeps_only_text_values() -> None:
    assert ws_text.model_labels_of('{"name": "Нэр", "n": 1, "x": "Тоо"}') == {"NAME": "Нэр", "X": "Тоо"}
    assert ws_text.model_labels_of("[1]") == {}
    assert ws_text.model_labels_of("not json") == {}
    assert ws_text.model_labels_of("") == {}


def test_names_of_uses_view_label_then_model_label() -> None:
    names = ws_text.names_of(
        lambda user: (PEOPLE,), object(), "SELECT NAME, CODE FROM GOV_EMPLOYEES", ("NAME", "CODE"), '{"code": "Код"}'
    )
    assert names == {"NAME": "Нэр", "CODE": "Код"}


def test_names_of_survives_a_failing_catalogue() -> None:
    assert ws_text.names_of(_broken, object(), "SELECT COL FROM X", ("COL",)) == {"COL": "COL"}


def test_condition_names_of_survives_a_failing_catalogue() -> None:
    assert ws_text.condition_names_of(_broken, object(), "SELECT COL FROM X") == {}


def test_ws_views_keeps_the_old_names_as_the_same_objects() -> None:
    assert ws_views.number_text is ws_text.number_text
    assert ws_views._cell is ws_text.cell_of
    assert ws_views._cells is ws_text.cells_of
    assert ws_views._reason_line is ws_text.reason_line
    assert ws_views.TABLE_REASONS is ws_text.TABLE_REASONS


def test_ws_views_names_looks_up_the_seam_at_call_time(monkeypatch) -> None:
    monkeypatch.setattr(ws_gate, "catalogue_views", lambda user: (PEOPLE,))
    monkeypatch.setattr(ws_views, "_catalogue_views", lambda user: (PEOPLE,))
    assert ws_views._names(object(), "SELECT NAME FROM GOV_EMPLOYEES", ("NAME",)) == {"NAME": "Нэр"}
