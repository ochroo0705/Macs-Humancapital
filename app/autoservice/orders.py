"""Захиалгын модуль as the desktop keeps it (Source_Zahialga).

Orders are ENQUIRE rows (QTYPE 1 purchase, 2 sale) with ENQUIRE_TRANS lines; a purchase order is linked to approved
sale orders through ENQ_SALEENQS; shipments are ENQUIRE_SHIPMENTS with ENQSHIP_TRANS lines; payments are JOURNAL
rows with ENQUIRE_IDENT. Lines name the part by ITEMNAMES.ITEMNAME_ID.

Who may do what (car_main.pas, IncEnquire.pas, SaleEnquire.pas, Shipment.pas):
- the windows open with RGHT_SERV g / j / all; j only reads on the web, as everywhere;
- SECURITY.ENQ_UTYPE is the user's type in the module: 1 Ерөнхий, 2 Мэргэжилтэн, 3 Дарга/захирал (reads only);
- only type 1 approves or cancels an order (from draft), sets a line's status and received quantity / price, and
  moves a shipment from draft to departed to arrived;
- an approved order (ENQ_STATUS 1) is locked: header, lines and links.

Header status: NULL Ноорог, 1 Батлагдсан, 2 Цуцлагдсан. Line status: NULL, 1 Ирсэн, 2 Ирээгүй, 3 Цуцлагдсан; a line set
to 1 takes its ordered quantity and price as received, any other status clears them. Cancelling a purchase order
sets every line to 2 with nothing received. Shipment status: NULL Ноорог, 1 Хөдөлсөн, 2 Ирсэн.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import connection

from autoservice.views import clean

PURCHASE, SALE = 1, 2
GENERAL, SPECIALIST, BOSS = 1, 2, 3

LOCKED = "Энэ захиалга батлагдсан байна!"
NO_EDIT = "Мэдээлэл оруулах/засах эрхгүй хэрэглэгч байна!"
NO_DELETE = "Мэдээлэл устгах эрхгүй хэрэглэгч байна!"
NO_LINES = "Мэдээлэл засах эрхгүй хэрэглэгч байна!"
NO_ACTION = "Энэ үйлдлийг хийх эрхгүй!"
NO_APPROVE = "Та энэ үйлдлийг хийх эрхгүй!"
NO_SHIP_ACTION = "Та энэ үйлдлийг хийх эрхгүй!"
SHIP_BEFORE_ORDER = "Ачилтын огноо захиалгынхаас өмнө байж болохгүй!!!"


class OrderError(ValueError):
    """A request the desktop would not take; the message is shown to the user."""


class NotFound(LookupError):
    pass


@dataclass(frozen=True)
class Access:
    """The user's place in the module: SECURITY.ENQ_UTYPE (None when not a member) and BRANCH_IDENT."""

    utype: int | None
    branch_id: int | None

    @property
    def general(self) -> bool:
        return self.utype == GENERAL

    @property
    def boss(self) -> bool:
        return self.utype == BOSS


def access(username: str) -> Access:
    with connection.cursor() as c:
        c.execute("SELECT ENQ_UTYPE, BRANCH_IDENT FROM SECURITY WHERE UPPER(USER_NAME) = UPPER(%s)", [username])
        row = c.fetchone()
    if not row:
        return Access(None, None)
    branch = row[1] if row[1] and row[1] > 0 else None
    return Access(row[0], branch)


def _rows(c: Any) -> list[dict[str, Any]]:
    names = [d[0].strip().lower() for d in c.description]
    return [{k: clean(v) for k, v in zip(names, row, strict=True)} for row in c.fetchall()]


def _next_id(c: Any, generator: str) -> int:
    c.execute(f"SELECT GEN_ID({generator}, 1) FROM RDB$DATABASE")  # noqa: S608 - constant generator name
    return int(c.fetchone()[0])


def _text(body: dict[str, Any], key: str, label: str, size: int, required: bool = False) -> str | None:
    value = body.get(key)
    s = "" if value is None else str(value).strip()
    if required and not s:
        raise OrderError(f"{label} оруулна уу.")
    if len(s) > size:
        raise OrderError(f"{label} {size} тэмдэгтээс урт байж болохгүй.")
    return s or None


def _id(value: Any, label: str) -> int | None:
    if value in (None, "", 0, "0"):
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise OrderError(f"{label}: буруу дугаар.") from None
    if n <= 0:
        raise OrderError(f"{label}: буруу дугаар.")
    return n


def _num(value: Any, label: str) -> Decimal:
    try:
        n = Decimal(str(value if value not in (None, "") else 0).replace(" ", "").replace(",", ""))
    except InvalidOperation:
        raise OrderError(f"{label}: тоо оруулна уу.") from None
    if not n.is_finite() or n < 0:
        raise OrderError(f"{label}: тоо буруу байна.")
    return n


def _when(value: Any, label: str, required: bool = False) -> datetime | None:
    if value in (None, ""):
        if required:
            raise OrderError(f"{label} оруулна уу.")
        return None
    try:
        return datetime.fromisoformat(str(value).strip().replace(" ", "T")).replace(tzinfo=None, microsecond=0)
    except ValueError:
        raise OrderError(f"{label} буруу байна (YYYY-MM-DD).") from None


def day_range(f: dict[str, str], column: str) -> tuple[list[str], list[Any]]:
    """Эхлэх / Дуусах огноо: from the start day up to the end day, which is exclusive as in the desktop."""
    where: list[str] = []
    params: list[Any] = []
    for key, op in (("from", ">="), ("to", "<")):
        if f.get(key):
            try:
                d = date.fromisoformat(f[key][:10])
            except ValueError:
                raise OrderError("Огноо буруу байна (YYYY-MM-DD).") from None
            where.append(f"{column} {op} %s")
            params.append(datetime.combine(d, datetime.min.time()))
    return where, params


def status_filter(value: str | None, column: str) -> str | None:
    """The lists' Статус box: '' / 0 all, 1, 2, and 3 for NULL (draft)."""
    if value in (None, "", "0"):
        return None
    if value == "3":
        return f"{column} IS NULL"
    if value in ("1", "2"):
        return f"{column} = {int(value)}"
    raise OrderError("Статус буруу байна.")


# ---------- lookups ----------


def refs() -> dict[str, Any]:
    with connection.cursor() as c:
        c.execute("SELECT CUST_ID AS id, DESCRIPTION AS name FROM CUSTOMER ORDER BY DESCRIPTION")
        customers = _rows(c)
        c.execute(
            "SELECT ITEMNAME_ID AS id, DESCRIPTION AS name, ITEMCODE AS itemcode, BARCODE AS barcode,"
            " ITEMTYP AS itemtyp FROM ITEMNAMES ORDER BY DESCRIPTION, BARCODE"
        )
        items = _rows(c)
        c.execute("SELECT BRANCH_ID AS id, DESCRIPTION AS name FROM BRANCH ORDER BY BRANCH_ID")
        branches = _rows(c)
    return {"customers": customers, "items": items, "branches": branches}


# ---------- orders ----------

HEAD_SELECT = (
    "SELECT e.ENQUIRE_ID AS id, e.QTYPE AS qtype, e.QDATE AS qdate, e.QNUMBER AS qnumber, e.QWHAT AS qwhat,"
    " e.CUST_IDENT AS cust_id, c.DESCRIPTION AS customer, e.CUST_NAME AS cust_name, e.CUST_PHONE AS cust_phone,"
    " e.READY_DATE AS ready_date, e.ENQ_STATUS AS status, e.BRANCH_IDENT AS branch_id,"
    " e.CONTRACT_NUM AS contract_num, e.CONTRACT_DESCRIPTION AS contract_description, e.USERNAME AS username"
    " FROM ENQUIRE e LEFT JOIN CUSTOMER c ON c.CUST_ID = e.CUST_IDENT"
)
LINE_SELECT = (
    "SELECT t.ENQTRANS_ID AS id, t.ITEM_IDENT AS item_id, i.DESCRIPTION AS name, i.BARCODE AS barcode,"
    " i.ITEMCODE AS itemcode, t.QUANTITY AS quantity, t.PRICE AS price, t.TOTAL AS total, t.ENQ_STATUS AS status,"
    " t.LAST_QUANTITY AS last_quantity, t.LAST_PRICE AS last_price, t.LAST_TOTAL AS last_total"
    " FROM ENQUIRE_TRANS t LEFT JOIN ITEMNAMES i ON i.ITEMNAME_ID = t.ITEM_IDENT"
)


def _head(c: Any, pk: int) -> dict[str, Any]:
    c.execute(HEAD_SELECT + " WHERE e.ENQUIRE_ID = %s", [pk])
    rows = _rows(c)
    if not rows:
        raise NotFound
    return rows[0]


def load(pk: int) -> dict[str, Any]:
    with connection.cursor() as c:
        head = _head(c, pk)
        c.execute(LINE_SELECT + " WHERE t.ENQUIRE_IDENT = %s ORDER BY t.ENQTRANS_ID", [pk])
        head["lines"] = _rows(c)
        head["links"] = _links(c, pk) if head["qtype"] == PURCHASE else []
    return head


def _links(c: Any, pk: int) -> list[dict[str, Any]]:
    """IncEnquire «Борлуулалтын захиалгууд»: the approved sale orders this purchase order serves."""
    c.execute(
        "SELECT e.ENQUIRE_ID AS id, e.QDATE AS qdate, e.QNUMBER AS qnumber, e.CUST_NAME AS cust_name"
        " FROM ENQ_SALEENQS s JOIN ENQUIRE e ON e.ENQUIRE_ID = s.SALE_IDENT WHERE s.INC_IDENT = %s ORDER BY e.QDATE",
        [pk],
    )
    return _rows(c)


def approved_sales() -> list[dict[str, Any]]:
    with connection.cursor() as c:
        c.execute(
            "SELECT e.ENQUIRE_ID AS id, e.QDATE AS qdate, e.QNUMBER AS qnumber, e.CUST_NAME AS cust_name"
            " FROM ENQUIRE e WHERE e.QTYPE = 2 AND e.ENQ_STATUS = 1 ORDER BY e.QDATE DESC, e.ENQUIRE_ID DESC"
        )
        return _rows(c)


def ids(qtype: int) -> list[dict[str, Any]]:
    """Moving between orders (Prev / Next): by ENQUIRE_ID within the type."""
    with connection.cursor() as c:
        c.execute(
            "SELECT ENQUIRE_ID AS id, QNUMBER AS qnumber FROM ENQUIRE WHERE QTYPE = %s ORDER BY ENQUIRE_ID", [qtype]
        )
        return _rows(c)


def parse(body: dict[str, Any], qtype: int) -> dict[str, Any]:
    """The header fields of the purchase (IncEnquire) or sale (SaleEnquire) window and the lines."""
    head: dict[str, Any] = {
        "QDATE": _when(body.get("qdate"), "Огноо") or datetime.now().replace(microsecond=0),
        "QNUMBER": _text(body, "qnumber", "Захиалга №", 12, required=True),
        "QWHAT": _text(body, "qwhat", "Утга", 80),
        "READY_DATE": _when(body.get("ready_date"), "Ирэх огноо"),
        "BRANCH_IDENT": _id(body.get("branch_id"), "Салбар"),
    }
    if qtype == PURCHASE:
        head["CUST_IDENT"] = _id(body.get("cust_id"), "Нийлүүлэгч")
        head["CONTRACT_NUM"] = _text(body, "contract_num", "Гэрээний дугаар", 12)
        head["CONTRACT_DESCRIPTION"] = _text(body, "contract_description", "Гэрээний мэдээлэл", 80)
    else:
        head["CUST_NAME"] = _text(body, "cust_name", "Захиалагч", 30)
        head["CUST_PHONE"] = _text(body, "cust_phone", "Холбогдох утас", 12)
    raw = body.get("lines") or []
    if not isinstance(raw, list):
        raise OrderError("Барааны мөрүүд буруу байна.")
    lines = []
    for n, line in enumerate(raw, 1):
        if not isinstance(line, dict):
            raise OrderError(f"{n}-р мөр буруу байна.")
        item = _id(line.get("item_id"), f"{n}-р мөр: бараа")
        if not item:
            raise OrderError(f"{n}-р мөр: барааг сонгоно уу.")
        status = line.get("status")
        if status not in (None, "", 1, 2, 3, "1", "2", "3"):
            raise OrderError(f"{n}-р мөр: статус буруу байна.")
        lines.append(
            {
                "id": _id(line.get("id"), f"{n}-р мөр"),
                "ITEM_IDENT": item,
                "QUANTITY": _num(line.get("quantity"), f"{n}-р мөр: Тоо ширхэг"),
                "PRICE": _num(line.get("price"), f"{n}-р мөр: Нэгж үнэ"),
                "ENQ_STATUS": int(status) if status not in (None, "") else None,
                "LAST_QUANTITY": _num(line.get("last_quantity"), f"{n}-р мөр: Ирсэн тоо"),
                "LAST_PRICE": _num(line.get("last_price"), f"{n}-р мөр: Ирсэн үнэ"),
            }
        )
    links = [x for x in (_id(v, "Борлуулалтын захиалга") for v in body.get("links") or []) if x]
    return {"head": head, "lines": lines, "links": links}


def _check_writable(acc: Access) -> None:
    if acc.boss:
        raise OrderError(NO_EDIT)


def _write_lines(c: Any, pk: int, lines: list[dict[str, Any]], acc: Access) -> None:
    """Diff the lines against the stored ones. Status and received columns are the general user's; a line set to
    Ирсэн takes its ordered quantity and price as received, another status clears them."""
    c.execute(
        "SELECT ENQTRANS_ID, ENQ_STATUS, LAST_QUANTITY, LAST_PRICE FROM ENQUIRE_TRANS WHERE ENQUIRE_IDENT = %s", [pk]
    )
    old = {r[0]: (r[1], Decimal(str(r[2] or 0)), Decimal(str(r[3] or 0))) for r in c.fetchall()}
    keep = {ln["id"] for ln in lines if ln["id"] in old}
    for gone in set(old) - keep:
        c.execute("DELETE FROM ENQUIRE_TRANS WHERE ENQTRANS_ID = %s", [gone])
    for ln in lines:
        before = old.get(ln["id"]) if ln["id"] else None
        status, lq, lp = before if before else (None, Decimal(0), Decimal(0))
        if acc.general:
            if ln["ENQ_STATUS"] != status:
                status = ln["ENQ_STATUS"]
                lq, lp = (ln["QUANTITY"], ln["PRICE"]) if status == 1 else (Decimal(0), Decimal(0))
            else:
                lq, lp = ln["LAST_QUANTITY"], ln["LAST_PRICE"]
        values = {
            "ITEM_IDENT": ln["ITEM_IDENT"],
            "QUANTITY": ln["QUANTITY"],
            "PRICE": ln["PRICE"],
            "TOTAL": ln["QUANTITY"] * ln["PRICE"],
            "ENQ_STATUS": status,
            "LAST_QUANTITY": lq,
            "LAST_PRICE": lp,
            "LAST_TOTAL": lq * lp,
        }
        if before:
            sets = ", ".join(f"{k} = %s" for k in values)
            c.execute(
                f"UPDATE ENQUIRE_TRANS SET {sets} WHERE ENQTRANS_ID = %s",  # noqa: S608 - constant columns
                [*values.values(), ln["id"]],
            )
        else:
            row = {"ENQTRANS_ID": _next_id(c, "GEN_ENQUIRE_TRANS_ID"), "ENQUIRE_IDENT": pk, **values}
            c.execute(
                f"INSERT INTO ENQUIRE_TRANS ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",  # noqa: S608
                list(row.values()),
            )


def _write_links(c: Any, pk: int, links: list[int]) -> None:
    for sale in links:
        c.execute("SELECT 1 FROM ENQUIRE WHERE ENQUIRE_ID = %s AND QTYPE = 2 AND ENQ_STATUS = 1", [sale])
        if not c.fetchone():
            raise OrderError("Зөвхөн батлагдсан борлуулалтын захиалгыг холбоно.")
    c.execute("DELETE FROM ENQ_SALEENQS WHERE INC_IDENT = %s", [pk])
    for sale in dict.fromkeys(links):
        c.execute("INSERT INTO ENQ_SALEENQS (INC_IDENT, SALE_IDENT) VALUES (%s, %s)", [pk, sale])


def create(data: dict[str, Any], qtype: int, acc: Access, username: str) -> int:
    _check_writable(acc)
    head = dict(data["head"])
    if acc.branch_id:
        head["BRANCH_IDENT"] = acc.branch_id  # the user's branch is fixed (UserBranch > 0)
    with connection.cursor() as c:
        pk = _next_id(c, "GEN_ENQUIRE_ID")
        row = {"ENQUIRE_ID": pk, "QTYPE": qtype, "USERNAME": username[:20], **head}
        c.execute(
            f"INSERT INTO ENQUIRE ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",  # noqa: S608
            list(row.values()),
        )
        _write_lines(c, pk, data["lines"], acc)
        if qtype == PURCHASE:
            _write_links(c, pk, data["links"])
    return pk


def _status(c: Any, pk: int, qtype: int | None = None) -> tuple[int, int | None]:
    c.execute("SELECT QTYPE, ENQ_STATUS FROM ENQUIRE WHERE ENQUIRE_ID = %s", [pk])
    row = c.fetchone()
    if not row or (qtype is not None and row[0] != qtype):
        raise NotFound
    return row[0], row[1]


def update(pk: int, data: dict[str, Any], qtype: int, acc: Access) -> None:
    _check_writable(acc)
    head = dict(data["head"])
    if acc.branch_id:
        head["BRANCH_IDENT"] = acc.branch_id
    with connection.cursor() as c:
        _, status = _status(c, pk, qtype)
        if status == 1:
            raise OrderError(LOCKED)
        sets = ", ".join(f"{k} = %s" for k in head)
        c.execute(f"UPDATE ENQUIRE SET {sets} WHERE ENQUIRE_ID = %s", [*head.values(), pk])  # noqa: S608
        _write_lines(c, pk, data["lines"], acc)
        if qtype == PURCHASE:
            _write_links(c, pk, data["links"])


def delete(pk: int, acc: Access) -> None:
    if acc.boss:
        raise OrderError(NO_DELETE)
    with connection.cursor() as c:
        _, status = _status(c, pk)
        if status == 1:
            raise OrderError(LOCKED)
        c.execute("DELETE FROM ENQUIRE WHERE ENQUIRE_ID = %s", [pk])  # ENQUIRE_BD0 removes lines and links


def set_status(pk: int, new: int, acc: Access) -> None:
    """Батлах / Цуцлах: the general user, from draft. Cancelling a purchase order marks every line not arrived."""
    with connection.cursor() as c:
        qtype, status = _status(c, pk)
        if not acc.general:
            raise OrderError(NO_APPROVE if qtype == PURCHASE and new == 1 else NO_ACTION)
        if status is not None:
            raise OrderError(LOCKED if status == 1 else NO_ACTION)
        c.execute("UPDATE ENQUIRE SET ENQ_STATUS = %s WHERE ENQUIRE_ID = %s", [new, pk])
        if new == 2 and qtype == PURCHASE:
            c.execute(
                "UPDATE ENQUIRE_TRANS SET ENQ_STATUS = 2, LAST_QUANTITY = 0, LAST_PRICE = 0, LAST_TOTAL = 0"
                " WHERE ENQUIRE_IDENT = %s",
                [pk],
            )


def listing(f: dict[str, str]) -> list[dict[str, Any]]:
    """EnquireList: orders with lines, by number and date; Харилцагч is the supplier of a purchase order and the
    typed name of a sale order; Дүн the ordered total."""
    where, params = day_range(f, "e.QDATE")
    if f.get("type") in ("1", "2"):
        where.append(f"e.QTYPE = {int(f['type'])}")
    st = status_filter(f.get("status"), "e.ENQ_STATUS")
    if st:
        where.append(st)
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    with connection.cursor() as c:
        c.execute(
            "SELECT e.ENQUIRE_ID AS id, e.QDATE AS qdate, e.QNUMBER AS qnumber, e.QWHAT AS qwhat, e.QTYPE AS qtype,"  # noqa: S608 - constants + bind parameters
            " e.CONTRACT_NUM AS contract_num, e.CONTRACT_DESCRIPTION AS contract_description,"
            " CASE WHEN e.QTYPE = 1 THEN c.DESCRIPTION ELSE e.CUST_NAME END AS party, SUM(t.TOTAL) AS total,"
            " e.ENQ_STATUS AS status FROM ENQUIRE e JOIN ENQUIRE_TRANS t ON t.ENQUIRE_IDENT = e.ENQUIRE_ID"
            " LEFT JOIN CUSTOMER c ON c.CUST_ID = e.CUST_IDENT"
            f"{cond} GROUP BY e.ENQUIRE_ID, e.QDATE, e.QNUMBER, e.QWHAT, e.QTYPE, e.CONTRACT_NUM,"  # noqa: S608
            " e.CONTRACT_DESCRIPTION, c.DESCRIPTION, e.CUST_NAME, e.ENQ_STATUS ORDER BY e.QNUMBER, e.QDATE",
            params,
        )
        return _rows(c)


# ---------- shipments ----------

SHIP_SELECT = (
    "SELECT s.SHIPMENT_ID AS id, s.SHIP_DATE AS ship_date, s.SHIP_NO AS ship_no, s.SHIP_WHAT AS ship_what,"
    " s.SHIP_STATUS AS status, s.ENQUIRE_IDENT AS enquire_id, e.QDATE AS qdate, e.QNUMBER AS qnumber"
    " FROM ENQUIRE_SHIPMENTS s LEFT JOIN ENQUIRE e ON e.ENQUIRE_ID = s.ENQUIRE_IDENT"
)


def ship_load(pk: int) -> dict[str, Any]:
    with connection.cursor() as c:
        c.execute(SHIP_SELECT + " WHERE s.SHIPMENT_ID = %s", [pk])
        rows = _rows(c)
        if not rows:
            raise NotFound
        head = rows[0]
        c.execute(
            "SELECT t.SHIPTRANS_ID AS id, t.ITEM_IDENT AS item_id, i.DESCRIPTION AS name, t.QUANTITY AS quantity,"
            " t.PRICE AS price, t.TOTAL AS total FROM ENQSHIP_TRANS t LEFT JOIN ITEMNAMES i"
            " ON i.ITEMNAME_ID = t.ITEM_IDENT WHERE t.SHIPMENT_IDENT = %s ORDER BY t.SHIPTRANS_ID",
            [pk],
        )
        head["lines"] = _rows(c)
    return head


def ship_ids() -> list[dict[str, Any]]:
    with connection.cursor() as c:
        c.execute("SELECT SHIPMENT_ID AS id, SHIP_NO AS ship_no FROM ENQUIRE_SHIPMENTS ORDER BY SHIPMENT_ID")
        return _rows(c)


def purchase_orders() -> list[dict[str, Any]]:
    """The shipment window's Захиалга box: every purchase order, any status."""
    with connection.cursor() as c:
        c.execute(
            "SELECT ENQUIRE_ID AS id, QDATE AS qdate, QNUMBER AS qnumber FROM ENQUIRE WHERE QTYPE = 1"
            " ORDER BY QDATE DESC, ENQUIRE_ID DESC"
        )
        return _rows(c)


def ship_parse(body: dict[str, Any]) -> dict[str, Any]:
    head = {
        "SHIP_DATE": _when(body.get("ship_date"), "Ачсан огноо") or datetime.now().replace(microsecond=0),
        "ENQUIRE_IDENT": _id(body.get("enquire_id"), "Захиалга"),
        "SHIP_NO": _text(body, "ship_no", "Ачилт №", 12),
        "SHIP_WHAT": _text(body, "ship_what", "Тэмдэглэл", 80),
    }
    lines = []
    for n, line in enumerate(body.get("lines") or [], 1):
        if not isinstance(line, dict):
            raise OrderError(f"{n}-р мөр буруу байна.")
        item = _id(line.get("item_id"), f"{n}-р мөр: бараа")
        if not item:
            raise OrderError(f"{n}-р мөр: барааг сонгоно уу.")
        qty = _num(line.get("quantity"), f"{n}-р мөр: Тоо")
        price = _num(line.get("price"), f"{n}-р мөр: Үнэ")
        lines.append({"ITEM_IDENT": item, "QUANTITY": qty, "PRICE": price, "TOTAL": qty * price})
    return {"head": head, "lines": lines}


def _check_ship_date(c: Any, head: dict[str, Any]) -> None:
    if not head["ENQUIRE_IDENT"]:
        return
    c.execute("SELECT QDATE FROM ENQUIRE WHERE ENQUIRE_ID = %s AND QTYPE = 1", [head["ENQUIRE_IDENT"]])
    row = c.fetchone()
    if not row:
        raise OrderError("Захиалга олдсонгүй.")
    if row[0] and head["SHIP_DATE"] < row[0]:
        raise OrderError(SHIP_BEFORE_ORDER)


def _ship_lines(c: Any, pk: int, lines: list[dict[str, Any]]) -> None:
    c.execute("DELETE FROM ENQSHIP_TRANS WHERE SHIPMENT_IDENT = %s", [pk])
    for ln in lines:
        row = {"SHIPTRANS_ID": _next_id(c, "GEN_ENQSHIP_TRANS_ID"), "SHIPMENT_IDENT": pk, **ln}
        c.execute(
            f"INSERT INTO ENQSHIP_TRANS ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",  # noqa: S608
            list(row.values()),
        )


def ship_create(data: dict[str, Any], acc: Access) -> int:
    _check_writable(acc)
    with connection.cursor() as c:
        _check_ship_date(c, data["head"])
        pk = _next_id(c, "GEN_ENQUIRE_SHIPMENTS_ID")
        row = {"SHIPMENT_ID": pk, **data["head"]}
        c.execute(
            f"INSERT INTO ENQUIRE_SHIPMENTS ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",  # noqa: S608
            list(row.values()),
        )
        _ship_lines(c, pk, data["lines"])
    return pk


def ship_update(pk: int, data: dict[str, Any], acc: Access) -> None:
    _check_writable(acc)
    head = data["head"]
    with connection.cursor() as c:
        _check_ship_date(c, head)
        sets = ", ".join(f"{k} = %s" for k in head)
        c.execute(f"UPDATE ENQUIRE_SHIPMENTS SET {sets} WHERE SHIPMENT_ID = %s", [*head.values(), pk])  # noqa: S608
        if not c.rowcount:
            raise NotFound
        _ship_lines(c, pk, data["lines"])


def ship_delete(pk: int, acc: Access) -> None:
    if acc.boss:
        raise OrderError(NO_DELETE)
    with connection.cursor() as c:
        c.execute("DELETE FROM ENQUIRE_SHIPMENTS WHERE SHIPMENT_ID = %s", [pk])  # ENQUIRE_SHIPMENTS_BD0: lines
        if not c.rowcount:
            raise NotFound


def ship_status(pk: int, new: int, acc: Access) -> None:
    """Хөдөлсөн from draft, Ирсэн from departed; the general user only."""
    with connection.cursor() as c:
        c.execute("SELECT SHIP_STATUS FROM ENQUIRE_SHIPMENTS WHERE SHIPMENT_ID = %s", [pk])
        row = c.fetchone()
        if not row:
            raise NotFound
        if not acc.general or row[0] != (None if new == 1 else 1):
            raise OrderError(NO_SHIP_ACTION)
        c.execute("UPDATE ENQUIRE_SHIPMENTS SET SHIP_STATUS = %s WHERE SHIPMENT_ID = %s", [new, pk])


def ship_listing(f: dict[str, str]) -> list[dict[str, Any]]:
    """ShipList: shipments with lines, and the order each one carries."""
    where, params = day_range(f, "s.SHIP_DATE")
    st = status_filter(f.get("status"), "s.SHIP_STATUS")
    if st:
        where.append(st)
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    with connection.cursor() as c:
        c.execute(
            "SELECT s.SHIPMENT_ID AS id, s.SHIP_DATE AS ship_date, s.SHIP_NO AS ship_no, s.SHIP_WHAT AS ship_what,"  # noqa: S608 - constants + bind parameters
            " SUM(t.QUANTITY * t.PRICE) AS total, s.SHIP_STATUS AS status, e.QDATE AS qdate, e.QNUMBER AS qnumber,"
            " e.CONTRACT_NUM AS contract_num, c.DESCRIPTION AS party FROM ENQUIRE_SHIPMENTS s"
            " JOIN ENQSHIP_TRANS t ON t.SHIPMENT_IDENT = s.SHIPMENT_ID"
            " LEFT JOIN ENQUIRE e ON e.ENQUIRE_ID = s.ENQUIRE_IDENT LEFT JOIN CUSTOMER c ON c.CUST_ID = e.CUST_IDENT"
            f"{cond} GROUP BY s.SHIPMENT_ID, s.SHIP_DATE, s.SHIP_NO, s.SHIP_WHAT, s.SHIP_STATUS, e.QDATE,"  # noqa: S608
            " e.QNUMBER, e.CONTRACT_NUM, c.DESCRIPTION ORDER BY s.SHIP_DATE, s.SHIPMENT_ID",
            params,
        )
        return _rows(c)


# ---------- members (EnqSecurity) ----------


def members() -> dict[str, Any]:
    """EnqSecurity.pas: users outside the module (ENQ_UTYPE NULL) and the members with their type."""
    with connection.cursor() as c:
        c.execute("SELECT USER_NAME FROM SECURITY WHERE ENQ_UTYPE IS NULL ORDER BY USER_NAME")
        free = [str(clean(r[0])) for r in c.fetchall()]
        c.execute(
            "SELECT USER_NAME AS user_name, ENQ_UTYPE AS utype FROM SECURITY WHERE ENQ_UTYPE IS NOT NULL"
            " ORDER BY ENQ_UTYPE, USER_NAME"
        )
        return {"free": free, "members": _rows(c)}


def set_member(user_name: str, utype: Any) -> None:
    """▶ adds a user as type 1, ◀ removes them, the grid changes the type (1 / 2 / 3)."""
    if utype not in (None, 1, 2, 3):
        raise OrderError("Хэрэглэгчийн төрөл 1, 2, 3 байна.")
    with connection.cursor() as c:
        c.execute("UPDATE SECURITY SET ENQ_UTYPE = %s WHERE USER_NAME = %s", [utype, user_name])
        if not c.rowcount:
            raise NotFound


# ---------- reports ----------


def _line_filters(f: dict[str, str]) -> tuple[str, list[Any]]:
    where, params = day_range(f, "e.QDATE")
    if f.get("type") in ("1", "2"):
        where.append(f"e.QTYPE = {int(f['type'])}")
    ls = f.get("line_status")
    if ls == "blank":
        where.append("t.ENQ_STATUS IS NULL")
    elif ls in ("1", "2", "3"):
        where.append(f"t.ENQ_STATUS = {int(ls)}")
    elif ls not in (None, "", "all"):
        raise OrderError("Статус буруу байна.")
    return (" WHERE " + " AND ".join(where)) if where else "", params


def status_report(f: dict[str, str]) -> list[dict[str, Any]]:
    """EnqRep01: every order line with what was ordered and what arrived, grouped by order."""
    cond, params = _line_filters(f)
    with connection.cursor() as c:
        c.execute(
            "SELECT e.ENQUIRE_ID AS enquire_id, e.QDATE AS qdate, e.QNUMBER AS qnumber, e.QTYPE AS qtype,"  # noqa: S608 - constants + bind parameters
            " CASE WHEN e.QTYPE = 1 THEN c.DESCRIPTION ELSE e.CUST_NAME END AS party, i.BARCODE AS barcode,"
            " i.DESCRIPTION AS name, t.ENQ_STATUS AS status, t.QUANTITY AS quantity, t.PRICE AS price,"
            " t.TOTAL AS total, t.LAST_QUANTITY AS last_quantity, t.LAST_PRICE AS last_price,"
            " t.LAST_TOTAL AS last_total FROM ENQUIRE_TRANS t LEFT JOIN ENQUIRE e ON e.ENQUIRE_ID = t.ENQUIRE_IDENT"
            " LEFT JOIN ITEMNAMES i ON i.ITEMNAME_ID = t.ITEM_IDENT LEFT JOIN CUSTOMER c ON c.CUST_ID = e.CUST_IDENT"
            f"{cond} ORDER BY e.QDATE, e.QNUMBER, e.QTYPE, t.ENQTRANS_ID",  # noqa: S608 - constants + parameters
            params,
        )
        return _rows(c)


def top_report(f: dict[str, str]) -> list[dict[str, Any]]:
    """EnqRep02: the parts ordered most, by quantity."""
    cond, params = _line_filters(f)
    with connection.cursor() as c:
        c.execute(
            "SELECT t.ITEM_IDENT AS item_id, i.DESCRIPTION AS name, i.BARCODE AS barcode,"  # noqa: S608 - constants + bind parameters
            " SUM(t.QUANTITY) AS quantity FROM ENQUIRE_TRANS t LEFT JOIN ENQUIRE e ON e.ENQUIRE_ID = t.ENQUIRE_IDENT"
            " LEFT JOIN ITEMNAMES i ON i.ITEMNAME_ID = t.ITEM_IDENT"
            f"{cond} GROUP BY t.ITEM_IDENT, i.DESCRIPTION, i.BARCODE ORDER BY 4 DESC",  # noqa: S608
            params,
        )
        return _rows(c)


def payment_report(f: dict[str, str]) -> list[dict[str, Any]]:
    """EnqRep03 (CALC_ENQPAYMENT_REP, disabled in the database, worked out here): per order, the total of its lines
    (to pay), of its cancelled lines, and of the JOURNAL rows paid against it."""
    where, params = day_range(f, "e.QDATE")
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    with connection.cursor() as c:
        c.execute(
            "SELECT e.ENQUIRE_ID AS id, e.QDATE AS qdate, e.QNUMBER AS qnumber, e.QTYPE AS qtype,"  # noqa: S608 - constants + bind parameters
            " CASE WHEN e.QTYPE = 1 THEN c.DESCRIPTION ELSE e.CUST_NAME END AS party,"
            " (SELECT COALESCE(SUM(t.TOTAL), 0) FROM ENQUIRE_TRANS t WHERE t.ENQUIRE_IDENT = e.ENQUIRE_ID) AS pay_sum,"
            " (SELECT COALESCE(SUM(t.TOTAL), 0) FROM ENQUIRE_TRANS t WHERE t.ENQUIRE_IDENT = e.ENQUIRE_ID"
            " AND t.ENQ_STATUS = 3) AS canceled_sum,"
            " (SELECT COALESCE(SUM(j.JAMOUNT), 0) FROM JOURNAL j WHERE j.ENQUIRE_IDENT = e.ENQUIRE_ID) AS payd_sum"
            f" FROM ENQUIRE e LEFT JOIN CUSTOMER c ON c.CUST_ID = e.CUST_IDENT{cond} ORDER BY e.QDATE",  # noqa: S608
            params,
        )
        rows = _rows(c)
    for r in rows:
        for k in ("pay_sum", "canceled_sum", "payd_sum"):
            r[k] = round(float(r[k] or 0), 2)
        r["diff"] = round(r["pay_sum"] - r["payd_sum"], 2)
    return rows
