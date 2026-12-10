"""Teller documents as the desktop keeps them (Source_Teller).

- Теллерийн талон (find_parts.pas): PARTS_RECIEPT rows; a header has MASTER_ID NULL, its lines carry the header's
  id in MASTER_ID. A part goes onto a talon as the shop's stock item (INFO.STORE_ACC), quantity 0, at today's price
  (GET_ITEMPRICE); the quantity is then typed in and TOTAL = QUANTITY * PRICE. The number is the teller's next one.
- Асуулга (parts_order.pas): PARTS_QUEST with its QUEST_DETAIL lines; numbered over all quests. A new line's VAT
  percent is SPRAVC.PROCENT of code 1.
- Асуусан сэлбэг (quest_lst.pas): the quests with their lines and make, by date.
- Тайлан (TellerReport.pas): CALC_TELLERRECIEPT, each talon's total against the sales made from it.

Without the teller manager right (tm) a user sees only the talons and quests they entered (USERNAME).
"""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import connection

from autoservice.teller_catalog import NotFound, TellerError, next_id, ref_id, text
from autoservice.views import clean


def _rows(c: Any) -> list[dict[str, Any]]:
    names = [d[0].strip().lower() for d in c.description]
    return [{k: clean(v) for k, v in zip(names, row, strict=True)} for row in c.fetchall()]


def number(value: Any, label: str, places: int = 2) -> Decimal:
    try:
        n = Decimal(str(value if value not in (None, "") else 0).replace(" ", "").replace(",", ""))
    except InvalidOperation:
        raise TellerError(f"{label}: тоо оруулна уу.") from None
    if not n.is_finite():
        raise TellerError(f"{label}: тоо оруулна уу.")
    return n.quantize(Decimal(1).scaleb(-places))


def when(value: Any, label: str = "Огноо", default_now: bool = False) -> datetime | None:
    if value in (None, ""):
        return datetime.now().replace(microsecond=0) if default_now else None
    s = str(value).strip().replace(" ", "T")
    try:
        return datetime.fromisoformat(s).replace(tzinfo=None, microsecond=0)
    except ValueError:
        raise TellerError(f"{label} буруу байна (YYYY-MM-DD).") from None


def day_range(f: dict[str, str]) -> tuple[list[str], list[Any]]:
    """The windows' Эхлэх / Дуусах огноо: from the start day, up to the end day (exclusive, as the desktop)."""
    where: list[str] = []
    params: list[Any] = []
    for key, op in (("from", ">="), ("to", "<")):
        if f.get(key):
            try:
                d = date.fromisoformat(f[key][:10])
            except ValueError:
                raise TellerError("Огноо буруу байна (YYYY-MM-DD).") from None
            where.append(op)
            params.append(datetime.combine(d, datetime.min.time()))
    return where, params


def teller_code(username: str) -> str:
    """dm1.FCode: LowerCase(SECURITY.USER_CODE) of the signed-in user."""
    with connection.cursor() as c:
        c.execute("SELECT USER_CODE FROM SECURITY WHERE UPPER(USER_NAME) = UPPER(%s)", [username])
        row = c.fetchone()
    return str(clean(row[0]) or "").lower() if row else ""


def _own(alias: str, username: str, manager: bool) -> tuple[str, list[Any]]:
    if manager:
        return "", []
    return f" AND UPPER({alias}USERNAME) = UPPER(%s)", [username]


# ---------- Талон ----------

TALON_SELECT = (
    "SELECT r.RECIEPT_ID AS id, r.RECIEPTNO AS reciept_no, r.TELLER AS teller, r.RDATE AS rdate,"
    " r.CUST_NAME AS cust_name, r.CUST_IDENT AS cust_id, c.DESCRIPTION AS customer, r.USERNAME AS username,"
    " (SELECT COALESCE(SUM(l.TOTAL), 0) FROM PARTS_RECIEPT l WHERE l.MASTER_ID = r.RECIEPT_ID) AS total"
    " FROM PARTS_RECIEPT r LEFT JOIN CUSTOMER c ON c.CUST_ID = r.CUST_IDENT WHERE r.MASTER_ID IS NULL"
)


def talons(username: str, manager: bool) -> list[dict[str, Any]]:
    """find_parts.pas qryRcpMaster: the headers, in id order."""
    own, params = _own("r.", username, manager)
    with connection.cursor() as c:
        c.execute(TALON_SELECT + own + " ORDER BY r.RECIEPT_ID", params)
        return _rows(c)


def talon(pk: int, username: str, manager: bool) -> dict[str, Any]:
    own, params = _own("r.", username, manager)
    with connection.cursor() as c:
        c.execute(TALON_SELECT + " AND r.RECIEPT_ID = %s" + own, [pk, *params])
        rows = _rows(c)
        if not rows:
            raise NotFound
        head = rows[0]
        # qryRcpDetail and its calculated DESCRIPTION / ItemClass (find_parts.pas:953)
        c.execute(
            "SELECT l.RECIEPT_ID AS id, l.ITEM_IDENT AS item_id, it.DESCRIPTION AS name, ic.NAME AS class_name,"
            " l.QUANTITY AS quantity, l.PRICE AS price, l.TOTAL AS total FROM PARTS_RECIEPT l"
            " LEFT JOIN ITEM it ON it.ITEM_ID = l.ITEM_IDENT LEFT JOIN ITEMNAMES i ON i.ITEMNAME_ID = it.ITEMNAME_IDENT"
            " LEFT JOIN ITEMCLASS ic ON ic.ITEMCLASS_ID = i.ITEMCLASS WHERE l.MASTER_ID = %s ORDER BY l.RECIEPT_ID",
            [pk],
        )
        head["lines"] = _rows(c)
    return head


def parse_talon(body: dict[str, Any]) -> dict[str, Any]:
    cust_name = text(body, "cust_name", "Худалдан авагч", 30)
    cust = ref_id(body.get("cust_id"), "Харилцагч")
    if not cust_name and not cust:
        raise TellerError("Харилцагчийн мэдээллийг сонгоно уу")
    values: dict[str, Any] = {"CUST_NAME": cust_name or None, "CUST_IDENT": cust}
    if body.get("rdate"):
        values["RDATE"] = when(body["rdate"])
    if body.get("reciept_no") not in (None, ""):
        try:
            values["RECIEPTNO"] = int(body["reciept_no"])
        except (TypeError, ValueError):
            raise TellerError("Дугаар буруу байна.") from None
    return values


def create_talon(values: dict[str, Any], username: str, code: str) -> int:
    """NewRecord / AfterInsert / BeforePost: now, the user's teller code, their next number, a new id."""
    with connection.cursor() as c:
        pk = next_id(c, "GEN_PARTS_RECIEPT_ID")  # GETNEWRECIEPTID
        if "RECIEPTNO" not in values:
            c.execute("SELECT MAX(RECIEPTNO) FROM PARTS_RECIEPT WHERE TELLER = %s", [code])
            values["RECIEPTNO"] = int(c.fetchone()[0] or 0) + 1
        values.setdefault("RDATE", datetime.now().replace(microsecond=0))
        row = {"RECIEPT_ID": pk, "TELLER": code, "USERNAME": username[:20], **values}
        c.execute(
            f"INSERT INTO PARTS_RECIEPT ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",  # noqa: S608
            list(row.values()),
        )
    return pk


def _check_head(c: Any, pk: int, username: str, manager: bool) -> None:
    own, params = _own("", username, manager)
    c.execute("SELECT 1 FROM PARTS_RECIEPT WHERE RECIEPT_ID = %s AND MASTER_ID IS NULL" + own, [pk, *params])  # noqa: S608 - constants + bind parameters
    if not c.fetchone():
        raise NotFound


def update_talon(pk: int, values: dict[str, Any], username: str, manager: bool) -> None:
    with connection.cursor() as c:
        _check_head(c, pk, username, manager)
        sets = ", ".join(f"{k} = %s" for k in values)
        c.execute(f"UPDATE PARTS_RECIEPT SET {sets} WHERE RECIEPT_ID = %s", [*values.values(), pk])  # noqa: S608


def delete_talon(pk: int, username: str, manager: bool) -> None:
    """btnDelete deletes the header; its lines go with it here instead of being left behind."""
    with connection.cursor() as c:
        _check_head(c, pk, username, manager)
        c.execute("DELETE FROM PARTS_RECIEPT WHERE MASTER_ID = %s", [pk])
        c.execute("DELETE FROM PARTS_RECIEPT WHERE RECIEPT_ID = %s", [pk])


def add_talon_part(pk: int, itemname_id: Any, username: str, manager: bool) -> None:
    """CreateTalon (find_parts.pas:632-717): the part's item in the shop's store account, once per talon, quantity 0,
    at today's price. The desktop prices it with the stock row in focus, which may be another item's; the item's own
    price (no serial) is used here."""
    name_id = ref_id(itemname_id, "Сэлбэг сонгоно уу", required=True)
    with connection.cursor() as c:
        _check_head(c, pk, username, manager)
        c.execute("SELECT STORE_ACC FROM INFO")
        row = c.fetchone()
        store = str(clean(row[0]) or "") if row else ""
        if not store:
            raise TellerError("Дэлгүүрийн дансыг тохируулаагүй байна")
        c.execute(
            "SELECT CUST_NAME, CUST_IDENT FROM PARTS_RECIEPT WHERE RECIEPT_ID = %s",
            [pk],
        )
        cust_name, cust = c.fetchone()
        if not (clean(cust_name) or cust):
            raise TellerError("Харилцагчийн мэдээллийг сонгоно уу")
        c.execute(
            "SELECT FIRST 1 ITEM_ID FROM ITEM WHERE ITEMNAME_IDENT = %s AND ASSET_ACC = %s ORDER BY ITEM_ID",
            [name_id, row[0]],
        )
        found = c.fetchone()
        if not found:
            raise TellerError("Дэлгүүрийн барааны жагсаалтад энэ сэлбэг байхгүй байна")
        item = found[0]
        c.execute("SELECT 1 FROM PARTS_RECIEPT WHERE MASTER_ID = %s AND ITEM_IDENT = %s", [pk, item])
        if c.fetchone():
            raise TellerError("Энэ сэлбэг талонд бүртгэгдсэн байна")
        c.execute("SELECT PRICE FROM GET_ITEMPRICE(%s, NULL, %s)", [item, datetime.now().replace(microsecond=0)])
        price = c.fetchone()
        c.execute("SELECT TELLER, USERNAME FROM PARTS_RECIEPT WHERE RECIEPT_ID = %s", [pk])
        teller, owner = c.fetchone()
        c.execute(
            "INSERT INTO PARTS_RECIEPT (RECIEPT_ID, MASTER_ID, ITEM_IDENT, QUANTITY, PRICE, TOTAL, TELLER, USERNAME)"
            " VALUES (%s, %s, %s, 0, %s, 0, %s, %s)",
            [next_id(c, "GEN_PARTS_RECIEPT_ID"), pk, item, (price[0] if price else None) or 0, teller, owner],
        )


def set_talon_quantity(pk: int, line: int, quantity: Any, username: str, manager: bool) -> None:
    """Only the quantity is typed in; TOTAL = PRICE * QUANTITY."""
    qty = number(quantity, "Тоо", 4)
    if qty < 0:
        raise TellerError("Тоо сөрөг байж болохгүй.")
    with connection.cursor() as c:
        _check_head(c, pk, username, manager)
        c.execute(
            "UPDATE PARTS_RECIEPT SET QUANTITY = %s, TOTAL = PRICE * %s WHERE RECIEPT_ID = %s AND MASTER_ID = %s",
            [qty, qty, line, pk],
        )
        if not c.rowcount:
            raise NotFound


def delete_talon_line(pk: int, line: int, username: str, manager: bool) -> None:
    with connection.cursor() as c:
        _check_head(c, pk, username, manager)
        c.execute("DELETE FROM PARTS_RECIEPT WHERE RECIEPT_ID = %s AND MASTER_ID = %s", [line, pk])
        if not c.rowcount:
            raise NotFound


# ---------- Асуулга ----------

QUEST_FIELDS: list[tuple[str, str, str, int]] = [
    # (json key, column, label, size); text columns of PARTS_QUEST
    ("custname", "CUSTNAME", "Харилцагчийн нэр", 30),
    ("address", "ADDRESS", "Хаяг", 100),
    ("phone", "PHONE", "Утас", 50),
    ("fax", "FAX", "Факс", 30),
    ("carnum", "CARNUM", "Улсын дугаар", 10),
    ("bodynum", "BODYNUM", "Арлын дугаар", 30),
    ("modelnum", "MODELNUM", "Модель", 30),
    ("motornum", "MOTORNUM", "Моторын дугаар", 30),
    ("axisnum", "AXISNUM", "Тэнхлэгийн дугаар", 30),
    ("colorcode", "COLORCODE", "Өнгөний код", 10),
    ("yymm", "YYMM", "Үйлдвэрлэсэн огноо", 6),
    ("drum", "DRUM", "Хүрд", 30),
    ("leadwheel", "LEADWHEEL", "Хөтлөгч дугуй", 30),
    ("cancelled_note", "CANCELLED_NOTE", "Цуцалсан шалтгаан", 50),
]
LINE_FIELDS: list[tuple[str, str, str, int]] = [
    ("part_name", "PART_NAME", "Сэлбэгийн нэр", 30),
    ("oemcode", "OEMCODE", "OEM код", 30),
    ("manuf_code", "MANUF_CODE", "Үйлд. код", 20),
    ("otherinfo", "OTHERINFO", "Бусад мэдээлэл", 50),
]


def _int(value: Any, label: str, small: bool = False) -> int | None:
    """An integer column, NULL when empty; `small` for SMALLINT columns."""
    if value in (None, ""):
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise TellerError(f"{label}: бүхэл тоо оруулна уу.") from None
    limit = 32767 if small else 2147483647
    if not -limit <= n <= limit:
        raise TellerError(f"{label}: хэт их тоо.")
    return n


def parse_quest(body: dict[str, Any]) -> dict[str, Any]:
    """A PARTS_QUEST header and its QUEST_DETAIL lines. CUSTNAME and PHONE are NOT NULL columns, stored as ''."""
    head: dict[str, Any] = {col: text(body, key, label, size) for key, col, label, size in QUEST_FIELDS}
    for col in ("ADDRESS", "FAX", "CARNUM", "BODYNUM", "MODELNUM", "MOTORNUM", "AXISNUM", "COLORCODE", "YYMM"):
        head[col] = head[col] or None
    for col in ("DRUM", "LEADWHEEL"):
        head[col] = (head[col] or "").upper() or None
    head["CANCELLED_NOTE"] = head["CANCELLED_NOTE"] or None
    head["QDATE"] = when(body.get("qdate"), default_now=True)
    head["CARDOWNER_IDENT"] = ref_id(body.get("card_id"), "Картын дугаар")
    head["CAR_IDENT"] = ref_id(body.get("car_id"), "Машины марк")
    head["MOTORSIZE"] = _int(body.get("motorsize"), "Хөдөлгүүрийн багтаамж", small=True)
    head["ORDER_NUM"] = _int(body.get("order_num"), "Захиалга №")
    head["ORDERED_DATE"] = when(body.get("ordered_date"), "Захиалгын огноо")
    head["ADVANCE_SUM"] = number(body.get("advance_sum"), "Урьдчилгаа")
    head["DELIVER_DAY"] = _int(body.get("deliver_day"), "Нийлүүлэх хоног", small=True)
    head["DELIVER_NUM"] = _int(body.get("deliver_num"), "Биелэгдсэн БХАкт")
    head["ORDER_CANCELLED"] = "yes" if body.get("order_cancelled") in (True, "yes") else "no"
    if body.get("quest_num") not in (None, ""):
        head["QUEST_NUM"] = _int(body.get("quest_num"), "Асуулга №")
    lines = body.get("lines") or []
    if not isinstance(lines, list):
        raise TellerError("Сэлбэгийн мөрүүд буруу байна.")
    out = []
    for i, raw in enumerate(lines, 1):
        if not isinstance(raw, dict):
            raise TellerError(f"{i}-р мөр буруу байна.")
        line: dict[str, Any] = {
            col: text(raw, key, f"{i}-р мөр: {label}", size) or None for key, col, label, size in LINE_FIELDS
        }
        qty = number(raw.get("quantity"), f"{i}-р мөр: Тоо", 4)
        price = number(raw.get("price"), f"{i}-р мөр: Нэгж үнэ")
        line.update(
            QUANTITY=qty,
            PRICE=price,
            TOTAL=(qty * price).quantize(Decimal("0.01")),
            DISCOUNT=number(raw.get("discount"), f"{i}-р мөр: Хөнгөлөлт %"),
            PROC_N=raw.get("proc_n"),
        )
        out.append(line)
    return {"head": head, "lines": out}


QUEST_SELECT = (
    "SELECT q.QUEST_ID AS id, q.QUEST_NUM AS quest_num, q.QDATE AS qdate, q.TELLER AS teller, q.USERNAME AS username,"
    " q.CUSTNAME AS custname, q.ADDRESS AS address, q.PHONE AS phone, q.FAX AS fax, q.CARDOWNER_IDENT AS card_id,"
    " q.CAR_IDENT AS car_id, q.CARNUM AS carnum, q.BODYNUM AS bodynum, q.MODELNUM AS modelnum,"
    " q.MOTORNUM AS motornum, q.AXISNUM AS axisnum, q.MOTORSIZE AS motorsize, q.COLORCODE AS colorcode,"
    " q.YYMM AS yymm, q.DRUM AS drum, q.LEADWHEEL AS leadwheel, q.ORDER_NUM AS order_num,"
    " q.ORDERED_DATE AS ordered_date, q.ADVANCE_SUM AS advance_sum, q.DELIVER_DAY AS deliver_day,"
    " q.DELIVER_NUM AS deliver_num, q.ORDER_CANCELLED AS order_cancelled, q.CANCELLED_NOTE AS cancelled_note"
    " FROM PARTS_QUEST q WHERE 0 = 0"
)


def quests(username: str, manager: bool) -> list[dict[str, Any]]:
    """parts_order.pas qryPartsQuest, in id order (for moving between quests)."""
    own, params = _own("q.", username, manager)
    with connection.cursor() as c:
        c.execute(
            "SELECT q.QUEST_ID AS id, q.QUEST_NUM AS quest_num, q.QDATE AS qdate, q.CUSTNAME AS custname,"  # noqa: S608 - constants + bind parameters
            f" q.TELLER AS teller FROM PARTS_QUEST q WHERE 0 = 0{own} ORDER BY q.QUEST_ID",
            params,
        )
        return _rows(c)


def quest(pk: int, username: str, manager: bool) -> dict[str, Any]:
    own, params = _own("q.", username, manager)
    with connection.cursor() as c:
        c.execute(QUEST_SELECT + " AND q.QUEST_ID = %s" + own, [pk, *params])
        rows = _rows(c)
        if not rows:
            raise NotFound
        head = rows[0]
        head["order_cancelled"] = (head["order_cancelled"] or "").strip().lower() == "yes"
        c.execute(
            "SELECT QDETAIL_ID AS id, PART_NAME AS part_name, OEMCODE AS oemcode, MANUF_CODE AS manuf_code,"
            " OTHERINFO AS otherinfo, QUANTITY AS quantity, PRICE AS price, TOTAL AS total, DISCOUNT AS discount,"
            " PROC_N AS proc_n FROM QUEST_DETAIL WHERE QUEST_IDENT = %s ORDER BY QDETAIL_ID",
            [pk],
        )
        head["lines"] = _rows(c)
    head.update(quest_totals(head["lines"], head["advance_sum"] or 0))
    return head


def quest_totals(lines: list[dict[str, Any]], advance: float) -> dict[str, float]:
    """parts_order.pas qrySum and NIIT = TOTAL + PROCN_TOTAL - DISC_TOTAL - ADVANCE_SUM."""
    total = sum(float(x["total"] or 0) for x in lines)
    vat = sum(float(x["total"] or 0) * float(x["proc_n"] or 0) / 100 for x in lines)
    disc = sum(
        float(x["total"] or 0) * (1 + float(x["proc_n"] or 0) / 100) * float(x["discount"] or 0) / 100 for x in lines
    )
    return {
        "total": round(total, 2),
        "vat_total": round(vat, 2),
        "discount_total": round(disc, 2),
        "grand_total": round(total + vat - disc - float(advance or 0), 2),
    }


def _vat_percent(c: Any) -> Decimal:
    c.execute("SELECT PROCENT FROM SPRAVC WHERE CODE = 1")
    row = c.fetchone()
    return Decimal(str(row[0])) if row and row[0] is not None else Decimal(0)


def _write_quest_lines(c: Any, pk: int, lines: list[dict[str, Any]]) -> None:
    vat = _vat_percent(c)
    c.execute("DELETE FROM QUEST_DETAIL WHERE QUEST_IDENT = %s", [pk])
    for line in lines:
        proc = line.pop("PROC_N")
        row = {
            "QDETAIL_ID": next_id(c, "GEN_QUEST_DETAIL_ID"),  # SP_GEN_QUEST_DETAIL_ID
            "QUEST_IDENT": pk,
            **line,
            "PROC_N": number(proc, "НӨАТ %") if proc not in (None, "") else vat,
        }
        c.execute(
            f"INSERT INTO QUEST_DETAIL ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",  # noqa: S608
            list(row.values()),
        )


def create_quest(data: dict[str, Any], username: str, code: str) -> int:
    """NewRecord / BeforePost: the user's teller code, the next number over all quests, a new id."""
    head = dict(data["head"])
    with connection.cursor() as c:
        pk = next_id(c, "GEN_PARTS_QUEST_ID")  # SP_GEN_PARTS_QUEST_ID
        if "QUEST_NUM" not in head:
            c.execute("SELECT MAX(QUEST_NUM) FROM PARTS_QUEST")
            head["QUEST_NUM"] = int(c.fetchone()[0] or 0) + 1
        row = {"QUEST_ID": pk, "TELLER": code, "USERNAME": username[:20], **head}
        c.execute(
            f"INSERT INTO PARTS_QUEST ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",  # noqa: S608
            list(row.values()),
        )
        _write_quest_lines(c, pk, data["lines"])
    return pk


def _check_quest(c: Any, pk: int, username: str, manager: bool) -> None:
    own, params = _own("", username, manager)
    c.execute("SELECT 1 FROM PARTS_QUEST WHERE QUEST_ID = %s" + own, [pk, *params])  # noqa: S608 - constants + bind parameters
    if not c.fetchone():
        raise NotFound


def update_quest(pk: int, data: dict[str, Any], username: str, manager: bool) -> None:
    head = data["head"]
    with connection.cursor() as c:
        _check_quest(c, pk, username, manager)
        sets = ", ".join(f"{k} = %s" for k in head)
        c.execute(f"UPDATE PARTS_QUEST SET {sets} WHERE QUEST_ID = %s", [*head.values(), pk])  # noqa: S608
        _write_quest_lines(c, pk, data["lines"])


def delete_quest(pk: int, username: str, manager: bool) -> None:
    with connection.cursor() as c:
        _check_quest(c, pk, username, manager)
        c.execute("DELETE FROM QUEST_DETAIL WHERE QUEST_IDENT = %s", [pk])
        c.execute("DELETE FROM PARTS_QUEST WHERE QUEST_ID = %s", [pk])


def asked(f: dict[str, str], username: str, manager: bool) -> list[dict[str, Any]]:
    """quest_lst.pas: every quest line with its quest and make, by date."""
    ops, params = day_range(f)
    where = [f"p.QDATE {op} %s" for op in ops]
    own, own_params = _own("p.", username, manager)
    with connection.cursor() as c:
        c.execute(
            "SELECT p.QUEST_ID AS quest_id, p.QUEST_NUM AS quest_num, c.DESCRIPTION AS car, p.BODYNUM AS bodynum,"  # noqa: S608 - constants + bind parameters
            " p.MODELNUM AS modelnum, p.MOTORNUM AS motornum, p.MOTORSIZE AS motorsize, p.YYMM AS yymm,"
            " p.DRUM AS drum, p.LEADWHEEL AS leadwheel, d.QDETAIL_ID AS line_id, d.PART_NAME AS part_name,"
            " d.OEMCODE AS oemcode, d.OTHERINFO AS otherinfo, d.QUANTITY AS quantity, d.PRICE AS price,"
            " d.TOTAL AS total, p.QDATE AS qdate, p.TELLER AS teller"
            " FROM PARTS_QUEST p LEFT JOIN QUEST_DETAIL d ON p.QUEST_ID = d.QUEST_IDENT"
            " LEFT JOIN CAR_REF c ON c.CAR_ID = p.CAR_IDENT"
            f" WHERE 0 = 0{own}{''.join(' AND ' + w for w in where)} ORDER BY p.QDATE, p.QUEST_ID, d.QDETAIL_ID",
            [*own_params, *params],
        )
        return _rows(c)


# ---------- Тайлан ----------


def report(f: dict[str, str]) -> list[dict[str, Any]]:
    """TellerReport.pas: CALC_TELLERRECIEPT for one teller (or all), RDATE in the range; Зөрүү = talon - sales."""
    ops, params = day_range(f)
    where = [f"RDATE {op} %s" for op in ops]
    if (f.get("teller") or "").strip():
        where.insert(0, "TELLER = %s")
        params.insert(0, f["teller"].strip())
    with connection.cursor() as c:
        c.execute(
            "SELECT RECIEPTID AS id, RECIEPTNO AS reciept_no, TELLER AS teller, RDATE AS rdate,"  # noqa: S608 - constants + bind parameters
            " RECIEPT_TOTAL AS reciept_total, SALE_TOTAL AS sale_total FROM CALC_TELLERRECIEPT"
            f" WHERE 0 = 0{''.join(' AND ' + w for w in where)} ORDER BY TELLER, RDATE, RECIEPTNO",
            params,
        )
        rows = _rows(c)
    for r in rows:
        r["reciept_total"] = round(float(r["reciept_total"] or 0), 2)
        r["sale_total"] = round(float(r["sale_total"] or 0), 2)
        r["diff_total"] = round(r["reciept_total"] - r["sale_total"], 2)
    return rows


__all__ = ["NotFound", "TellerError"]
