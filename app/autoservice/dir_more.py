"""The two Лавлах windows that are not a plain table of rows:

Засварчид, инженерүүд (emp_autoservice.pas): the employees (CUSTOMER rows with EMPLOYEE = 'yes', joined to EMPLOYEE
through EMPLOYEE_IDENT) split in two grids by EMPLOYEE.WTYPE: 3 is "Автозасварын инженер, техникийн ажилтан", anything
else is the rest. The arrows (and a double click) write WTYPE = 3 or NULL at once, as `qryUpdateEmp` does.

Хүлээлцэх эд ангиуд (car_ref.pas, the 4th grid under Машины ангилал): CAR_TEMPLATE (CARTYPE_IDENT, DESCRIPTION), the
parts handed over with a car of that type. The table has no key: a row is its (type, name) pair.
"""

from typing import Any

from django.db import connection

from autoservice.views import clean

MECHANIC = 3  # empWTypeAutoserv
TEMPLATE_SIZE = 50  # CAR_TEMPLATE.DESCRIPTION varchar(200) bytes, UTF-8


class DirError(ValueError):
    """The request cannot be saved; the message is shown to the user."""


def _rows(c: Any) -> list[dict[str, Any]]:
    names = [d[0].strip().lower() for d in c.description]
    return [{k: clean(v) for k, v in zip(names, row, strict=True)} for row in c.fetchall()]


# ---------- mechanics ----------

EMP_SELECT = (
    "SELECT c.CUST_ID AS cust_id, e.ECODE AS code, c.DESCRIPTION AS name, e.STATUS AS status,"
    " e.EMPLOYEE_ID AS employee_id FROM CUSTOMER c JOIN EMPLOYEE e ON e.EMPLOYEE_ID = c.EMPLOYEE_IDENT"
    " WHERE c.EMPLOYEE = 'yes' AND "
)


def mechanics() -> dict[str, list[dict[str, Any]]]:
    """{others: the left grid «Бүх ажилчид», mechanics: the right one «Засварчид, инженерүүд»}."""
    with connection.cursor() as c:
        c.execute(EMP_SELECT + "(e.WTYPE IS NULL OR e.WTYPE <> 3) ORDER BY c.DESCRIPTION")
        others = _rows(c)
        c.execute(EMP_SELECT + "e.WTYPE = 3 ORDER BY c.DESCRIPTION")
        return {"others": others, "mechanics": _rows(c)}


def parse_ids(body: dict[str, Any]) -> list[int]:
    raw = body.get("employee_ids")
    if not isinstance(raw, list) or not raw:
        raise DirError("Ажилтнаа сонгоно уу.")
    try:
        ids = [int(x) for x in raw]
    except (TypeError, ValueError):
        raise DirError("Ажилтны дугаар буруу байна.") from None
    if any(i <= 0 for i in ids) or len(ids) > 1000:
        raise DirError("Ажилтны дугаар буруу байна.")
    return list(dict.fromkeys(ids))


def set_mechanics(ids: list[int], on: bool) -> int:
    """▶ / ▶▶ (on) and ◀ / ◀◀ (off): WTYPE of the chosen employees. Returns how many changed."""
    with connection.cursor() as c:
        c.execute(
            f"UPDATE EMPLOYEE SET WTYPE = %s WHERE EMPLOYEE_ID IN ({', '.join(['%s'] * len(ids))})",  # noqa: S608
            [MECHANIC if on else None, *ids],
        )
        return int(c.rowcount)


# ---------- car templates ----------


def _template_name(value: Any) -> str:
    s = str(value or "").strip()
    if not s:
        raise DirError("«Хүлээлцэх эд анги» заавал бөглөнө.")
    if len(s) > TEMPLATE_SIZE:
        raise DirError(f"«Хүлээлцэх эд анги» хэт урт байна ({TEMPLATE_SIZE} тэмдэгтээс ихгүй).")
    return s


def _car_type(value: Any) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise DirError("Машины ангиллаа сонгоно уу.") from None
    if n <= 0:
        raise DirError("Машины ангиллаа сонгоно уу.")
    return n


def templates(car_type: Any = None) -> list[dict[str, Any]]:
    where, params = "", []
    if car_type not in (None, ""):
        where, params = " WHERE CARTYPE_IDENT = %s", [_car_type(car_type)]
    with connection.cursor() as c:
        c.execute(
            "SELECT CARTYPE_IDENT AS car_type_id, DESCRIPTION AS name FROM CAR_TEMPLATE"  # noqa: S608 - constant
            f"{where} ORDER BY CARTYPE_IDENT, DESCRIPTION",
            params,
        )
        return _rows(c)


def _exists(c: Any, car_type: int, name: str) -> bool:
    c.execute("SELECT 1 FROM CAR_TEMPLATE WHERE CARTYPE_IDENT = %s AND DESCRIPTION = %s", [car_type, name])
    return c.fetchone() is not None


def add_template(body: dict[str, Any]) -> dict[str, Any]:
    car_type, name = _car_type(body.get("car_type_id")), _template_name(body.get("name"))
    with connection.cursor() as c:
        c.execute("SELECT 1 FROM CAR_TYPE WHERE CARTYPE_ID = %s", [car_type])
        if c.fetchone() is None:
            raise DirError("Машины ангилал олдсонгүй.")
        if _exists(c, car_type, name):
            raise DirError(f"«{name}» энэ ангилалд бүртгэлтэй байна.")
        c.execute("INSERT INTO CAR_TEMPLATE (CARTYPE_IDENT, DESCRIPTION) VALUES (%s, %s)", [car_type, name])
    return {"car_type_id": car_type, "name": name}


def rename_template(body: dict[str, Any]) -> dict[str, Any] | None:
    car_type, old = _car_type(body.get("car_type_id")), _template_name(body.get("old_name"))
    new = _template_name(body.get("name"))
    with connection.cursor() as c:
        if new != old and _exists(c, car_type, new):
            raise DirError(f"«{new}» энэ ангилалд бүртгэлтэй байна.")
        c.execute(
            "UPDATE CAR_TEMPLATE SET DESCRIPTION = %s WHERE CARTYPE_IDENT = %s AND DESCRIPTION = %s",
            [new, car_type, old],
        )
        if not c.rowcount:
            return None
    return {"car_type_id": car_type, "name": new}


def delete_template(body: dict[str, Any]) -> bool:
    car_type, name = _car_type(body.get("car_type_id")), _template_name(body.get("name"))
    with connection.cursor() as c:
        c.execute("DELETE FROM CAR_TEMPLATE WHERE CARTYPE_IDENT = %s AND DESCRIPTION = %s", [car_type, name])
        return bool(c.rowcount)
