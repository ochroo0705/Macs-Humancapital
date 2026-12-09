"""Promotional works (Урамшуулалт ажил үйлчилгээ) on an aggregate repair card, as the desktop program adds them.

Source: Source_XData/Source_Service/order_aggreg.pas and its .dfm (github infosystems-mn/autoservice). The body
card (order_kuzov.pas) has none of this.

- A promotion (DISCOUNTWORK_HEADER, edited in promotions.py) gives, per item class, a work and a discount %
  (DISCOUNT_WORKS). For an item class the desktop takes ONE row: the newest active header's first, `rows 1`
  (qryGetDiscWorkInfo: INACTIV = 'no', ENDDATE null or not passed, ORDER BY DISCOUNTWORK_ID DESC).
- When a part line is posted (qryServTransAfterPost:3026), once it is linked to its stock row (TRANSAC_IDENT), the
  part's item class (ITEMNAMES.ITEMCLASS, qryEqUnit) picks the promotion's work. The card's work line for that work
  and that stock row (SERVJOBS.WORK_IDENT + TRANS_IDENT) is changed, or added: quantity = the part's, discount % =
  the promotion's, both through Delphi's AsInteger (rounded, ties to even, as Python's round).
  A new line starts as any new work line does (qryServJobsNewRecord:2075, WORK_IDENTChange:2090): the work's
  catalogue price with VAT as PRICE_NT and BASEPRICE, card % 0, the card's VAT rate, WORKS.IS_OTHER.
- Then the work lines whose stock row is gone are deleted (qryServJobBonusClear).
- RefreshItemBonusesLink:3602 does the same for every stock row of the card (GET_RETURNITEM: what was issued, less
  returns): after a part is deleted (qryServTransAfterDelete:3019) and from the card's «Урамшуулал» button.

The customer price lists (USECUST_PRICE) are not applied: the web writes USECUST_PRICE 0 on its cards.
"""

from typing import Any

from autoservice import pricing
from autoservice.quotes import _insert, _next_id

PROMOTION = (
    "SELECT w.WORK_IDENT, w.DISC_PERCENT FROM DISCOUNTWORK_HEADER h "
    "JOIN DISCOUNT_WORKS w ON w.DISCOUNTWORK_IDENT = h.DISCOUNTWORK_ID AND w.ITEMCLASS_IDENT = %s "
    "WHERE h.INACTIV = 'no' AND (h.ENDDATE IS NULL OR h.ENDDATE >= CURRENT_TIMESTAMP) "
    "ORDER BY h.DISCOUNTWORK_ID DESC ROWS 1"
)

# qryServJobBonusClear, word for word: a promotional line whose stock row is no longer among the card's.
CLEAR = (
    "DELETE FROM SERVJOBS WHERE SERVCARD_IDENT = %s AND TRANS_IDENT IS NOT NULL AND NOT EXISTS ("
    "SELECT t.TRANS_ID FROM TRANSAC t JOIN ORDERS o ON o.ORDER_ID = t.ORDER_IDENT "
    "AND o.SERVCARD_IDENT = SERVJOBS.SERVCARD_IDENT WHERE t.TRANS_ID = SERVJOBS.TRANS_IDENT)"
)

# qryServItemTrans: the card's stock rows, less returns (only the columns the refresh reads).
STOCK_ROWS = (
    "SELECT t.TRANS_ID, t.ITEM_IDENT, t.QUANTITY FROM ORDERS o "
    "LEFT JOIN GET_RETURNITEM(o.ORDER_ID, 0) t ON (0 = 0) "
    "WHERE o.SERVCARD_IDENT = %s AND t.DEGREE = 1 "
    "AND (o.STATUS IS NULL OR o.STATUS IN (SELECT STATUS FROM ORDERSTATUS)) "
    "ORDER BY o.ODATE"
)


def as_integer(value: Any) -> int:
    """Delphi's TField.AsInteger on a numeric field: Round, which takes a tie to the even number."""
    return round(float(value or 0))


def line_values(quantity: Any, disc: Any, price_nt: float, card: float, rate: float) -> dict[str, float]:
    """The columns a promotional line's quantity and discount set, the rest following as the desktop grid
    recalculates them (qryServJobsQUANTITYChange): `price_nt` is the VAT-included price, `rate` the line's VAT %."""
    line = {"qty": as_integer(quantity), "price": price_nt, "disc": float(as_integer(disc)), "card": card, "vat": True}
    db = pricing.line_to_db(line, rate > 0, rate)
    return {k: db[k] for k in ("QUANTITY", "PRICE", "TOTAL", "TOTAL_NT")} | {"DISC_PERCENT": db["DISCOUNT"]}


def _item_class(c: Any, item_id: int) -> int:
    c.execute(
        "SELECT n.ITEMCLASS FROM ITEM i LEFT JOIN ITEMNAMES n ON n.ITEMNAME_ID = i.ITEMNAME_IDENT WHERE i.ITEM_ID = %s",
        [item_id],
    )
    row = c.fetchone()
    return int(row[0] or 0) if row else 0


def _put(c: Any, pk: int, stock_id: int, item_id: int, quantity: Any) -> bool:
    """Add or change the promotional line of one stock row. True when its item class has a promotion."""
    item_class = _item_class(c, item_id)
    if item_class <= 0:
        return False
    c.execute(PROMOTION, [item_class])
    promo = c.fetchone()
    if promo is None:
        return True  # the class is known; the desktop still clears below
    work_id, disc = int(promo[0]), promo[1]
    c.execute(
        "SELECT FIRST 1 SERVJOB_ID, PRICE_NT, CARD_PERCENT, PROC_N FROM SERVJOBS "
        "WHERE SERVCARD_IDENT = %s AND WORK_IDENT = %s AND TRANS_IDENT = %s ORDER BY SERVJOB_ID",
        [pk, work_id, stock_id],
    )
    job = c.fetchone()
    if job is not None:
        job_id, price_nt, card, rate = job
        values = line_values(quantity, disc, float(price_nt or 0), float(card or 0), float(rate or 0))
        sets = ", ".join(f"{col} = %s" for col in values)
        c.execute(f"UPDATE SERVJOBS SET {sets} WHERE SERVJOB_ID = %s", [*values.values(), job_id])  # noqa: S608
        return True
    c.execute("SELECT PRICE, IS_OTHER FROM WORKS WHERE WORK_ID = %s", [work_id])
    work = c.fetchone()
    c.execute("SELECT VAT_PERCENT FROM SERVCARDS WHERE SERVCARD_ID = %s", [pk])
    card_row = c.fetchone()
    price = float(work[0] or 0) if work else 0.0
    rate = float(card_row[0] or 0) if card_row else 0.0
    values = line_values(quantity, disc, price, 0.0, rate)
    _insert(
        c,
        "SERVJOBS",
        values
        | {
            "SERVJOB_ID": _next_id(c, "GEN_SERVJOBS_ID"),
            "SERVCARD_IDENT": pk,
            "WORK_IDENT": work_id,
            "TRANS_IDENT": stock_id,
            "PRICE_NT": price,
            "BASEPRICE": price,
            "CARD_PERCENT": 0.0,
            "PROC_N": rate,
            "IS_OTHER": ((work[1] or "").strip() if work else "") or "no",
            "IS_PEOPLETIME": 0,
            "CITYTAX": 0.0,
            "EMP_IDENT": None,
            "WTOTAL": 0.0,
        },
    )
    return True


def after_post(c: Any, pk: int, trans_ids: list[int]) -> None:
    """qryServTransAfterPost for each part line posted (inserted or changed) on the card."""
    cleared = False
    for trans_id in trans_ids:
        c.execute("SELECT TRANSAC_IDENT, ITEM_IDENT, QUANTITY FROM SERV_TRANS WHERE TRANS_ID = %s", [trans_id])
        row = c.fetchone()
        if row is None or row[0] is None:
            continue
        if _put(c, pk, int(row[0]), int(row[1]), row[2]):
            cleared = True
    if cleared:
        c.execute(CLEAR, [pk])


def refresh(c: Any, pk: int) -> None:
    """RefreshItemBonusesLink: every stock row of the card, then the lines left without one."""
    c.execute(STOCK_ROWS, [pk])
    for stock_id, item_id, quantity in c.fetchall():
        if stock_id is not None and item_id is not None:
            _put(c, pk, int(stock_id), int(item_id), quantity)
    c.execute(CLEAR, [pk])
