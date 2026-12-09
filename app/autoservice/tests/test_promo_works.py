"""Promotional works added to an aggregate card as the desktop does (order_aggreg.pas qryServTransAfterPost:3026,
RefreshItemBonusesLink:3602, qryGetDiscWorkInfo, qryServJobBonusClear). No database: a scripted cursor."""

from typing import Any

import pytest

from autoservice import promo_works as pw
from autoservice import repairs


class Cursor:
    """Answers each statement from the first rule whose text occurs in it; records every statement."""

    def __init__(self, rules: list[tuple[str, list[tuple[Any, ...]]]]) -> None:
        self.rules = rules
        self.done: list[tuple[str, list[Any]]] = []
        self.rows: list[tuple[Any, ...]] = []

    def execute(self, sql: str, params: list[Any] | None = None) -> None:
        self.done.append((sql, list(params or [])))
        self.rows = next((rows for text, rows in self.rules if text in sql), [])

    def fetchone(self) -> tuple[Any, ...] | None:
        return self.rows[0] if self.rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self.rows

    def ran(self, text: str) -> list[list[Any]]:
        return [params for sql, params in self.done if text in sql]


PART = ("FROM SERV_TRANS WHERE TRANS_ID", [(9001, 55, 2)])  # TRANSAC_IDENT 9001, item 55, quantity 2
CLASS = ("n.ITEMCLASS", [(7,)])
PROMO = ("DISCOUNTWORK_HEADER", [(432, 50)])  # work 432 at 50 %
WORK = ("FROM WORKS WHERE WORK_ID", [(11000, "no")])
VAT = ("SELECT VAT_PERCENT FROM SERVCARDS", [(10,)])
GEN = ("GEN_ID(GEN_SERVJOBS_ID", [(700,)])


@pytest.mark.parametrize(("value", "expected"), [(2.4, 2), (2.5, 2), (3.5, 4), (None, 0), (1, 1)])
def test_as_integer_rounds_ties_to_even_like_delphi(value: Any, expected: int) -> None:
    assert pw.as_integer(value) == expected


def test_line_values_follow_the_desktop_grid() -> None:
    v = pw.line_values(2.4, 10.5, 11000.0, 0.0, 10.0)
    assert v["QUANTITY"] == 2 and v["DISC_PERCENT"] == 10.0
    assert v["PRICE"] == pytest.approx(9000.0)  # 11000 x 0.9 / 1.1
    assert v["TOTAL"] == pytest.approx(18000.0)
    assert v["TOTAL_NT"] == pytest.approx(22000.0)


def test_a_posted_part_adds_its_promotional_work_then_clears() -> None:
    c = Cursor([PART, CLASS, PROMO, ("FROM SERVJOBS WHERE SERVCARD_IDENT", []), WORK, VAT, GEN])
    pw.after_post(c, 15, [301])
    insert = next(sql for sql, _ in c.done if sql.startswith("INSERT INTO SERVJOBS"))
    values = dict(zip(insert.split("(")[1].split(")")[0].split(", "), c.ran("INSERT INTO SERVJOBS")[0], strict=True))
    assert values["SERVJOB_ID"] == 700 and values["SERVCARD_IDENT"] == 15
    assert values["WORK_IDENT"] == 432 and values["TRANS_IDENT"] == 9001  # the part's stock row
    assert values["QUANTITY"] == 2 and values["DISC_PERCENT"] == 50.0
    assert values["PRICE_NT"] == values["BASEPRICE"] == 11000.0 and values["PROC_N"] == 10.0
    assert values["CARD_PERCENT"] == 0.0 and values["EMP_IDENT"] is None
    assert c.ran("DELETE FROM SERVJOBS") == [[15]]
    assert c.ran("DISCOUNTWORK_HEADER") == [[7]]  # looked up by the item class


def test_a_posted_part_changes_the_line_it_already_has() -> None:
    held = ("FROM SERVJOBS WHERE SERVCARD_IDENT", [(88, 11000, 0, 10)])
    c = Cursor([PART, CLASS, PROMO, held])
    pw.after_post(c, 15, [301])
    assert not c.ran("INSERT INTO SERVJOBS")
    update = c.ran("UPDATE SERVJOBS")
    assert len(update) == 1 and update[0][-1] == 88
    assert c.ran("SERVCARD_IDENT = %s AND WORK_IDENT") == [[15, 432, 9001]]


def test_a_part_not_yet_linked_to_stock_is_skipped() -> None:
    c = Cursor([("FROM SERV_TRANS WHERE TRANS_ID", [(None, 55, 2)])])
    pw.after_post(c, 15, [301])
    assert not c.ran("DISCOUNTWORK_HEADER") and not c.ran("DELETE FROM SERVJOBS")


def test_a_class_without_promotion_adds_nothing_but_still_clears() -> None:
    c = Cursor([PART, CLASS, ("DISCOUNTWORK_HEADER", [])])
    pw.after_post(c, 15, [301])
    assert not c.ran("INSERT INTO SERVJOBS")
    assert c.ran("DELETE FROM SERVJOBS") == [[15]]


def test_an_item_without_class_neither_adds_nor_clears() -> None:
    c = Cursor([PART, ("n.ITEMCLASS", [(None,)])])
    pw.after_post(c, 15, [301])
    assert not c.ran("DISCOUNTWORK_HEADER") and not c.ran("DELETE FROM SERVJOBS")


def test_refresh_walks_every_stock_row_then_clears() -> None:
    rows = ("GET_RETURNITEM", [(9001, 55, 2), (9002, 56, 1), (None, None, None)])
    c = Cursor([rows, CLASS, PROMO, ("FROM SERVJOBS WHERE SERVCARD_IDENT", [(88, 11000, 0, 10)])])
    pw.refresh(c, 15)
    assert [p[2] for p in c.ran("SERVCARD_IDENT = %s AND WORK_IDENT")] == [9001, 9002]
    assert c.ran("DELETE FROM SERVJOBS") == [[15]]


def test_the_clear_is_the_desktops_statement() -> None:
    assert "TRANS_IDENT IS NOT NULL" in pw.CLEAR and "o.SERVCARD_IDENT = SERVJOBS.SERVCARD_IDENT" in pw.CLEAR
    assert "ORDER BY h.DISCOUNTWORK_ID DESC ROWS 1" in pw.PROMOTION and "h.INACTIV = 'no'" in pw.PROMOTION


def test_a_part_counts_as_posted_only_when_it_changed() -> None:
    stored = repairs.part_key((55, 2, 11000, 0, 0, 10))
    same = {"ITEM_IDENT": 55, "QUANTITY": 2.0, "PRICE_NT": 11000.0, "DISCOUNT": 0.0, "CARD_PERCENT": 0.0}
    same["PROC_N"] = 10.0
    assert repairs.part_key(same) == stored
    assert repairs.part_key(same | {"QUANTITY": 3.0}) != stored
    assert repairs.part_key(same | {"ITEM_IDENT": 56}) != stored
