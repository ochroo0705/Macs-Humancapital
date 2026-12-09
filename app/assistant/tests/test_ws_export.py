"""Export of the workspace table (Task 11): the Excel file, the print page and the copied text cover every row under the
address's sort, filters and columns, up to EXPORT_MAX_ROWS. The page parameter is ignored.

No Firebird: the fake host and the gate fixtures come from ws_table_fixtures, and HrHost is patched in ws_run.
"""

# ruff: noqa: F811  (the fixtures are named again as test arguments)
import io
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from django.test import override_settings
from openpyxl import load_workbook

from assistant import ws_excel
from assistant.tests.ws_table_fixtures import (  # noqa: F401 (fixtures and helpers of the table tests)
    BASE_SQL,
    FakeHost,
    _clear_gate_cache,
    _tab,
    gate,
    host,
)

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
REFUSED_LINE = "Энэ хүснэгтийг одоо харуулах боломжгүй байна. Шүүлтүүрээ арилгаад үзнэ үү."  # ws_text.TABLE_REASONS
EXPORTS = ("ws_excel", "ws_print", "ws_copy")


def _sheet(content: bytes):
    return load_workbook(io.BytesIO(content)).active


def _refuse_when(host: FakeHost, monkeypatch: pytest.MonkeyPatch, marker: str) -> None:
    """The fake host raises (the runner reports a refusal) for any run whose SQL contains the marker."""
    original = host.execute

    def execute(user, query, limits):
        if marker in query.sql:
            raise RuntimeError("refused for the test")
        return original(user, query, limits)

    monkeypatch.setattr(host, "execute", execute)


def test_excel_bytes_types_and_empty_cells() -> None:
    data = ws_excel.ws_excel_bytes(
        ("ID", "NAME", "AMOUNT", "WHEN"),
        [(1, "a", Decimal("12.50"), date(2026, 1, 5)), (2, None, None, None)],
        "Тест",
    )

    sheet = _sheet(data)
    rows = list(sheet.iter_rows(values_only=True))
    assert rows[0] == ("ID", "NAME", "AMOUNT", "WHEN")
    assert rows[1][0] == 1 and rows[1][1] == "a" and rows[1][2] == 12.5
    assert rows[1][3] == datetime(2026, 1, 5)
    assert rows[2] == (2, None, None, None)
    assert sheet.title == "Тест"


def test_excel_bytes_cut_note_is_the_first_row() -> None:
    data = ws_excel.ws_excel_bytes(("ID",), [(1,), (2,)], "Тест", cut=True)

    rows = list(_sheet(data).iter_rows(values_only=True))
    assert rows[0][0] == "Эхний 2 мөрийг харуулав"
    assert rows[1] == ("ID",)
    assert rows[2] == (1,)


def test_sheet_and_file_names_are_cleaned() -> None:
    assert ws_excel.sheet_title("") == ws_excel.DEFAULT_SHEET
    assert len(ws_excel.sheet_title("x" * 40)) == 31
    assert ws_excel.sheet_title("a/b:c*?[d]") == "abcd"
    assert ws_excel.file_stem('a/b:c*?"<>|d') == "abcd"
    assert ws_excel.file_stem("   ") == "workspace"
    assert ws_excel.ascii_stem("Тест", "workspace-7") == "workspace-7"


def test_tsv_text_one_line_per_row() -> None:
    text = ws_excel.ws_tsv_text(("A", "B"), [("x\ty", None), ("line\nbreak", 3)])

    assert text == "A\tB\nx y\t\nline break\t3"


def test_sheet_title_removes_openpyxl_illegal_characters() -> None:
    assert ws_excel.sheet_title("Тест\x01\nX") == "ТестX"
    assert ws_excel.plain_title("a\x02b\tc") == "abc"


def test_formula_like_copy_cells_are_text() -> None:
    text = ws_excel.ws_tsv_text(("A",), [("=1+1",), (" =1",), ("@x",), ("-2",), ("+3",), ("ok",), ("a=b",)])

    assert text == "A\n'=1+1\n'=1\n'@x\n'-2\n'+3\nok\na=b"


@override_settings(TIME_ZONE="Asia/Ulaanbaatar", USE_TZ=True)
def test_excel_bytes_aware_datetime_is_written_in_the_local_zone() -> None:
    utc_noon = datetime(2026, 1, 5, 10, 30, tzinfo=timezone.utc)  # 18:30 in Ulaanbaatar (UTC+8)
    data = ws_excel.ws_excel_bytes(("T",), [(utc_noon,), (datetime(2026, 1, 5, 9, 0),)], "Тест")

    sheet = _sheet(data)
    assert sheet["A2"].value == datetime(2026, 1, 5, 18, 30)  # the screen's zone, not UTC
    assert sheet["A3"].value == datetime(2026, 1, 5, 9, 0)  # a naive value is written as it is


def test_excel_bytes_non_finite_numbers_are_text() -> None:
    data = ws_excel.ws_excel_bytes(
        ("N",),
        [(float("nan"),), (float("inf"),), (1.5,)],
        "Тест",
    )

    sheet = _sheet(data)
    assert sheet["A2"].data_type == "s" and sheet["A2"].value == "nan"
    assert sheet["A3"].data_type == "s" and sheet["A3"].value == "inf"
    assert sheet["A4"].value == 1.5


def test_copy_cells_that_start_with_hidden_whitespace_are_text() -> None:
    cases = {
        "\n=1+1": "'=1+1",
        " =1+1": "'=1+1",
        "\t=x": "'=x",
        "\u00a0=1": "'=1",
        "\x1c=1": "'=1",
        "\ufeff+5": "'+5",
        "ok": "ok",
        "a=b": "a=b",
        "  ": "",
    }
    for raw, expected in cases.items():
        assert ws_excel._tsv_cell(raw) == expected, repr(raw)
    assert ws_excel._tsv_cell("@x") == "'@x"
    assert ws_excel._tsv_cell(None) == ""


