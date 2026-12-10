"""Teller parts catalog as the desktop keeps it (Source_Teller): car models and the parts that fit them, OEM codes,
the catalog search and a part's stock.

- Модель -> Сэлбэг (model_ref.pas): CAR_MODEL rows, each with its CAR_PARTS (the parts that fit) and every part's
  OEMCODES.
- Каталог оруулах (edit_part.pas): a part's OEM codes and the models it fits; "Нэмэх" finds or creates the model and
  links it; "Дүйцүүлэх" runs SYNCRONIZE_PARTS, which gives two parts each other's OEM codes and models.
- Сэлбэг хайх (find_parts.pas): by model (manufacturer, make, model, motor, years, note) or by OEM / name / barcode /
  internal code / VIN; the part's information and its stock per warehouse (GET_ITEMPRICE, CALC_ITEMPRICEBAL).

Values the desktop pasted into its SQL text are bind parameters here.
"""

from datetime import datetime, timedelta
from typing import Any

from django.db import connection

from autoservice.views import clean


class TellerError(ValueError):
    """A request the desktop would not take; the message is shown to the user."""


class NotFound(LookupError):
    pass


def text(body: dict[str, Any], key: str, label: str, size: int, required: bool = False, upper: bool = False) -> str:
    """A text field: trimmed, at most `size` characters (the column), '' when empty unless `required`."""
    value = body.get(key)
    if value is None:
        value = ""
    if not isinstance(value, str | int | float):
        raise TellerError(f"{label} буруу байна.")
    s = str(value).strip()
    if upper:
        s = s.upper()
    if required and not s:
        raise TellerError(f"{label} оруулна уу.")
    if len(s) > size:
        raise TellerError(f"{label} {size} тэмдэгтээс урт байж болохгүй.")
    return s


def ref_id(value: Any, label: str, required: bool = False) -> int | None:
    if value in (None, "", 0, "0"):
        if required:
            raise TellerError(label)
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise TellerError(f"{label}: буруу дугаар.") from None
    if n <= 0:
        raise TellerError(f"{label}: буруу дугаар.")
    return n


def next_id(c: Any, generator: str) -> int:
    c.execute(f"SELECT GEN_ID({generator}, 1) FROM RDB$DATABASE")  # noqa: S608 - constant generator name
    return int(c.fetchone()[0])


def _rows(c: Any) -> list[dict[str, Any]]:
    names = [d[0].strip().lower() for d in c.description]
    return [{k: clean(v) for k, v in zip(names, row, strict=True)} for row in c.fetchall()]


# ---------- lookups ----------


def refs() -> dict[str, Any]:
    """The lookups of the teller windows: manufacturers, makes, part classes, customers, card owners, tellers, VAT."""
    with connection.cursor() as c:
        c.execute("SELECT MANUF_ID AS id, DESCRIPTION AS name FROM MANUF_REF ORDER BY DESCRIPTION")
        manufs = _rows(c)
        c.execute(
            "SELECT r.CAR_ID AS id, r.DESCRIPTION AS name, r.MANUF_IDENT AS manuf_id, m.DESCRIPTION AS manuf"
            " FROM CAR_REF r LEFT JOIN MANUF_REF m ON m.MANUF_ID = r.MANUF_IDENT ORDER BY r.DESCRIPTION"
        )
        cars = _rows(c)
        c.execute("SELECT ITEMCLASS_ID AS id, NAME AS name FROM ITEMCLASS ORDER BY NAME")
        classes = _rows(c)
        c.execute("SELECT CUST_ID AS id, DESCRIPTION AS name FROM CUSTOMER ORDER BY DESCRIPTION")
        customers = _rows(c)
        c.execute("SELECT CARDOWNER_ID AS id, CARD_NUMBER AS name FROM CARD_OWNERS ORDER BY CARD_NUMBER")
        cards = _rows(c)
        # TellerReport.pas qryTellers
        c.execute(
            "SELECT USER_NAME AS user_name, USER_CODE AS code FROM SECURITY WHERE UPPER(USER_NAME) <> 'SYSDBA'"
            " AND USER_CODE IS NOT NULL AND USER_CODE <> '' ORDER BY USER_CODE"
        )
        tellers = _rows(c)
        c.execute("SELECT PROCENT FROM SPRAVC WHERE CODE = 1")
        vat = c.fetchone()
    return {
        "manufacturers": manufs,
        "cars": cars,
        "classes": classes,
        "customers": customers,
        "cards": cards,
        "tellers": [{"user_name": t["user_name"], "code": (t["code"] or "").lower()} for t in tellers],
        "vat_percent": float(vat[0]) if vat and vat[0] is not None else 0.0,
    }


def items(class_id: int | None) -> list[dict[str, Any]]:
    """Parts to choose from: a class's parts (edit_part.pas qryItemNames), or every named stock part
    (model_ref.pas qryItemNames: ItemTyp = 1)."""
    where = "i.ITEMCLASS = %s" if class_id else "i.DESCRIPTION > '' AND i.ITEMTYP = 1"
    with connection.cursor() as c:
        c.execute(
            "SELECT i.ITEMNAME_ID AS id, i.DESCRIPTION AS name, i.ITEMCODE AS itemcode, i.BARCODE AS barcode,"  # noqa: S608 - constants + bind parameters
            " i.OEMCODE AS oemcode, i.ITEMCLASS AS class_id, ic.NAME AS class_name"
            " FROM ITEMNAMES i LEFT JOIN ITEMCLASS ic ON ic.ITEMCLASS_ID = i.ITEMCLASS"
            f" WHERE {where} ORDER BY i.DESCRIPTION",
            [class_id] if class_id else [],
        )
        return _rows(c)


def _item_name(c: Any, item_id: int) -> str:
    c.execute("SELECT DESCRIPTION FROM ITEMNAMES WHERE ITEMNAME_ID = %s", [item_id])
    row = c.fetchone()
    if not row:
        raise TellerError("Сэлбэг олдсонгүй.")
    return str(clean(row[0]) or "")


# ---------- Модель -> Сэлбэг ----------

MODEL_SELECT = (
    "SELECT m.MODEL_ID AS id, m.MODEL_NUM AS model_num, m.MOTOR_NUM AS motor_num, m.MANUF_IDENT AS manuf_id,"
    " mr.DESCRIPTION AS manuf, m.CAR_IDENT AS car_id, cr.DESCRIPTION AS car, m.YYMM1 AS yymm1, m.YYMM2 AS yymm2,"
    " m.NOTE AS note FROM CAR_MODEL m LEFT JOIN MANUF_REF mr ON mr.MANUF_ID = m.MANUF_IDENT"
    " LEFT JOIN CAR_REF cr ON cr.CAR_ID = m.CAR_IDENT"
)


def models() -> list[dict[str, Any]]:
    """model_ref.pas tblModel, sorted by Model №."""
    with connection.cursor() as c:
        c.execute(MODEL_SELECT + " ORDER BY m.MODEL_NUM, m.MODEL_ID")
        return _rows(c)


def parse_model(body: dict[str, Any], upper: bool = False) -> dict[str, Any]:
    """A CAR_MODEL row. Model №, motor № and make are required (model_ref.dfm); the years and note are NOT NULL
    columns, stored as '' when empty. The make's manufacturer is used when none is given."""
    car = ref_id(body.get("car_id"), "Машины маркийг сонгоогүй байна", required=True)
    manuf = ref_id(body.get("manuf_id"), "Үйлдвэрлэгч")
    with connection.cursor() as c:
        c.execute("SELECT MANUF_IDENT FROM CAR_REF WHERE CAR_ID = %s", [car])
        row = c.fetchone()
    if not row:
        raise TellerError("Машины марк олдсонгүй.")
    return {
        "MODEL_NUM": text(body, "model_num", "Model №", 30, required=True, upper=upper),
        "MOTOR_NUM": text(body, "motor_num", "Мотор №", 30, required=True, upper=upper),
        "MANUF_IDENT": manuf or row[0],
        "CAR_IDENT": car,
        "YYMM1": text(body, "yymm1", "Он1", 6, upper=upper),
        "YYMM2": text(body, "yymm2", "Он2", 6, upper=upper),
        "NOTE": text(body, "note", "Нэмэлт", 50),
    }


def _one_model(c: Any, pk: int) -> dict[str, Any]:
    c.execute(MODEL_SELECT + " WHERE m.MODEL_ID = %s", [pk])
    rows = _rows(c)
    if not rows:
        raise NotFound
    return rows[0]


def create_model(values: dict[str, Any]) -> dict[str, Any]:
    with connection.cursor() as c:
        pk = next_id(c, "GEN_CAR_MODEL_ID")  # GETNEWCARMODELID
        cols = ["MODEL_ID", *values]
        c.execute(
            f"INSERT INTO CAR_MODEL ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",  # noqa: S608
            [pk, *values.values()],
        )
        return _one_model(c, pk)


def update_model(pk: int, values: dict[str, Any]) -> dict[str, Any]:
    with connection.cursor() as c:
        sets = ", ".join(f"{k} = %s" for k in values)
        c.execute(f"UPDATE CAR_MODEL SET {sets} WHERE MODEL_ID = %s", [*values.values(), pk])  # noqa: S608
        if not c.rowcount:
            raise NotFound
        return _one_model(c, pk)


def delete_model(pk: int) -> None:
    """The desktop's delete fails on the CAR_PARTS foreign key while parts are linked; said in words here."""
    with connection.cursor() as c:
        c.execute("SELECT COUNT(*) FROM CAR_PARTS WHERE MODEL_IDENT = %s", [pk])
        if c.fetchone()[0]:
            raise TellerError("Энэ моделд сэлбэг холбогдсон байна. Эхлээд сэлбэгүүдийг хасна уу.")
        c.execute("DELETE FROM CAR_MODEL WHERE MODEL_ID = %s", [pk])
        if not c.rowcount:
            raise NotFound


PART_SELECT = (
    "SELECT p.CARPART_ID AS id, p.MODEL_IDENT AS model_id, p.ITEMNAME_IDENT AS item_id, i.DESCRIPTION AS name,"
    " i.BARCODE AS barcode, i.ITEMCODE AS itemcode, ic.NAME AS class_name, p.NOTE AS note"
    " FROM CAR_PARTS p LEFT JOIN ITEMNAMES i ON i.ITEMNAME_ID = p.ITEMNAME_IDENT"
    " LEFT JOIN ITEMCLASS ic ON ic.ITEMCLASS_ID = i.ITEMCLASS"
)


def model_parts(model_id: int) -> list[dict[str, Any]]:
    """model_ref.pas qryCarParts: the parts that fit the model, each with its OEM codes."""
    with connection.cursor() as c:
        c.execute(PART_SELECT + " WHERE p.MODEL_IDENT = %s ORDER BY i.DESCRIPTION", [model_id])
        rows = _rows(c)
        codes = _oem_by_item(c, [r["item_id"] for r in rows])
    for r in rows:
        r["oem"] = codes.get(r["item_id"], [])
    return rows


def add_model_part(model_id: int, body: dict[str, Any]) -> dict[str, Any]:
    item = ref_id(body.get("item_id"), "Сэлбэгийн нэрийг сонгоно уу", required=True)
    note = text(body, "note", "Тайлбар", 100)
    with connection.cursor() as c:
        c.execute("SELECT 1 FROM CAR_MODEL WHERE MODEL_ID = %s", [model_id])
        if not c.fetchone():
            raise TellerError("Машины моделийг сонгоогүй байна!")
        name = _item_name(c, item)  # type: ignore[arg-type]
        c.execute("SELECT 1 FROM CAR_PARTS WHERE MODEL_IDENT = %s AND ITEMNAME_IDENT = %s", [model_id, item])
        if c.fetchone():
            raise TellerError(f"Энэ модель {name} сэлбэгийн каталогт сонгогдсон байна")
        pk = next_id(c, "GEN_CAR_PARTS_ID")  # SP_GEN_CAR_PARTS_ID
        c.execute(
            "INSERT INTO CAR_PARTS (CARPART_ID, ITEMNAME_IDENT, MODEL_IDENT, NOTE) VALUES (%s, %s, %s, %s)",
            [pk, item, model_id, note or None],
        )
        c.execute(PART_SELECT + " WHERE p.CARPART_ID = %s", [pk])
        return _rows(c)[0]


def update_part_note(pk: int, body: dict[str, Any]) -> None:
    note = text(body, "note", "Тайлбар", 100)
    with connection.cursor() as c:
        c.execute("UPDATE CAR_PARTS SET NOTE = %s WHERE CARPART_ID = %s", [note or None, pk])
        if not c.rowcount:
            raise NotFound


def delete_part(pk: int) -> None:
    """model_ref.pas qryCarParts delete, edit_part.pas qryDelCarParts."""
    with connection.cursor() as c:
        c.execute("DELETE FROM CAR_PARTS WHERE CARPART_ID = %s", [pk])
        if not c.rowcount:
            raise NotFound


# ---------- OEM codes ----------


def _oem_by_item(c: Any, item_ids: list[int]) -> dict[int, list[str]]:
    ids = sorted({i for i in item_ids if i})
    out: dict[int, list[str]] = {}
    for start in range(0, len(ids), 500):
        chunk = ids[start : start + 500]
        c.execute(
            f"SELECT ITEMNAME_IDENT, OEMCODE FROM OEMCODES WHERE ITEMNAME_IDENT IN ({', '.join(['%s'] * len(chunk))})"  # noqa: S608
            " ORDER BY OEMCODE",
            chunk,
        )
        for item, code in c.fetchall():
            out.setdefault(item, []).append(str(clean(code) or ""))
    return out


def oem_codes(item_id: int) -> list[dict[str, Any]]:
    """edit_part.pas qryOemcodes."""
    with connection.cursor() as c:
        c.execute(
            "SELECT OEMCODES_ID AS id, OEMCODE AS oemcode, VIN_NUMBER AS vin FROM OEMCODES"
            " WHERE ITEMNAME_IDENT = %s ORDER BY OEMCODES_ID",
            [item_id],
        )
        return _rows(c)


def parse_oem(body: dict[str, Any]) -> dict[str, Any]:
    return {
        "OEMCODE": text(body, "oemcode", "ОЕМ код", 20, required=True),
        "VIN_NUMBER": text(body, "vin", "VIN дугаар", 30) or None,
    }


def add_oem(item_id: int, values: dict[str, Any]) -> dict[str, Any]:
    with connection.cursor() as c:
        _item_name(c, item_id)
        pk = next_id(c, "GEN_OEMCODES_ID")  # GETNEWOEMCODESID
        c.execute(
            "INSERT INTO OEMCODES (OEMCODES_ID, ITEMNAME_IDENT, OEMCODE, VIN_NUMBER) VALUES (%s, %s, %s, %s)",
            [pk, item_id, values["OEMCODE"], values["VIN_NUMBER"]],
        )
    return {"id": pk, "oemcode": values["OEMCODE"], "vin": values["VIN_NUMBER"]}


def update_oem(pk: int, values: dict[str, Any]) -> dict[str, Any]:
    with connection.cursor() as c:
        c.execute(
            "UPDATE OEMCODES SET OEMCODE = %s, VIN_NUMBER = %s WHERE OEMCODES_ID = %s",
            [values["OEMCODE"], values["VIN_NUMBER"], pk],
        )
        if not c.rowcount:
            raise NotFound
    return {"id": pk, "oemcode": values["OEMCODE"], "vin": values["VIN_NUMBER"]}


def delete_oem(pk: int) -> None:
    with connection.cursor() as c:
        c.execute("DELETE FROM OEMCODES WHERE OEMCODES_ID = %s", [pk])
        if not c.rowcount:
            raise NotFound


# ---------- Каталог оруулах ----------

CATALOG_SELECT = (
    "SELECT p.CARPART_ID AS id, p.NOTE AS note, m.MODEL_ID AS model_id, m.MOTOR_NUM AS motor_num,"
    " m.MODEL_NUM AS model_num, m.YYMM1 AS yymm1, m.YYMM2 AS yymm2, m.NOTE AS model_note, cr.DESCRIPTION AS car,"
    " mr.DESCRIPTION AS manuf, m.CAR_IDENT AS car_id, m.MANUF_IDENT AS manuf_id"
    " FROM CAR_PARTS p JOIN CAR_MODEL m ON p.MODEL_IDENT = m.MODEL_ID"
    " JOIN MANUF_REF mr ON m.MANUF_IDENT = mr.MANUF_ID JOIN CAR_REF cr ON m.CAR_IDENT = cr.CAR_ID"
)


def catalog(item_id: int) -> list[dict[str, Any]]:
    """edit_part.pas qryCarParts: the models a part fits, in the desktop's order."""
    with connection.cursor() as c:
        c.execute(
            CATALOG_SELECT + " WHERE p.ITEMNAME_IDENT = %s ORDER BY m.MOTOR_NUM, m.MODEL_NUM, cr.DESCRIPTION,"
            " mr.DESCRIPTION, m.YYMM1, m.YYMM2, m.NOTE, p.NOTE",
            [item_id],
        )
        return _rows(c)


def add_to_catalog(item_id: int | None, body: dict[str, Any]) -> dict[str, Any]:
    """edit_part.pas btnAdd2ModelList: the model with exactly these seven values, created when there is none, linked
    to the part. Returns {"created": the model was new}."""
    if not item_id:
        raise TellerError("Та сэлбэгийн нэрээ сонгоно уу")
    if not ref_id(body.get("manuf_id"), "Үйлдвэрлэгч"):
        raise TellerError("Үйлдвэрлэгчийг сонгоогүй байна")
    if not ref_id(body.get("car_id"), "Машины марк"):
        raise TellerError("Машины маркийг сонгоогүй байна")
    if not str(body.get("model_num") or "").strip():
        raise TellerError("Моделийг сонгоогүй байна")
    if not str(body.get("motor_num") or "").strip():
        raise TellerError("Мотор оруулна уу.")  # CAR_MODEL.MOTOR_NUM is NOT NULL
    values = parse_model(body, upper=True)
    with connection.cursor() as c:
        name = _item_name(c, item_id)
        c.execute(
            "SELECT MODEL_ID FROM CAR_MODEL WHERE MODEL_NUM = %s AND MOTOR_NUM = %s AND MANUF_IDENT = %s"
            " AND CAR_IDENT = %s AND YYMM1 = %s AND YYMM2 = %s AND NOTE = %s",
            [values[k] for k in ("MODEL_NUM", "MOTOR_NUM", "MANUF_IDENT", "CAR_IDENT", "YYMM1", "YYMM2", "NOTE")],
        )
        row = c.fetchone()
        created = row is None
        if created:
            model_id = next_id(c, "GEN_CAR_MODEL_ID")
            cols = ["MODEL_ID", *values]
            c.execute(
                f"INSERT INTO CAR_MODEL ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",  # noqa: S608
                [model_id, *values.values()],
            )
        else:
            model_id = row[0]
            c.execute("SELECT 1 FROM CAR_PARTS WHERE ITEMNAME_IDENT = %s AND MODEL_IDENT = %s", [item_id, model_id])
            if c.fetchone():
                raise TellerError(f"Энэ модель {name} сэлбэгийн каталогт сонгогдсон байна")
        c.execute(
            "INSERT INTO CAR_PARTS (CARPART_ID, ITEMNAME_IDENT, MODEL_IDENT) VALUES (%s, %s, %s)",
            [next_id(c, "GEN_CAR_PARTS_ID"), item_id, model_id],
        )
    return {"created": created, "model_id": model_id}


def synchronize(source: Any, dest: Any) -> None:
    """Дүйцүүлэх (model_ref.pas / edit_part.pas btnSync): SYNCRONIZE_PARTS gives each part the other's OEM codes and
    models."""
    a = ref_id(source, "Сэлбэгүүдийн нэрийг сонгоно уу")
    b = ref_id(dest, "Сэлбэгүүдийн нэрийг сонгоно уу")
    if not a or not b:
        raise TellerError("Сэлбэгүүдийн нэрийг сонгоно уу")
    if a == b:
        raise TellerError("Дүйцүүлэх сэлбэгүүд адилхан байж болохгүй")
    with connection.cursor() as c:
        _item_name(c, a)
        _item_name(c, b)
        c.execute("EXECUTE PROCEDURE SYNCRONIZE_PARTS(%s, %s)", [a, b])


# ---------- Сэлбэг хайх ----------


def _like(column: str, value: str, params: list[Any], upper: bool = True) -> str:
    params.append(f"%{value.upper() if upper else value}%")
    return f"UPPER({column}) LIKE %s" if upper else f"{column} LIKE %s"


def search(f: dict[str, str]) -> dict[str, Any]:
    """find_parts.pas btnSearch. mode=model: the models of a manufacturer (and make) that match, and the parts that
    fit them; mode=oem: the parts whose name, barcode, internal code, OEM code or VIN match."""
    g = {k: (v or "").strip() for k, v in f.items()}
    if g.get("mode") != "oem" and not ref_id(g.get("manuf_id"), "Үйлдвэрлэгч"):
        raise TellerError("Үйлдвэрлэгчийг сонгоно уу")  # the desktop's query needs it (M.manuf_ident=:ManufID)
    part_cols = (
        "SELECT DISTINCT i.ITEMNAME_ID AS id, i.DESCRIPTION AS name, i.BARCODE AS barcode, i.ITEMCODE AS itemcode,"
        " ic.NAME AS class_name, i.ITEMCLASS AS class_id, i.CORPORATE_FAB AS corporate_fab, i.STATE_FAB AS state_fab"
    )
    with connection.cursor() as c:
        if g.get("mode") == "oem":
            where, params = ["i.ITEMNAME_ID > 0"], []
            if g.get("description"):
                where.append(_like("i.DESCRIPTION", g["description"], params))
            if g.get("barcode"):
                where.append(_like("i.BARCODE", g["barcode"], params, upper=False))
            if g.get("itemcode"):
                where.append(_like("i.ITEMCODE", g["itemcode"], params, upper=False))
            if g.get("oem"):
                where.append(_like("o.OEMCODE", g["oem"], params))
            if g.get("vin"):
                where.append(_like("o.VIN_NUMBER", g["vin"], params))
            c.execute(
                part_cols + " FROM ITEMNAMES i LEFT JOIN ITEMCLASS ic ON i.ITEMCLASS = ic.ITEMCLASS_ID"
                " LEFT JOIN OEMCODES o ON i.ITEMNAME_ID = o.ITEMNAME_IDENT"
                f" WHERE {' AND '.join(where)} ORDER BY i.DESCRIPTION",
                params,
            )
            parts, found_models = _rows(c), []
        else:
            manuf = ref_id(g.get("manuf_id"), "Үйлдвэрлэгч")
            where, params = ["m.MANUF_IDENT = %s"], [manuf]
            car = ref_id(g.get("car_id"), "Машины марк")
            if car:
                where.append("m.CAR_IDENT = %s")
                params.append(car)
            if g.get("model_num"):
                where.append(_like("m.MODEL_NUM", g["model_num"], params))
            if g.get("motor_num"):
                where.append(_like("m.MOTOR_NUM", g["motor_num"], params))
            if g.get("yymm1"):
                where.append("m.YYMM1 >= %s")
                params.append(g["yymm1"])
            if g.get("yymm2"):
                where.append("m.YYMM2 <= %s")
                params.append(g["yymm2"])
            if g.get("note"):
                where.append(_like("m.NOTE", g["note"], params))
            cond = " AND ".join(where)
            c.execute(MODEL_SELECT + f" WHERE {cond} ORDER BY m.MODEL_NUM", params)  # noqa: S608
            found_models = _rows(c)
            c.execute(
                part_cols + " FROM CAR_MODEL m LEFT JOIN CAR_PARTS p ON m.MODEL_ID = p.MODEL_IDENT"
                " LEFT JOIN ITEMNAMES i ON p.ITEMNAME_IDENT = i.ITEMNAME_ID"
                " LEFT JOIN ITEMCLASS ic ON i.ITEMCLASS = ic.ITEMCLASS_ID"
                f" WHERE m.MODEL_NUM > '' AND p.ITEMNAME_IDENT > 0 AND {cond} ORDER BY i.DESCRIPTION",
                params,
            )
            parts = _rows(c)
        codes = _oem_by_item(c, [p["id"] for p in parts])
    for p in parts:
        p["oem"] = codes.get(p["id"], [])
    return {"models": found_models, "parts": parts}


def part_info(item_id: int) -> dict[str, Any]:
    """find_parts.pas: the part's information and, on the Үлдэгдэл tab, its stock items (qryItemC2) with the price
    on tomorrow's date and the balance."""
    with connection.cursor() as c:
        c.execute(
            "SELECT i.ITEMNAME_ID AS id, i.DESCRIPTION AS name, i.STATE_FAB AS state_fab, i.ITEMCODE AS itemcode,"
            " ic.NAME AS class_name, i.ITEMCLASS AS class_id, i.CORPORATE_FAB AS corporate_fab, i.BARCODE AS barcode"
            " FROM ITEMNAMES i LEFT JOIN ITEMCLASS ic ON ic.ITEMCLASS_ID = i.ITEMCLASS WHERE i.ITEMNAME_ID = %s",
            [item_id],
        )
        rows = _rows(c)
        if not rows:
            raise NotFound
        info = rows[0]
        when = datetime.combine(datetime.now().date() + timedelta(days=1), datetime.min.time())
        c.execute(
            "SELECT DISTINCT it.ITEM_ID AS item_id, it.DESCRIPTION AS item_description, a.NAME AS store,"
            " a.DESCRIPTION AS store_description, p.PRICE AS price, pp.C2QTY AS balance, s.SERIAL_ID AS serial_id"
            " FROM ITEM it LEFT JOIN ACCOUNT a ON a.ACCNO = it.ASSET_ACC"
            " LEFT JOIN ITEM_SERIAL s ON s.ITEM_IDENT = it.ITEM_ID"
            " LEFT JOIN CALC_ITEMPRICEBAL(it.ITEM_ID, NULL, NULL, NULL, NULL) pp ON (0 = 0)"
            " LEFT JOIN GET_ITEMPRICE(it.ITEM_ID, s.SERIAL_ID, %s) p ON (0 = 0)"
            " WHERE it.ITEMNAME_IDENT = %s ORDER BY it.DESCRIPTION",
            [when, item_id],
        )
        info["stock"] = _rows(c)
        info["oem"] = _oem_by_item(c, [item_id]).get(item_id, [])
    return info
