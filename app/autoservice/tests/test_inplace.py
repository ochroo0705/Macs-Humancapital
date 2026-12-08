"""Card lines changed in place (step 7): which stored line each incoming one updates, the mechanics' EMP_WORKS rows
as the desktop's UpdateCurrentEmpWork builds them, and the stock check once the lines are written. No database."""

from datetime import datetime
from typing import Any

import pytest

from autoservice import line_checks as lc
from autoservice import repairs


def test_lines_sent_back_with_their_id_are_updated_the_rest_inserted_and_the_missing_deleted() -> None:
    updates, gone = repairs.plan_lines([10, 11, 12], [11, None, 10])
    assert updates == {0: 11, 2: 10}
    assert gone == [12]


def test_an_unknown_or_repeated_id_makes_a_new_line() -> None:
    updates, gone = repairs.plan_lines([10, 11], [10, 10, 99])
    assert updates == {0: 10}  # the copied line and the foreign id are inserted
    assert gone == [11]


def test_a_card_without_lines_inserts_everything() -> None:
    assert repairs.plan_lines([], [None, 5]) == ({}, [])
    assert repairs.plan_lines([3, 4], []) == ({}, [3, 4])


@pytest.mark.parametrize(
    ("value", "expected"),
    [(15, 15), (0, None), (-3, None), ("15", None), (True, None), (1.5, None), (None, None)],
)
def test_only_a_positive_whole_number_is_a_line_id(value: Any, expected: int | None) -> None:
    assert repairs._line_id({"line_id": value}) == expected


def test_cleaned_lines_carry_their_id() -> None:
    works = repairs._clean_works([{"ref": 432, "qty": 1, "price": 85000, "line_id": 7}, {"ref": 432, "qty": 1}])
    assert [w["line_id"] for w in works] == [7, None]
    parts = repairs._clean_parts([{"ref": 9, "qty": 2, "price": 100, "line_id": 3}])
    assert parts[0]["line_id"] == 3


def test_emp_works_take_the_desktop_group_values() -> None:
    # work, emp, VAT, disc, card %, price, base price, price with VAT, qty, total, total with VAT
    rows = repairs.emp_work_rows([(432, 4905, 10, 5, 2, 1000, 1100, 1100, 2, 1900, 2090)])
    assert rows == {
        (432, 4905): {
            "QUANTITY": 2.0,
            "DISC_PERCENT": 7.0,  # discount + card, as qryEmpWorksBeforePost
            "PRICE": 1000.0,
            "PROC_N": 10.0,
            "TOTAL": 1900.0,
            "PRICE_NT": 1100.0,
            "TOTAL_NT": 2090.0,
            "BASEPRICE": 1100.0,
        }
    }


def test_one_work_and_mechanic_at_two_prices_is_added_up_not_overwritten() -> None:
    rows = repairs.emp_work_rows(
        [(432, 4905, 0, 0, 0, 100, 100, 100, 1, 100, 100), (432, 4905, 0, 0, 0, 150, 150, 150, 2, 300, 300)]
    )
    row = rows[(432, 4905)]
    assert (row["QUANTITY"], row["TOTAL"], row["TOTAL_NT"]) == (3.0, 400.0, 400.0)  # FINISH compares TOTAL_NT sums


class _Script:
    """A cursor answering each SELECT from a list of (SQL fragment, rows), in order of the calls."""

    def __init__(self, answers: list[tuple[str, list[tuple[Any, ...]]]]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, list[Any]]] = []
        self._rows: list[tuple[Any, ...]] = []

    def execute(self, sql: str, params: list[Any]) -> None:
        self.calls.append((sql, list(params)))
        if sql.lstrip().upper().startswith("SELECT"):
            fragment, rows = self.answers.pop(0)
            assert fragment in sql, (fragment, sql)
            self._rows = rows
        else:
            self._rows = []

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows


def test_emp_works_are_updated_in_place_and_new_ones_added_with_the_entry_month() -> None:
    c = _Script(
        [
            (
                "GROUP BY WORK_IDENT, EMP_IDENT",
                [(432, 4905, 0, 0, 0, 100, 100, 100, 1, 100, 100), (500, 4905, 0, 0, 0, 50, 50, 50, 1, 50, 50)],
            ),
            ("SELECT EMPWORK_ID", [(77, 432, 4905)]),
        ]
    )
    repairs._write_emp_works(c, 19000, datetime(2026, 11, 28, 9, 30))
    sqls = [sql for sql, _ in c.calls]
    assert sqls[1].startswith("DELETE FROM EMP_WORKS")  # qryEmpWorksClear
    update = next((sql, p) for sql, p in c.calls if sql.startswith("UPDATE EMP_WORKS"))
    assert update[1][-1] == 77 and 2026 in update[1] and 11 in update[1]
    insert = next((sql, p) for sql, p in c.calls if sql.startswith("INSERT INTO EMP_WORKS"))
    assert "SALTYPE" in insert[0] and 500 in insert[1] and 11 in insert[1]
    assert not any("WDATE" in sql or "FINISHED" in sql for sql in sqls)


def test_a_card_without_mechanics_keeps_its_emp_works() -> None:
    c = _Script([("GROUP BY WORK_IDENT, EMP_IDENT", [])])
    repairs._write_emp_works(c, 19000, datetime(2026, 11, 28))
    assert len(c.calls) == 1


def test_stock_is_checked_without_the_cards_own_lines() -> None:
    when = datetime(2026, 12, 8, 10, 0)
    need = lc.StockNeed(9, "Тос", 4, when)

    def script(balance_after: float) -> _Script:
        return _Script(
            [
                ("FROM SERV_TRANS", [(when, 4)]),
                ("SELECT ITEMTYP", [(1,)]),
                ("CALC_ITEMPRICEBAL", [(balance_after,)]),
            ]
        )

    lc.check_stock_written(script(0), 19000, [need])  # the 4 held were all there was: passes
    with pytest.raises(lc.LineError):
        lc.check_stock_written(script(-1), 19000, [need])
    c = script(5)
    lc.check_stock_written(c, 19000, [need])
    assert c.calls[2][1][1] > when  # the balance includes the lines of that very second


def test_non_stock_items_are_not_checked() -> None:
    c = _Script([("FROM SERV_TRANS", [(None, None)]), ("SELECT ITEMTYP", [(2,)])])
    lc.check_stock_written(c, 19000, [lc.StockNeed(9, "Ажил", 100, datetime(2026, 12, 8))])
    assert len(c.calls) == 2
