# ruff: noqa: S608  -- SQL text here is built only from constants of this module and %s marks; values are parameters
"""Aggregate repair sheets (агрегат засвар) in MACS: SERVCARDS (SERVCARD_TYPE = 1) with SERVJOBS (works), EMP_WORKS
(the mechanic of each work), SERV_TRANS (parts) and JOURNAL (payments).

Most of the accounting is done by the database itself, so this module only feeds it the way the desktop program does:
  * inserting a SERV_TRANS row makes its trigger create the ORDERS / TRANSAC (stock and sales) rows;
  * FINISH_SERVCARDS checks the card (every work has a mechanic, nothing is left to pay), sets SERV_STATUS = 2, and the
    SERVCARDS_AI0 trigger then posts the journal (SERVCARDS2JOURNAL). Nothing here re-implements that.
Money columns follow pricing.py. Rules read out of the database's own procedures are noted where they are used.
"""

import logging
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

from django.conf import settings
from django.db import DatabaseError, connection

from autoservice import card_prices, line_checks, pay_accounts, pricing, promo_works
from autoservice.quotes import (
    QuoteError,
    _clean_lines,
    _day_start,
    _insert,
    _next_id,
    _number,
    _optional_id,
    _text,
    cut,
    vehicle,
)

log = logging.getLogger(__name__)

AGGREGATE = 1  # SERVCARDS.SERVCARD_TYPE of an aggregate repair
BODY = 2  # ... of a body (кузов) repair
NOT_STARTED, STARTED, FINISHED = 0, 1, 2

LIMITS = {"doc_no": 12, "user": 12, "journal_user": 20, "note": 800, "desc": 400}

HEADER_FROM = """
FROM SERVCARDS s
LEFT JOIN BRANCH b ON b.BRANCH_ID = s.BRANCH_IDENT
LEFT JOIN CAR_REF r ON r.CAR_ID = s.CAR_IDENT
LEFT JOIN CUSTOMER cu ON cu.CUST_ID = s.REQCUST_IDENT
LEFT JOIN DIS_CARD dc ON dc.DISCOUNT_CARD = s.DISCOUNT_CARD
"""
HEADER_COLUMNS = (
    ("id", "s.SERVCARD_ID"),
    ("doc_no", "s.DOC_NO"),
    ("date_in", "s.ENTRY_DATE"),
    ("started_at", "s.STARTED_DATE"),
    ("date_out", "s.EXIT_DATE"),
    ("status", "s.SERV_STATUS"),
    ("branch_id", "s.BRANCH_IDENT"),
    ("branch", "b.DESCRIPTION"),
    ("vehicle_id", "s.CAROWNER_IDENT"),
    ("car_id", "s.CAR_IDENT"),
    ("mark", "r.DESCRIPTION"),
    ("plate", "s.CAR_NO"),
    ("customer", "s.REQCUST_NAME"),
    ("customer_id", "s.REQCUST_IDENT"),
    ("org", "cu.DESCRIPTION"),
    ("phone", "s.REQCUST_PHONE"),
    ("vin", "s.VIN_NUMBER"),
    ("body_no", "s.KUZOV_NO"),
    ("engine_type", "s.ENGINE_TYPE"),
    ("engine_no", "s.ENGINE_NUMBER"),
    ("color", "s.CAR_COLOR"),
    ("certificate", "s.CERTIFICATE"),
    ("driver_no", "s.DRIVER_NO"),
    ("year", "s.MAKE_YEAR"),
    ("odometer", "s.SPEEDOMETER_REF"),
    ("remark", "s.NOTE"),
    ("warranty", "s.SHOCK_WARRANTY"),
    ("vat_percent", "s.VAT_PERCENT"),
    ("settle_later", "s.IS_RECIEVABLE"),
    ("internal", "s.IS_EXPENSE"),
    ("expense_acct", "s.EXPENSE_ACC"),
    ("card_id", "s.DISCOUNT_CARD"),
    ("card_no", "dc.CARDNO"),
    ("garage_day", "s.GARAGE_DAY"),
    ("garage_price", "s.GARAGE_PRICE"),
    ("quote_id", "s.PRICEVOTE_IDENT"),
    ("price_list_id", "s.PRICE_LIST_IDENT"),  # "Зарах үнэ": the customer's price list (card_prices)
    ("user", "s.REG_USER"),
    ("appraiser", "s.ESTIMATED_PERSON"),  # body sheets: who valued the damage, and when
    ("appraisal_date", "s.ESTIMATED_DATE"),
)
HEADER_SELECT = ", ".join(sql for _, sql in HEADER_COLUMNS)

# What the customer pays for a card's lines, and what has been paid (the same rule as CALC_SERVCARDREP).
WORKS_SUM = (
    "(SELECT SUM(j.TOTAL_NT * (1 - (COALESCE(j.DISC_PERCENT, 0) + COALESCE(j.CARD_PERCENT, 0)) / 100)) "
    "FROM SERVJOBS j WHERE j.SERVCARD_IDENT = s.SERVCARD_ID)"
)
PARTS_SUM = (
    "(SELECT SUM(t.TOTAL_NT * (1 - (COALESCE(t.DISCOUNT, 0) + COALESCE(t.CARD_PERCENT, 0)) / 100)) "
    "FROM SERV_TRANS t WHERE t.SERVCARD_IDENT = s.SERVCARD_ID)"
)
PAID_SUM = "(SELECT SUM(p.JAMOUNT) FROM JOURNAL p WHERE p.SERVCARD_IDENT = s.SERVCARD_ID)"


class RepairError(QuoteError):
    """A request the data does not allow (the message is shown to the user)."""


class RepairLocked(RepairError):
    """The card is finished (or has payments) and cannot be changed that way."""


# Exceptions the database raises, by name -> what to tell the user.
DB_MESSAGES = {
    "EMPJOB_NOT_EQUAL": "Ажил бүрт засварчин оноогоогүй эсвэл ажлын дүн засварчны ажилтай тэнцэхгүй байна.",
    "PAYMENT_NOT_EQUAL": "Төлбөр бүрэн хийгдээгүй байна. Үлдэгдэл 0 болтол төлбөр бүртгэнэ үү.",
    "SERVCARD_DATE_IS_NULL": "Орсон болон гарсан огноо заавал байх ёстой.",
    "SERVCARD_CANNOTEDIT": "Дууссан картыг засах боломжгүй.",
    "SERVCARD_CANNOTDELETE": "Дууссан картын төлбөрийг өөрчлөх боломжгүй.",
    "SERVCARD_JOURNALEXISTS": "Журнал үүссэн тул устгах боломжгүй.",
    "CHKPREVENT_DATE": "Энэ огноо хаагдсан тул өөрчлөх боломжгүй.",
    "NOTSELECTCUST": "Авлагын дансанд харилцагч заавал байх ёстой.",
    "SERVCARD_CONFIG_ISNULL": "Захиалгат засварын дансны тохиргоо (НӨАТ-ийн данс гэх мэт) дутуу байна. "
    "Салбарын тохиргоог шалгана уу.",
}


def db_error(e: DatabaseError) -> RepairError:
    """The database's own refusal as a RepairError with a message for the user."""
    text = str(e).upper()
    for name, message in DB_MESSAGES.items():
        if name in text:
            return RepairLocked(message)
    log.warning("Database refused a repair request: %s", e)
    detail = f" ({' '.join(str(e).split())})" if settings.DEBUG else ""  # the real reason, for developers only
    return RepairError("Мэдээллийн сан хүсэлтийг зөвшөөрсөнгүй." + detail)


def _header(values: tuple[Any, ...]) -> dict[str, Any]:
    h = {key: _text(v) for (key, _), v in zip(HEADER_COLUMNS, values, strict=True)}
    h["status"] = int(h["status"] or 0)
    h["started"] = h["status"] >= STARTED
    h["finished"] = h["status"] == FINISHED
    h["vat_on"] = float(h["vat_percent"] or 0) > 0
    h["warranty"] = h["warranty"] == "yes"
    h["settle_later"] = h["settle_later"] == "yes"
    h["internal"] = h["internal"] == "yes"
    h["garage_on"] = bool(h["garage_day"])
    h["garage"] = float(h["garage_price"] or 0)
    h["no"] = int(h["doc_no"]) if str(h["doc_no"] or "").isdigit() else h["id"]
    return h


CHUNK = 200  # ids per IN (...): Firebird allows at most 1500


def _chunks(ids: list[int]) -> Iterator[list[int]]:
    for i in range(0, len(ids), CHUNK):
        yield ids[i : i + CHUNK]


def _marks(ids: list[int]) -> str:
    return ", ".join(["%s"] * len(ids))


def _day(v: Any) -> str:
    return v.strftime("%Y-%m-%d") if v else ""


def _work_lines(pks: list[int]) -> dict[int, list[dict[str, Any]]]:
    """The works of these cards, by card id (a few queries however many cards there are)."""
    out: dict[int, list[dict[str, Any]]] = {pk: [] for pk in pks}
    for chunk in _chunks(pks):
        with connection.cursor() as c:
            c.execute(  # noqa: S608 - the f-string only holds %s marks
                "SELECT j.SERVCARD_IDENT, j.WORK_IDENT, w.CODE, w.DESCRIPTION, j.QUANTITY, j.PRICE, j.DISC_PERCENT, "
                "j.CARD_PERCENT, j.PRICE_NT, j.BASEPRICE, j.PROC_N, j.EMP_IDENT, e.DESCRIPTION, e.CODE, "
                "j.STARTDATE, j.ENDDATE, j.DUEDATE, w.WORK_TYPE, j.SERVJOB_ID "
                "FROM SERVJOBS j JOIN WORKS w ON w.WORK_ID = j.WORK_IDENT "
                "LEFT JOIN CUSTOMER e ON e.CUST_ID = j.EMP_IDENT "
                f"WHERE j.SERVCARD_IDENT IN ({_marks(chunk)}) ORDER BY j.SERVJOB_ID",  # noqa: S608 - only %s marks
                chunk,
            )
            for row in c.fetchall():
                card, ref, code, name, qty, price, disc, cardpct, price_nt, base, rate, emp, emp_name, emp_code = row[
                    :14
                ]
                started, ended, due, work_kind, job_id = row[14:]
                # `vat` follows the line's own rate: SERVJOBS has no VAT_AMOUNT column.
                line = pricing.line_from_db(qty, price, disc, cardpct, rate, price_nt, base, rate)
                line.update(
                    line_id=job_id,  # SERVJOB_ID: sent back, the line is changed in place (replace)
                    ref=ref,
                    code=_text(code) or "",
                    name=_text(name) or "",
                    mech_id=emp,
                    mech=_text(emp_name) or "",
                    mech_code=_text(emp_code) or "",
                    started_on=_day(started),
                    done_on=_day(ended),
                    due=_day(due),
                    kind=work_kind,  # WORKS.WORK_TYPE: 1 Төмрийн, 2 Замаск, 3 Будаг, other Бусад
                )
                out[card].append(line)
    return out


def _shares(pks: list[int]) -> dict[int, list[dict[str, Any]]]:
    """Body sheets: each mechanic's share (%) of the work types 1-4 (EMP_WORKPERCENT), by card id."""
    out: dict[int, list[dict[str, Any]]] = {pk: [] for pk in pks}
    for chunk in _chunks(pks):
        with connection.cursor() as c:
            c.execute(
                "SELECT p.SERVCARD_IDENT, p.EMP_IDENT, e.DESCRIPTION, e.CODE, p.WPERCENT1, p.WPERCENT2, "
                "p.WPERCENT3, p.WPERCENT4 FROM EMP_WORKPERCENT p LEFT JOIN CUSTOMER e ON e.CUST_ID = p.EMP_IDENT "
                f"WHERE p.SERVCARD_IDENT IN ({_marks(chunk)}) ORDER BY e.DESCRIPTION",
                chunk,
            )
            for card, emp, name, code, *pct in c.fetchall():
                out[card].append(
                    {
                        "mech_id": emp,
                        "mech": _text(name) or "",
                        "code": _text(code) or "",
                        "pct": [float(v or 0) for v in pct],
                    }
                )
    return out


def _part_lines(pks: list[int]) -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = {pk: [] for pk in pks}
    for chunk in _chunks(pks):
        with connection.cursor() as c:
            c.execute(  # noqa: S608 - the f-string only holds %s marks
                "SELECT t.SERVCARD_IDENT, t.ITEM_IDENT, i.ITEMCODE, i.DESCRIPTION, i.BARCODE, t.TRANSDATE, t.QUANTITY, "
                "t.PRICE, t.DISCOUNT, t.CARD_PERCENT, t.VAT_AMOUNT, t.PRICE_NT, t.PROC_N, t.BAL_QTY, t.TRANS_ID "
                "FROM SERV_TRANS t JOIN ITEM i ON i.ITEM_ID = t.ITEM_IDENT "
                f"WHERE t.SERVCARD_IDENT IN ({_marks(chunk)}) ORDER BY t.TRANS_ID",  # noqa: S608 - only %s marks
                chunk,
            )
            for row in c.fetchall():
                card, ref, code, name, barcode, when, qty, price, disc, cardpct, vat_amount, price_nt, rate, bal = row[
                    :14
                ]
                line = pricing.line_from_db(qty, price, disc, cardpct, vat_amount, price_nt, price_nt, rate)
                line.update(
                    line_id=row[14],  # TRANS_ID: sent back, the line is changed in place (replace)
                    ref=ref,
                    code=_text(code) or "",
                    barcode=_text(barcode) or "",
                    name=_text(name) or _text(barcode) or "",
                    date=when.isoformat(timespec="seconds") if when else "",
                    stock=float(bal) if bal is not None else None,
                )
                out[card].append(line)
    return out


def payments(pks: list[int]) -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = {pk: [] for pk in pks}
    for chunk in _chunks(pks):
        with connection.cursor() as c:
            c.execute(  # noqa: S608 - the f-string only holds %s marks
                "SELECT p.SERVCARD_IDENT, p.JOURNAL_ID, p.JDATE, p.JAMOUNT, p.BANK_IDENT, k.DESCRIPTION, p.DBACC_NUM, "
                "p.CRACC_NUM, p.USER_NAME FROM JOURNAL p LEFT JOIN BANKS k ON k.BANK_ID = p.BANK_IDENT "
                f"WHERE p.SERVCARD_IDENT IN ({_marks(chunk)}) ORDER BY p.JDATE, p.JOURNAL_ID",  # noqa: S608
                chunk,
            )
            for card, jid, when, amount, bank, method, debit, credit, user in c.fetchall():
                out[card].append(
                    {
                        "id": jid,
                        "date": when.isoformat(timespec="seconds") if when else "",
                        "amount": float(amount or 0),
                        "bank_id": bank,
                        "method": _text(method) or "",
                        "account": _text(debit) or "",
                        "credit": _text(credit) or "",
                        "user": _text(user) or "",
                    }
                )
    return out


def balance(pk: int) -> dict[str, float]:
    """What the database itself says about the card (CALC_SERVCARDBAL): the same numbers FINISH_SERVCARDS checks."""
    with connection.cursor() as c:
        c.execute(
            "SELECT SALETOTAL, DISCOUNT, JTOTAL, DUETOTAL, TOTAL_NT, VAT_AMOUNT, WTOTAL, MATTOTAL, EMPWTOTAL "
            "FROM CALC_SERVCARDBAL(%s)",
            [pk],
        )
        row = c.fetchone()
    keys = ("sale_total", "discount", "paid", "due", "total", "vat", "works_total", "parts_total", "mechanic_total")
    return {k: round(float(v or 0), 2) for k, v in zip(keys, row or (), strict=False)}


def load(pk: int, kind: int = AGGREGATE) -> dict[str, Any] | None:
    """One card, whole, with the database's own totals."""
    with connection.cursor() as c:
        c.execute(
            f"SELECT {HEADER_SELECT} {HEADER_FROM} WHERE s.SERVCARD_ID = %s AND s.SERVCARD_TYPE = %s",  # noqa: S608
            [pk, kind],
        )
        row = c.fetchone()
    if row is None:
        return None
    card = _header(row)
    card.update(
        works=_work_lines([pk])[pk],
        parts=_part_lines([pk])[pk],
        pays=payments([pk])[pk],
        shares=_shares([pk])[pk],
        totals=balance(pk),
    )
    return card


def load_many(ids: list[int], kind: int = AGGREGATE) -> list[dict[str, Any]]:
    """Whole cards (header, works, parts, payments) for these ids, in this order. No `totals`: that is one database
    procedure call per card, and the reports add the lines up themselves."""
    headers: dict[int, dict[str, Any]] = {}
    for chunk in _chunks(ids):
        with connection.cursor() as c:
            c.execute(
                f"SELECT {HEADER_SELECT} {HEADER_FROM} WHERE s.SERVCARD_TYPE = %s "  # noqa: S608 - constants, %s marks
                f"AND s.SERVCARD_ID IN ({_marks(chunk)})",
                [kind, *chunk],
            )
            for row in c.fetchall():
                card = _header(row)
                headers[card["id"]] = card
    known = [i for i in ids if i in headers]
    works, parts, pays, shares = _work_lines(known), _part_lines(known), payments(known), _shares(known)
    for i in known:
        headers[i].update(works=works[i], parts=parts[i], pays=pays[i], shares=shares[i])
    return [headers[i] for i in known]


def listing(
    filters: dict[str, str], limit: int, offset: int, kind: int = AGGREGATE
) -> tuple[list[dict[str, Any]], int]:
    where = ["s.SERVCARD_TYPE = %s"]
    params: list[Any] = [kind]
    if filters.get("status", "").isdigit():
        where.append("COALESCE(s.SERV_STATUS, 0) = %s")
        params.append(int(filters["status"]))
    if filters.get("mode") in ("sheet", "internal"):
        where.append("COALESCE(s.IS_EXPENSE, 'no') " + ("= 'yes'" if filters["mode"] == "internal" else "<> 'yes'"))
    if filters.get("plate"):
        where.append("UPPER(s.CAR_NO) LIKE UPPER(CAST(%s AS VARCHAR(255)))")
        params.append(f"%{filters['plate']}%")
    if filters.get("org"):
        where.append("UPPER(cu.DESCRIPTION) LIKE UPPER(CAST(%s AS VARCHAR(255)))")
        params.append(f"%{filters['org']}%")
    if filters.get("q"):
        like = f"%{filters['q']}%"
        where.append(
            "(s.DOC_NO LIKE CAST(%s AS VARCHAR(255)) OR UPPER(s.CAR_NO) LIKE UPPER(CAST(%s AS VARCHAR(255))) "
            "OR UPPER(s.REQCUST_NAME) LIKE UPPER(CAST(%s AS VARCHAR(255))) "
            "OR UPPER(cu.DESCRIPTION) LIKE UPPER(CAST(%s AS VARCHAR(255))))"
        )
        params += [like] * 4
    # The report windows ask only for their period: by entry date, or by exit date ("date_field": "out"; a card that
    # has not left has none and is left out). `to` is the last day itself, whole.
    column = "s.EXIT_DATE" if filters.get("date_field") == "out" else "s.ENTRY_DATE"
    if filters.get("from"):
        where.append(f"{column} >= %s")
        params.append(_day_start(filters["from"]))
    if filters.get("to"):
        where.append(f"{column} < %s")
        params.append(_day_start(filters["to"]) + timedelta(days=1))
    clause = " WHERE " + " AND ".join(where)
    with connection.cursor() as c:
        c.execute(f"SELECT COUNT(*) {HEADER_FROM}{clause}", params)  # noqa: S608 - constants + parameters
        total = int(c.fetchone()[0])
        c.execute(
            f"SELECT FIRST {int(limit)} SKIP {int(offset)} {HEADER_SELECT}, {WORKS_SUM}, {PARTS_SUM}, {PAID_SUM} "  # noqa: S608
            f"{HEADER_FROM}{clause} ORDER BY s.ENTRY_DATE DESC, s.SERVCARD_ID DESC",
            params,
        )
        rows = c.fetchall()
    n = len(HEADER_COLUMNS)
    out = []
    for row in rows:
        card = _header(row[:n])
        works, parts, paid = (float(v or 0) for v in row[n:])
        card.update(
            works_total=round(works, 2), parts_total=round(parts, 2), total=round(works + parts, 2), paid=round(paid, 2)
        )
        out.append(card)
    return out, total


# --- writing -----------------------------------------------------------------------------------------------------


def journal(filters: dict[str, str], limit: int, kind: int = AGGREGATE) -> list[dict[str, Any]]:
    """The real journal of the aggregate cards: the payments (JOURNALCODE GEN, JOURNAL.SERVCARD_IDENT) and the
    postings the database makes when a card is finished (SRV: income, VAT, material cost; JOURNAL.JORDER_IDENT).
    For SRV rows JORDER_IDENT is the card id; for other codes it is an order id, hence the code in the join."""
    where = ["s.SERVCARD_TYPE = %s"]
    params: list[Any] = [kind]
    if filters.get("from"):
        where.append("p.JDATE >= %s")
        params.append(_day_start(filters["from"]))
    if filters.get("to"):
        where.append("p.JDATE < %s")
        params.append(_day_start(filters["to"]) + timedelta(days=1))
    with connection.cursor() as c:
        c.execute(
            f"SELECT FIRST {int(limit)} p.JOURNAL_ID, p.JDATE, p.JNUMBER, p.DBACC_NUM, p.CRACC_NUM, p.JAMOUNT, "  # noqa: S608
            "p.JWHAT, p.JOURNALCODE, s.SERVCARD_ID, s.DOC_NO, s.CAR_NO, s.IS_EXPENSE, s.NOTE, s.VIN_NUMBER, "
            "dc.DESCRIPTION, cc.DESCRIPTION FROM JOURNAL p "
            "JOIN SERVCARDS s ON (p.JOURNALCODE = 'GEN' AND p.SERVCARD_IDENT = s.SERVCARD_ID) "
            "OR (p.JOURNALCODE = 'SRV' AND p.JORDER_IDENT = s.SERVCARD_ID) "
            "LEFT JOIN CUSTOMER dc ON dc.CUST_ID = p.DBCUST_IDENT "
            "LEFT JOIN CUSTOMER cc ON cc.CUST_ID = p.CRCUST_IDENT "
            f"WHERE {' AND '.join(where)} ORDER BY p.JDATE, p.JOURNAL_ID",
            params,
        )
        rows = c.fetchall()
    out = []
    for r in rows:
        (jid, when, number, debit, credit, amount, memo, code, card) = r[:9]
        (doc_no, plate, internal, note, vin, partner, cpartner) = r[9:]
        out.append(
            {
                "id": jid,
                "date": when.isoformat(timespec="seconds") if when else "",
                "no": _text(number) or "",
                "debit": _text(debit) or "",
                "credit": _text(credit) or "",
                "amount": round(float(amount or 0), 2),
                "memo": _text(memo) or "",
                "code": _text(code) or "",
                "card_id": card,
                "doc_no": _text(doc_no) or "",
                "plate": _text(plate) or "",
                "internal": _text(internal) == "yes",
                "remark": _text(note) or "",
                "vin": _text(vin) or "",
                "partner": _text(partner) or "",
                "cpartner": _text(cpartner) or "",
            }
        )
    return out


def _item(c: Any, item_id: int) -> dict[str, Any]:
    c.execute(
        "SELECT i.INC_ACC, i.DESCRIPTION, i.BARCODE, "
        "(SELECT FIRST 1 b.BARCODES_ID FROM BARCODES b WHERE b.ITEMNAME_IDENT = i.ITEMNAME_IDENT) "
        "FROM ITEM i WHERE i.ITEM_ID = %s",
        [item_id],
    )
    row = c.fetchone()
    if row is None:
        raise RepairError("Сэлбэг (бараа) олдсонгүй.")
    income, name, barcode, barcode_id = row
    if not (income or "").strip():
        raise RepairError(f"«{_text(name) or _text(barcode)}» барааны орлогын данс тохируулаагүй байна.")
    return {"income": income.strip(), "name": _text(name) or _text(barcode) or "", "barcode_id": barcode_id}


def _employee(c: Any, emp_id: int) -> None:
    """A mechanic is a CUSTOMER flagged as an employee (that is what EMP_WORKS.EMP_IDENT points at)."""
    c.execute("SELECT 1 FROM CUSTOMER WHERE CUST_ID = %s AND EMPLOYEE = 'yes'", [emp_id])
    if c.fetchone() is None:
        raise RepairError("Засварчин олдсонгүй.")


def _clean_works(raw: Any) -> list[dict[str, Any]]:
    lines = _clean_lines(raw, "work_id", "Ажил")
    for line, src in zip(lines, raw or [], strict=True):
        line["line_id"] = _line_id(src)
        line["mech_id"] = _optional_id(src.get("mech_id"), "Засварчин")
        line["started_on"] = _opt_when(src.get("started_on"))
        line["done_on"] = _opt_when(src.get("done_on"))
        line["due"] = _opt_when(src.get("due"))
    return lines


def _clean_parts(raw: Any) -> list[dict[str, Any]]:
    lines = _clean_lines(raw, "item_id", "Сэлбэг")
    for line, src in zip(lines, raw or [], strict=True):
        line["line_id"] = _line_id(src)
        line["date"] = _when(src.get("date")) if src.get("date") else None
    return lines


def _line_id(src: Any) -> int | None:
    """The id of the line as loaded (SERVJOB_ID / TRANS_ID); anything else is a new line."""
    v = src.get("line_id") if isinstance(src, dict) else None
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None


def _opt_when(value: Any) -> datetime | None:
    return _when(value) if value else None


def _clean_shares(raw: Any) -> list[dict[str, Any]]:
    """Body sheets: [{mech_id, pct: [p1, p2, p3, p4]}]. Per work type the shares may not add up to more than 100 %;
    FINISH_SERVCARDS demands exactly 100 % for every type that has work, but a draft may be incomplete."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise RepairError("Засварчдын хувь: жагсаалт байх ёстой.")
    out: list[dict[str, Any]] = []
    for n, item in enumerate(raw, 1):
        mech = _optional_id(item.get("mech_id") if isinstance(item, dict) else None, "Засварчин")
        pct = item.get("pct") if isinstance(item, dict) else None
        if mech is None or not isinstance(pct, list) or len(pct) != 4:
            raise RepairError(f"Засварчин №{n}: засварчин ба 4 төрлийн хувь шаардлагатай.")
        vals = []
        for v in pct:
            try:
                f = float(v or 0)
            except (TypeError, ValueError) as e:
                raise RepairError(f"Засварчин №{n}: хувь тоо байх ёстой.") from e
            if not 0 <= f <= 100:
                raise RepairError(f"Засварчин №{n}: хувь 0–100 хооронд байх ёстой.")
            vals.append(f)
        out.append({"mech_id": mech, "pct": vals})
    for k in range(4):
        if sum(x["pct"][k] for x in out) > 100.0001:
            raise RepairError("Нэг төрлийн ажлын засварчдын хувийн нийлбэр 100-аас хэтэрсэн.")
    return out


def _when(value: Any) -> datetime:
    try:
        return datetime.fromisoformat(str(value).replace(" ", "T")).replace(tzinfo=None, microsecond=0)
    except ValueError as e:
        raise RepairError("Огнооны хэлбэр буруу байна.") from e


def parse(body: dict[str, Any], kind: int = AGGREGATE) -> dict[str, Any]:
    """Check a request body (the same fields as a repair sheet on the screen) and turn it into what is stored."""
    try:
        vehicle_id = int(body.get("vehicle_id") or 0)
    except (TypeError, ValueError):
        vehicle_id = 0
    if vehicle_id <= 0:
        raise RepairError("Автомашин сонгоно уу (vehicle_id).")
    car = vehicle(vehicle_id)
    if car is None:
        raise RepairError("Автомашин олдсонгүй.")
    if not car["car_id"]:
        raise RepairError("Автомашины марк бүртгэгдээгүй тул карт үүсгэх боломжгүй.")
    customer = cut(body.get("customer") or car["owner"], "customer")
    if not customer:
        raise RepairError("Үйлчлүүлэгчийн нэрийг бөглөнө үү.")
    works, parts = _clean_works(body.get("works")), _clean_parts(body.get("parts"))
    shares = _clean_shares(body.get("shares")) if kind == BODY else []
    if not works and not parts:
        raise RepairError("Ажил эсвэл сэлбэгийн мөр нэмнэ үү.")
    internal = bool(body.get("internal"))
    garage = _number(body, "garage", 0, 1_000_000_000, "Гарааж") if body.get("garage_on") else 0
    odometer = body.get("odometer")
    return {
        "car": car,
        "customer": customer,
        "customer_id": _optional_id(body.get("customer_id"), "Харилцагч"),
        "branch_id": _optional_id(body.get("branch_id"), "Салбар"),
        "phone": cut(body.get("phone") or car["phone"], "phone"),
        "date_in": _when(body["date_in"]) if body.get("date_in") else datetime.now().replace(microsecond=0),
        "vat_on": bool(body.get("vat_on", True)),
        "odometer": int(str(odometer).strip()) if str(odometer or "").strip().isdigit() else None,
        "remark": str(body.get("remark") or "").strip()[: LIMITS["note"]],
        "warranty": bool(body.get("warranty")),
        "settle_later": bool(body.get("settle_later")),
        "internal": internal,
        "expense_acct": str(body.get("expense_acct") or "").strip()[:12] if internal else "",
        "card_no": str(body.get("card_no") or "").strip(),
        "garage": garage,
        "quote_id": _optional_id(body.get("quote_id"), "Үнийн санал"),
        # Named in the request, or settled by card_prices.resolve_list as the desktop does.
        "price_list_explicit": "price_list_id" in body,
        "price_list_id": _optional_id(body.get("price_list_id"), "Үнийн жагсаалт"),
        "works": works,
        "parts": parts,
        "kind": kind,
        "shares": shares,
        "appraiser": str(body.get("appraiser") or "").strip()[:25],
        "appraisal_date": _opt_when(body.get("appraisal_date")),
    }


def _check_branch(c: Any, branch_id: int | None) -> None:
    """Finishing posts the journal with the VAT account of the card's branch (SPRAVC, code 1; no branch = the
    company's own row). A branch without that row would only fail at the very end, so refuse it up front."""
    if branch_id is None:
        return
    c.execute("SELECT COUNT(*) FROM SPRAVC WHERE CODE = 1 AND BRANCH_IDENT = %s", [branch_id])
    if not int(c.fetchone()[0]):
        raise RepairError("Энэ салбарт захиалгат засварын дансны тохиргоо хийгдээгүй тул салбар сонгох боломжгүй.")


CARD_BY_WINDOW = "Хөнгөлөлтийн картыг «Хөнгөлөлтийн карт» цонхоор холбож, цуцална."


def _check_card_no(c: Any, pk: int | None, card_no: str) -> None:
    """A save keeps the card's discount card as it is: it is put on and taken off by card_discount (the desktop's
    F9 window), which also writes its DISCOUNT_TRANS row and the percents. A request naming another card is refused."""
    held = ""
    if pk is not None:
        c.execute(
            "SELECT d.CARDNO FROM SERVCARDS s JOIN DIS_CARD d ON d.DISCOUNT_CARD = s.DISCOUNT_CARD "
            "WHERE s.SERVCARD_ID = %s",
            [pk],
        )
        row = c.fetchone()
        held = (_text(row[0]) or "") if row else ""
    if card_no.strip() != held.strip():
        raise RepairError(CARD_BY_WINDOW)


def _header_values(c: Any, data: dict[str, Any], user: str) -> dict[str, Any]:
    car = data["car"]
    garage = data["garage"]
    _check_branch(c, data["branch_id"])
    return {
        "REQCUST_NAME": data["customer"],
        "REQCUST_IDENT": data["customer_id"],
        "REQCUST_PHONE": data["phone"],
        "CAR_IDENT": car["car_id"],
        "CAROWNER_IDENT": car["id"],
        "CAR_NO": cut(car["plate"], "plate"),
        "KUZOV_NO": cut(car["body_no"], "body_no"),
        "ENGINE_TYPE": cut(car["engine_type"], "engine_type"),
        "VIN_NUMBER": cut(car["vin"], "vin"),
        "CAR_COLOR": cut(car["color"], "color"),
        "ENGINE_NUMBER": cut(car["engine_no"], "engine_no"),
        "CERTIFICATE": cut(car["certificate"], "certificate"),
        "DRIVER_NO": cut(car["driver_no"], "driver_no"),
        "MAKED_DATE": car["maked"],
        "SPECIFICATION": cut(car["spec"], "spec"),
        "MAKE_YEAR": car["year"],
        "ENTRY_DATE": data["date_in"],
        "SPEEDOMETER_REF": data["odometer"],
        "NOTE": data["remark"],
        "SHOCK_WARRANTY": "yes" if data["warranty"] else "no",
        "IS_RECIEVABLE": "yes" if data["settle_later"] else "no",
        "IS_EXPENSE": "yes" if data["internal"] else "no",
        "EXPENSE_ACC": data["expense_acct"] or None,
        "GARAGE_DAY": 1 if garage else None,
        "GARAGE_PRICE": garage or 0.0,  # the column refuses NULL
        "VAT_PERCENT": pricing.VAT_RATE if data["vat_on"] else 0.0,
        "BRANCH_IDENT": data["branch_id"],
        "PRICEVOTE_IDENT": data["quote_id"],
        "PRICE_LIST_IDENT": data["price_list_id"],
        "USECUST_PRICE": 1 if data["price_list_id"] else 0,
        "ESTIMATED_PERSON": data["appraiser"] or None,
        "ESTIMATED_DATE": data["appraisal_date"],
    }


def plan_lines(existing: list[int], incoming: list[int | None]) -> tuple[dict[int, int], list[int]]:
    """How to turn the card's stored lines (their ids) into the incoming ones: {incoming index: id to update} and
    the ids to delete; every other incoming line is inserted. An id the card does not hold, or one already used by
    an earlier line (a copied line), makes a new line."""
    held = set(existing)
    updates: dict[int, int] = {}
    used: set[int] = set()
    for i, line_id in enumerate(incoming):
        if line_id is not None and line_id in held and line_id not in used:
            updates[i] = line_id
            used.add(line_id)
    return updates, [x for x in existing if x not in used]


def _job_values(line: dict[str, Any], db: dict[str, float], body: bool) -> dict[str, Any]:
    return {
        "WORK_IDENT": line["ref"],
        "QUANTITY": db["QUANTITY"],
        "PRICE": db["PRICE"],
        "TOTAL": db["TOTAL"],
        "PRICE_NT": db["PRICE_NT"],
        "TOTAL_NT": db["TOTAL_NT"],
        "DISC_PERCENT": db["DISCOUNT"],
        "CARD_PERCENT": db["CARD_PERCENT"],
        "PROC_N": db["PROC_N"],
        "BASEPRICE": db["BASEPRICE"],
        # Body: the mechanics are paid by share (EMP_WORKPERCENT), not per work, and the desktop starts WTOTAL at
        # the full price (FINISH_SERVCARDS recalculates it).
        "EMP_IDENT": None if body else line["mech_id"],
        "WTOTAL": db["PRICE_NT"] if body else 0.0,
        "STARTDATE": line["started_on"],
        "ENDDATE": line["done_on"],
        "DUEDATE": line["due"],
    }


def _trans_values(c: Any, line: dict[str, Any], db: dict[str, float]) -> dict[str, Any]:
    item = _item(c, line["ref"])
    return {
        "ITEM_IDENT": line["ref"],
        "QUANTITY": db["QUANTITY"],
        "PRICE": db["PRICE"],
        "TOTAL": db["TOTAL"],
        "PRICE_NT": db["PRICE_NT"],
        "TOTAL_NT": db["TOTAL_NT"],
        "PROC_N": db["PROC_N"],
        "DISCOUNT": db["DISCOUNT"],
        "CARD_PERCENT": db["CARD_PERCENT"],
        # SERV_TRANS keeps the VAT of ONE unit (card 19315: quantity 4, 1075.14 = 10751.44 x 10 %)
        "VAT_AMOUNT": round(db["PRICE"] * db["PROC_N"] / 100, 6),
        "PRICE2": db["PRICE_NT"],
        "CRACC_NUM": item["income"],  # the item's income account (checked: all 270 existing rows)
        "DESCRIPTION": item["name"][: LIMITS["desc"]],
        "BARCODE_IDENT": item["barcode_id"],
        "TAXTYPE": 1 if db["PROC_N"] else None,  # 1 on every line the desktop wrote with VAT
    }


def _update(c: Any, table: str, key: str, line_id: int, values: dict[str, Any]) -> None:
    sets = ", ".join(f"{col} = %s" for col in values)
    c.execute(f"UPDATE {table} SET {sets} WHERE {key} = %s", [*values.values(), line_id])  # noqa: S608 - constants


def _ids(c: Any, table: str, key: str, pk: int) -> list[int]:
    c.execute(f"SELECT {key} FROM {table} WHERE SERVCARD_IDENT = %s ORDER BY {key}", [pk])  # noqa: S608 - constants
    return [int(r[0]) for r in c.fetchall()]


def _write_lines(c: Any, pk: int, data: dict[str, Any]) -> None:
    """Bring the card's lines to `data`, changing the stored ones in place (the desktop edits its grids' rows): a
    line sent back with its id is updated, a new one inserted, one no longer sent deleted. So a part keeps its
    TRANS_ID and its TRANSAC row, which SERV_TRANS_BU0 updates, instead of being marked deleted ('D') and written
    anew. Then the mechanics' rows: EMP_WORKS (aggregate) or EMP_WORKPERCENT (body)."""
    now = datetime.now().replace(microsecond=0)
    body = data["kind"] == BODY
    for line in data["works"]:
        if not body and line["mech_id"]:
            _employee(c, line["mech_id"])
    for share in data["shares"]:
        _employee(c, share["mech_id"])

    updates, gone = plan_lines(_ids(c, "SERVJOBS", "SERVJOB_ID", pk), [w["line_id"] for w in data["works"]])
    for job_id in gone:  # SERVJOBS_BD0 removes the work's EMP_WORKS rows; they are rebuilt below
        c.execute("DELETE FROM SERVJOBS WHERE SERVJOB_ID = %s", [job_id])
    for i, line in enumerate(data["works"]):
        values = _job_values(line, pricing.line_to_db(line, data["vat_on"]), body)
        if i in updates:
            _update(c, "SERVJOBS", "SERVJOB_ID", updates[i], values)
        else:
            values |= {
                "SERVJOB_ID": _next_id(c, "GEN_SERVJOBS_ID"),
                "SERVCARD_IDENT": pk,
                "IS_OTHER": "no",
                "IS_PEOPLETIME": 0,
                "CITYTAX": 0.0,
            }
            _insert(c, "SERVJOBS", values)

    stored_parts = _part_keys(c, pk)
    updates, gone = plan_lines(list(stored_parts), [p["line_id"] for p in data["parts"]])
    for trans_id in gone:  # SERV_TRANS_BD0 marks its TRANSAC rows deleted ('D'), as the desktop's delete does
        c.execute("DELETE FROM SERV_TRANS WHERE TRANS_ID = %s", [trans_id])
    posted: list[int] = []  # part lines the desktop would post: new ones and changed ones
    for i, line in enumerate(data["parts"]):
        values = _trans_values(c, line, pricing.line_to_db(line, data["vat_on"]))
        if i in updates:
            if line["date"]:
                values["TRANSDATE"] = line["date"]  # otherwise the line keeps its date
            if part_key(values) != stored_parts[updates[i]]:
                posted.append(updates[i])
            _update(c, "SERV_TRANS", "TRANS_ID", updates[i], values)
        else:
            values |= {
                "TRANS_ID": _next_id(c, "GEN_SERV_TRANS_ID"),
                "SERVCARD_IDENT": pk,
                "TRANSDATE": line["date"] or now,
                "WHOLE_PRICE": 0.0,
                # Not a stock figure: SERV_TRANS_BI copies it to TRANSAC.KG_QTY. The desktop never sets it (271 of
                # the 274 rows hold 0; the 3 others came from the browser's stock figure, which this replaces).
                "BAL_QTY": 0.0,
                "CITYTAX": 0.0,
            }
            if line.get("price_list_id"):  # priced from the customer's list (card_prices.apply)
                values["DETAILORDER_IDENT"] = line["price_list_id"]
            _insert(c, "SERV_TRANS", values)
            posted.append(values["TRANS_ID"])

    if body:
        _write_shares(c, pk, data["shares"])
    else:
        # Promotional works, before the mechanics' rows are rebuilt (RefreshItemBonusesLink ends with
        # UpdateCurrentEmpWork). A deleted part refreshes them all (qryServTransAfterDelete).
        if gone:
            promo_works.refresh(c, pk)
        elif posted:
            promo_works.after_post(c, pk, posted)
        _write_emp_works(c, pk, data["date_in"])


PART_KEY = ("ITEM_IDENT", "QUANTITY", "PRICE_NT", "DISCOUNT", "CARD_PERCENT", "PROC_N")


def part_key(values: dict[str, Any] | tuple[Any, ...]) -> tuple[Any, ...]:
    """What makes a part line changed for the promotions: its item, quantity, price and percents."""
    raw = [values[k] for k in PART_KEY] if isinstance(values, dict) else list(values)
    return (int(raw[0]), *(round(float(v or 0), 4) for v in raw[1:]))


def _part_keys(c: Any, pk: int) -> dict[int, tuple[Any, ...]]:
    """The card's part lines as stored, by TRANS_ID (in id order), keyed as part_key."""
    c.execute(
        f"SELECT TRANS_ID, {', '.join(PART_KEY)} FROM SERV_TRANS WHERE SERVCARD_IDENT = %s ORDER BY TRANS_ID",  # noqa: S608
        [pk],
    )
    return {int(r[0]): part_key(tuple(r[1:])) for r in c.fetchall()}


def emp_work_rows(groups: list[tuple[Any, ...]]) -> dict[tuple[int, int], dict[str, float]]:
    """The EMP_WORKS values per (work, mechanic) from the card's works grouped as the desktop's qryServJobList groups
    them (work, mechanic, VAT rate, discount, card %, price, base price, price with VAT -> summed quantity, total,
    total with VAT). The desktop then finds the row by work and mechanic only, so two groups of one work and mechanic
    (the same work twice at different prices) overwrite each other there and the card can no longer be finished
    (EMPJOB_NOT_EQUAL: CALC_SERVCARDREP compares the sums of TOTAL_NT); here they are added up instead."""
    out: dict[tuple[int, int], dict[str, float]] = {}
    for work, emp, rate, disc, card, price, base, price_nt, qty, total, total_nt in groups:
        key = (int(work), int(emp))
        q, t, tn = float(qty or 0), float(total or 0), float(total_nt or 0)
        before = out.get(key)
        if before is not None:
            q, t, tn = q + before["QUANTITY"], t + before["TOTAL"], tn + before["TOTAL_NT"]
        out[key] = {
            "QUANTITY": q,
            "DISC_PERCENT": float(disc or 0) + float(card or 0),
            "PRICE": float(price or 0),
            "PROC_N": float(rate or 0),
            "TOTAL": t,
            "PRICE_NT": float(price_nt or 0),
            "TOTAL_NT": tn,
            "BASEPRICE": float(base or 0),
        }
    return out


def _write_emp_works(c: Any, pk: int, entry_date: datetime) -> None:
    """The mechanics' pay rows of an aggregate card, as the desktop's UpdateCurrentEmpWork (order_aggreg.pas:2263):
    rows whose work and mechanic no card line has any more go (qryEmpWorksClear), the others are updated in place,
    new ones added (SALTYPE 1, qryEmpWorksNewRecord); MYEAR / MMONTH from the card's entry date
    (qryEmpWorksBeforePost). FINISH_SERVCARDS later sets the month, day and half-month of the exit."""
    c.execute(
        "SELECT WORK_IDENT, EMP_IDENT, PROC_N, DISC_PERCENT, CARD_PERCENT, PRICE, BASEPRICE, PRICE_NT, "
        "SUM(QUANTITY), SUM(TOTAL), SUM(TOTAL_NT) FROM SERVJOBS WHERE SERVCARD_IDENT = %s AND EMP_IDENT IS NOT NULL "
        "GROUP BY WORK_IDENT, EMP_IDENT, PROC_N, DISC_PERCENT, CARD_PERCENT, PRICE, BASEPRICE, PRICE_NT "
        "HAVING SUM(QUANTITY) > 0.001",
        [pk],
    )
    rows = emp_work_rows(c.fetchall())
    if not rows:
        return  # the desktop clears only when the card has such works
    c.execute(
        "DELETE FROM EMP_WORKS WHERE SERVCARD_IDENT = %s AND NOT EXISTS (SELECT j.SERVJOB_ID FROM SERVJOBS j "
        "WHERE j.SERVCARD_IDENT = EMP_WORKS.SERVCARD_IDENT AND j.WORK_IDENT = EMP_WORKS.WORK_IDENT "
        "AND j.QUANTITY > 0 AND (j.EMP_IDENT = EMP_WORKS.EMP_IDENT OR j.EMP_IDENT IS NULL))",
        [pk],
    )
    c.execute(
        "SELECT EMPWORK_ID, WORK_IDENT, EMP_IDENT FROM EMP_WORKS WHERE SERVCARD_IDENT = %s ORDER BY EMPWORK_ID", [pk]
    )
    found: dict[tuple[int, int], int] = {}
    for emp_work, work, emp in c.fetchall():
        if work is not None and emp is not None:
            found.setdefault((int(work), int(emp)), int(emp_work))
    month = {"MYEAR": entry_date.year, "MMONTH": entry_date.month}
    for (work, emp), values in rows.items():
        if (work, emp) in found:
            _update(c, "EMP_WORKS", "EMPWORK_ID", found[(work, emp)], values | month)
        else:
            new = {"SERVCARD_IDENT": pk, "WORK_IDENT": work, "EMP_IDENT": emp, "SALTYPE": 1}
            _insert(c, "EMP_WORKS", values | month | new)


def _write_shares(c: Any, pk: int, shares: list[dict[str, Any]]) -> None:
    """Body cards: each mechanic's share per work type (EMP_WORKPERCENT), one row per mechanic, changed in place."""
    c.execute("SELECT EMP_IDENT FROM EMP_WORKPERCENT WHERE SERVCARD_IDENT = %s", [pk])
    held = {int(r[0]) for r in c.fetchall()}
    wanted = {share["mech_id"]: share["pct"] for share in shares}  # a mechanic twice: the last row counts
    for emp in held - wanted.keys():
        c.execute("DELETE FROM EMP_WORKPERCENT WHERE SERVCARD_IDENT = %s AND EMP_IDENT = %s", [pk, emp])
    for emp, (w1, w2, w3, w4) in wanted.items():
        values = {"WPERCENT1": w1, "WPERCENT2": w2, "WPERCENT3": w3, "WPERCENT4": w4}
        if emp in held:
            c.execute(
                "UPDATE EMP_WORKPERCENT SET WPERCENT1 = %s, WPERCENT2 = %s, WPERCENT3 = %s, WPERCENT4 = %s "
                "WHERE SERVCARD_IDENT = %s AND EMP_IDENT = %s",
                [w1, w2, w3, w4, pk, emp],
            )
        else:
            _insert(c, "EMP_WORKPERCENT", values | {"SERVCARD_IDENT": pk, "EMP_IDENT": emp})


def registered_by(pk: int, kind: int = AGGREGATE) -> tuple[bool, str | None]:
    """(the card exists, its REG_USER): whose card it is, for the edit rights (rights.can_edit_card)."""
    with connection.cursor() as c:
        c.execute("SELECT REG_USER FROM SERVCARDS WHERE SERVCARD_ID = %s AND SERVCARD_TYPE = %s", [pk, kind])
        row = c.fetchone()
    return (False, None) if row is None else (True, _text(row[0]))


def payment_user(pk: int, journal_id: int) -> tuple[bool, str | None]:
    """(the card's payment exists, the USER_NAME that wrote it), for rights.can_change_payment."""
    with connection.cursor() as c:
        c.execute(
            "SELECT USER_NAME FROM JOURNAL WHERE JOURNAL_ID = %s AND SERVCARD_IDENT = %s AND JOURNALCODE = 'GEN'",
            [journal_id, pk],
        )
        row = c.fetchone()
    return (False, None) if row is None else (True, _text(row[0]))


def _status(c: Any, pk: int, kind: int = AGGREGATE) -> int | None:
    c.execute(
        "SELECT COALESCE(SERV_STATUS, 0) FROM SERVCARDS WHERE SERVCARD_ID = %s AND SERVCARD_TYPE = %s", [pk, kind]
    )
    row = c.fetchone()
    return None if row is None else int(row[0])


GARAGE_RIGHT = "Гараашийн хоног, үнийг өөрчлөх эрх танд байхгүй байна."
EXPENSE_RIGHT = "Дотоод зардлын дансыг өөрчлөх эрх танд байхгүй байна."


def default_expense_account(kind: int) -> str:
    """INFO.<SHOP>_EXPACC: the account the desktop puts on a new internal-expense card (order_aggreg.pas:1736,
    order_kuzov.pas:1648)."""
    prefix = "KUZOV" if kind == BODY else "AGGREG"
    with connection.cursor() as c:
        c.execute(f"SELECT {prefix}_EXPACC FROM INFO")  # noqa: S608 - constant column name
        row = c.fetchone()
    return (_text(row[0]) or "").strip() if row else ""


def header_refusal(
    data: dict[str, Any], stored: dict[str, Any] | None, perms: dict[str, Any], default_expense: str
) -> str | None:
    """Why this user may not save these header values, or None. The desktop disables the controls a user has no
    right to, so they keep what the card holds (a new card: what the desktop puts there); a request that changes
    them is refused. An internal card sent without its account gets the one it would keep.

    `stored` is the card as it is (repairs.load), None for a new card; `perms` is rights.permissions(...).
    """
    shop = "body" if data["kind"] == BODY else "aggregate"
    garage_was = float(stored["garage"]) if stored and stored["garage_on"] else 0.0
    if not perms[shop]["garage"] and float(data["garage"]) != garage_was:
        return GARAGE_RIGHT
    if data["internal"] and not perms["expense_account"]:
        account_was = (stored.get("expense_acct") or "").strip() if stored else default_expense
        if not data["expense_acct"]:
            data["expense_acct"] = account_was
        if data["expense_acct"] != account_was:
            return EXPENSE_RIGHT
    return None


def _claim_doc_no(c: Any, kind: int) -> str:
    """The number the desktop program would give the next card: the shop's segment + INFO.<SHOP>_LASTNUMBER + 1
    (225218 = "22" + 5218). Nothing in the database bumps LASTNUMBER, the desktop client does, so we do it too
    (same transaction as the card): otherwise its next card would repeat ours."""
    prefix = "KUZOV" if kind == BODY else "AGGREG"
    c.execute(f"SELECT {prefix}_SEGMENT, {prefix}_LASTNUMBER FROM INFO")  # noqa: S608 - constant column names
    segment, last = c.fetchone()
    segment = (segment or "").strip()
    number = int(last or 0) + 1
    # Never reuse a number a card already has (INFO can lag behind cards made before it was kept up to date).
    c.execute("SELECT DOC_NO FROM SERVCARDS WHERE SERVCARD_TYPE = %s", [kind])
    taken = {n.strip() for (n,) in c.fetchall() if n}
    while f"{segment}{number}" in taken:
        number += 1
    c.execute(f"UPDATE INFO SET {prefix}_LASTNUMBER = %s", [number])  # noqa: S608 - constant column name
    return cut(f"{segment}{number}", "doc_no")


def _settle_prices(c: Any, pk: int | None, data: dict[str, Any]) -> None:
    """The card's price list (card_prices.resolve_list), then the starting prices of its new lines
    (card_prices.apply). Call before the line checks, which accept those prices."""
    stored = stored_customer = None
    has_lines = False
    if pk is not None:
        c.execute("SELECT PRICE_LIST_IDENT, REQCUST_IDENT FROM SERVCARDS WHERE SERVCARD_ID = %s", [pk])
        stored, stored_customer = c.fetchone() or (None, None)
        c.execute(
            "SELECT (SELECT COUNT(*) FROM SERVJOBS WHERE SERVCARD_IDENT = %s) + "
            "(SELECT COUNT(*) FROM SERV_TRANS WHERE SERVCARD_IDENT = %s) FROM RDB$DATABASE",
            [pk, pk],
        )
        has_lines = int(c.fetchone()[0] or 0) > 0
    lists = card_prices.price_lists(c, data["customer_id"], data["date_in"])
    try:
        data["price_list_id"] = card_prices.resolve_list(
            lists,
            data["price_list_id"],
            data["price_list_explicit"],
            stored,
            data["customer_id"] != stored_customer,
            has_lines,
            pk is None,
        )
    except ValueError as e:
        raise RepairError(str(e)) from None
    card_prices.apply(c, data, datetime.now().replace(microsecond=0))


def create(data: dict[str, Any], user: str) -> int:
    """Insert a not-started card with its lines (call inside a transaction), numbered like the desktop program."""
    with connection.cursor() as c:
        _check_card_no(c, None, data["card_no"])
        _settle_prices(c, None, data)
        stock = line_checks.check_card(c, None, data, user)
        doc_no = _claim_doc_no(c, data["kind"])
        pk = _next_id(c, "GEN_SERVCARDS_ID")
        values = {
            "SERVCARD_ID": pk,
            "DOC_NO": doc_no,
            "SERVCARD_TYPE": data["kind"],
            "SERV_STATUS": NOT_STARTED,
            "REG_USER": cut(user, "user"),
            # the zeros and flags the desktop program writes on a new card
            "DISCOUNT_PERCENT": 0.0,
            "DISCOUNT_TOTAL": 0.0,
            "DISC_PERCENT": 0.0,
            "CARD_AMT": 0.0,
            "CASH_AMT": 0.0,
            "IS_PTIME": "no",
            "USECUST_PRICE": 0,
        } | _header_values(c, data, user)
        _insert(c, "SERVCARDS", values)
        _write_lines(c, pk, data)
        line_checks.check_stock_written(c, pk, stock)
    return pk


def replace(pk: int, data: dict[str, Any], user: str) -> bool:
    """Rewrite a card: the header, and the lines in place (_write_lines). False when there is no such card; refused
    once it is finished."""
    kind = data["kind"]
    with connection.cursor() as c:
        status = _status(c, pk, kind)
        if status is None:
            return False
        if status == FINISHED:
            raise RepairLocked(DB_MESSAGES["SERVCARD_CANNOTEDIT"])
        _check_card_no(c, pk, data["card_no"])
        _settle_prices(c, pk, data)
        stock = line_checks.check_card(c, pk, data, user)  # against the lines as they are now, before the change
        header = _header_values(c, data, user)
        sets = ", ".join(f"{col} = %s" for col in header)
        c.execute(f"UPDATE SERVCARDS SET {sets} WHERE SERVCARD_ID = %s", [*header.values(), pk])  # noqa: S608 - constants
        _write_lines(c, pk, data)
        line_checks.check_stock_written(c, pk, stock)
    return True


def delete(pk: int, kind: int = AGGREGATE) -> bool:
    """Delete a card (the database removes its lines and refuses once a journal exists, see DB_MESSAGES)."""
    with connection.cursor() as c:
        status = _status(c, pk, kind)
        if status is None:
            return False
        if status == FINISHED:
            raise RepairLocked("Дууссан картыг устгах боломжгүй.")
        c.execute("SELECT COUNT(*) FROM JOURNAL WHERE SERVCARD_IDENT = %s", [pk])
        if int(c.fetchone()[0]):
            raise RepairLocked("Төлбөр бүртгэгдсэн тул устгах боломжгүй. Эхлээд төлбөрийг устгана уу.")
        c.execute("DELETE FROM EMP_WORKPERCENT WHERE SERVCARD_IDENT = %s", [pk])
        c.execute("DELETE FROM EMP_WORKS WHERE SERVCARD_IDENT = %s", [pk])
        c.execute("DELETE FROM SERV_TRANS WHERE SERVCARD_IDENT = %s", [pk])
        c.execute("DELETE FROM SERVJOBS WHERE SERVCARD_IDENT = %s", [pk])
        c.execute("DELETE FROM SERVCARDS WHERE SERVCARD_ID = %s", [pk])
    return True


def start(pk: int, kind: int = AGGREGATE) -> bool:
    """Mark a not-started card as started now."""
    with connection.cursor() as c:
        status = _status(c, pk, kind)
        if status is None:
            return False
        if status != NOT_STARTED:
            raise RepairError("Карт аль хэдийн эхэлсэн эсвэл дууссан байна.")
        c.execute(
            "UPDATE SERVCARDS SET STARTED_DATE = %s, SERV_STATUS = %s WHERE SERVCARD_ID = %s",
            [datetime.now().replace(microsecond=0), STARTED, pk],
        )
    return True


def finish(pk: int, when: datetime | None = None, kind: int = AGGREGATE) -> bool:
    """Finish a card: set the exit date, then let FINISH_SERVCARDS do the checks and the status change."""
    with connection.cursor() as c:
        status = _status(c, pk, kind)
        if status is None:
            return False
        if status == FINISHED:
            raise RepairError("Карт аль хэдийн дууссан байна.")
        exit_at = (when or datetime.now()).replace(microsecond=0)
        c.execute(
            "UPDATE SERVCARDS SET EXIT_DATE = %s, STARTED_DATE = COALESCE(STARTED_DATE, ENTRY_DATE) "
            "WHERE SERVCARD_ID = %s",
            [exit_at, pk],
        )
        c.execute("EXECUTE PROCEDURE FINISH_SERVCARDS(%s)", [pk])
    return True


EBARIMT_ISSUED = "Засварын хуудасны <иБаримт> хэвлэж гаргасан тул БУЦААХ БОЛОМЖГҮЙ"
CHECKED_CARD = "Засварын хуудас хянагдсан тул буцаах боломжгүй."
NOT_FINISHED = "Карт дуусаагүй байна."


def undo_refusal(status: int, checked: int | None, posapi_success: str | None, bill_id: str | None) -> str | None:
    """Why a card cannot be reopened, or None (order_aggreg.pas:4441-4487 btnUndoClick, order_kuzov.pas:3988):
    only a finished card (the button shows only then), not one marked CHECKED, and not one with an e-barimt. The
    desktop first returns the e-barimt through the POS API (with UsePosApi3) and refuses when it cannot; the web has
    no POS API, so a card with an e-barimt (POSAPI_SUCCESS = 'yes' or a BILLID) is always refused."""
    if status != FINISHED:
        return NOT_FINISHED
    if checked:
        return CHECKED_CARD
    if (posapi_success or "").strip().lower() == "yes" or (bill_id or "").strip():
        return EBARIMT_ISSUED
    return None


def refresh_promotions(pk: int) -> bool:
    """The aggregate card's «Урамшуулал» button (btnRefreshBonusesClick, order_aggreg.pas:3597): recount its
    promotional works from its stock rows (promo_works.refresh), then the mechanics' rows. False when there is no
    such card; refused once it is finished, when the desktop's work grid no longer edits."""
    with connection.cursor() as c:
        status = _status(c, pk, AGGREGATE)
        if status is None:
            return False
        if status == FINISHED:
            raise RepairLocked(DB_MESSAGES["SERVCARD_CANNOTEDIT"])
        promo_works.refresh(c, pk)
        c.execute("SELECT ENTRY_DATE FROM SERVCARDS WHERE SERVCARD_ID = %s", [pk])
        _write_emp_works(c, pk, c.fetchone()[0])
    return True


def undo(pk: int, kind: int = AGGREGATE) -> bool:
    """ "Буцаах": reopen a finished card with the desktop's own statement (qryServCardUndo). The SERVCARDS_AU0 trigger
    then removes the card's journal rows ('SRV') that finishing posted; the exit date stays, as on the desktop."""
    with connection.cursor() as c:
        c.execute(
            "SELECT COALESCE(SERV_STATUS, 0), CHECKED, POSAPI_SUCCESS, BILLID FROM SERVCARDS "
            "WHERE SERVCARD_ID = %s AND SERVCARD_TYPE = %s",
            [pk, kind],
        )
        row = c.fetchone()
        if row is None:
            return False
        reason = undo_refusal(int(row[0]), row[1], _text(row[2]), _text(row[3]))
        if reason == NOT_FINISHED:
            raise RepairError(reason)
        if reason:
            raise RepairLocked(reason)
        c.execute("UPDATE SERVCARDS SET SERV_STATUS = 1 WHERE SERVCARD_ID = %s", [pk])
    return True


def payment_lines(body: dict[str, Any]) -> list[dict[str, Any]]:
    """The payments of one request. The desktop's "Мөнгөн орлого бүртгэх" splits one income over several payment
    methods (a grid with an amount per method), so a request is either one payment `{amount, bank_id}` or
    `{"lines": [{amount, bank_id}, ...]}`. Lines with no amount are the grid's empty rows and are skipped."""
    lines = body.get("lines")
    if lines is None:
        return [body]
    if not isinstance(lines, list):
        raise RepairError("Төлбөрийн мөрүүд (lines) жагсаалт байх ёстой.")
    kept: list[dict[str, Any]] = []
    for line in lines:
        if not isinstance(line, dict):
            raise RepairError("Төлбөрийн мөр буруу байна.")
        try:
            amount = float(str(line.get("amount") or 0))
        except ValueError as e:
            raise RepairError("Төлбөрийн дүн тоо байх ёстой.") from e
        if amount:
            kept.append(line)
    if not kept:
        raise RepairError("Төлөх дүнгээ оруулна уу.")
    return kept


def pay(pk: int, body: dict[str, Any], user: str, kind: int = AGGREGATE) -> int:
    """Record a payment as the desktop program does (FinTrns_Srv.pas btnPostClick): one JOURNAL row 'GEN', the
    accounts and customers picked by pay_accounts."""
    amount = _number(body, "amount", 0.01, 1_000_000_000, "Төлбөрийн дүн")
    try:
        bank_id = int(str(body.get("bank_id")))
    except ValueError as e:
        raise RepairError("Төлбөрийн төрөл (bank_id) сонгоно уу.") from e
    with connection.cursor() as c:
        status = _status(c, pk, kind)
        if status is None:
            raise RepairError("Карт олдсонгүй.")
        if status == FINISHED:
            raise RepairLocked(DB_MESSAGES["SERVCARD_CANNOTDELETE"])
        setup = pay_accounts.load(c, user, kind)
        debit = pay_accounts.method(setup, bank_id)
        c.execute("SELECT DOC_NO, REQCUST_IDENT FROM SERVCARDS WHERE SERVCARD_ID = %s", [pk])
        doc_no, card_customer = c.fetchone()
        credit_account, credit_customer = pay_accounts.credit(setup, card_customer)
        due = balance(pk)["due"]
        if amount > due + 0.01:
            raise RepairError(f"Төлбөр үлдэгдлээс ({due:,.2f}) их байна.")
        jid = _next_id(c, "GEN_JOURNALID")
        _insert(
            c,
            "JOURNAL",
            {
                "JOURNAL_ID": jid,
                "JNUMBER": cut((doc_no or "").strip(), "doc_no"),
                "JDATE": datetime.now().replace(microsecond=0),
                "DBACC_NUM": debit.account,
                "CRACC_NUM": credit_account,
                "DBCUST_IDENT": debit.customer,
                "CRCUST_IDENT": credit_customer,
                "JAMOUNT": amount,
                "JRATE": 0,
                "JTYPE": 1,
                "JOURNALCODE": "GEN",
                "SERVCARD_IDENT": pk,
                "USER_NAME": (user or "")[: LIMITS["journal_user"]].upper(),
                "BANK_IDENT": bank_id,
            },
        )
    return jid


def remove_payment(pk: int, journal_id: int, kind: int = AGGREGATE) -> bool:
    with connection.cursor() as c:
        c.execute(
            "SELECT COUNT(*) FROM JOURNAL WHERE JOURNAL_ID = %s AND SERVCARD_IDENT = %s AND JOURNALCODE = 'GEN'",
            [journal_id, pk],
        )
        if not int(c.fetchone()[0]):
            return False
        status = _status(c, pk, kind)
        if status == FINISHED:
            raise RepairLocked(DB_MESSAGES["SERVCARD_CANNOTDELETE"])
        c.execute("DELETE FROM JOURNAL WHERE JOURNAL_ID = %s", [journal_id])
    return True


def pay_methods(user: str) -> list[dict[str, Any]]:
    """The payment methods this user may take money with (the payment dialog's rows), each with the account it
    debits; raises pay_accounts.AccountError when the user's cash account is missing."""
    with connection.cursor() as c:
        setup = pay_accounts.load(c, user)
    return [{"id": m.id, "name": m.name, "account": m.account} for m in pay_accounts.methods(setup)]


def banks() -> list[dict[str, Any]]:
    """BANKS rows that have an account (the settings page's list of payment methods)."""
    with connection.cursor() as c:
        c.execute("SELECT BANK_ID, DESCRIPTION, RECACC FROM BANKS WHERE RECACC IS NOT NULL ORDER BY BANK_ID")
        return [
            {"id": i, "name": _text(n) or "", "account": _text(a) or ""}
            for i, n, a in c.fetchall()
            if (a or "").strip()
        ]
