# ruff: noqa: S608 - table and column names are constants of this file; values are parameters
"""Diagnosis templates and reports (Оношилгооны загвар, тайлан): the DG_* tables of db/schema/macs_diagnosis_fb.sql.

A template is JSON: {"sections": [{"id", "title", "items": [{"id", "label", "type", "required", "options"?, "unit"?,
"positions"?}]}]} with type check (Хэвийн / Анхаарах / Солих), select (own options, each with an optional level
ok/warn/bad), number (with a unit), text or yesno. An item with positions (Байрлал: [{"id": "FL", "label": "Урд зүүн"},
...], e.g. the four wheels) is answered once per position. A report keeps a copy of the schema it was filled with and
the answers {"<item id>" or "<item id>@<position id>": {"value": ..., "note": "..."}}, so later changes to the
template never change an old report.

Rules (as carservice.mn has them): system templates are read-only (copy them); a template that has reports is
archived instead of deleted, and its VERSION goes up when its schema changes; only draft reports may be changed or
deleted; finishing checks the required items. The overall severity is computed from the answers (any bad -> bad,
any warn -> warn, else good) unless staff chose one.

The schema and answer checks and the severity are pure functions, tested without a database.
"""

import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import connection

from autoservice.views import clean

TYPES = ("check", "select", "number", "text", "yesno")
KINDS = ("general", "post_service", "pre_purchase", "maintenance", "intake")
CHECK_OPTIONS = [
    {"id": "ok", "label": "Хэвийн", "level": "ok"},
    {"id": "warn", "label": "Анхаарах", "level": "warn"},
    {"id": "bad", "label": "Солих", "level": "bad"},
]
LEVELS = ("ok", "warn", "bad")
SEVERITIES = ("good", "warn", "bad")
MAX_ITEMS = 400
MAX_POSITIONS = 12
POS_SEP = "@"  # answer key of a position: "<item id>@<position id>"


class DiagError(ValueError):
    """The request cannot be done; the message is shown to the user."""


class Locked(DiagError):
    """The template or report may not be changed (answered as 409)."""


# ------------------------------------------------------------------------------------------------ pure checks
def _str(value: Any, size: int, label: str, required: bool = False) -> str | None:
    s = None if value is None else str(value).strip() or None
    if s is None and required:
        raise DiagError(f"{label} оруулна уу.")
    if s is not None and len(s) > size:
        raise DiagError(f"{label} {size} тэмдэгтээс урт байна.")
    return s


def validate_schema(raw: Any) -> dict[str, Any]:
    """A clean copy of a template schema; DiagError says what is wrong. Missing ids are given (s1, s1i1...)."""
    sections = raw.get("sections") if isinstance(raw, dict) else None
    if not isinstance(sections, list) or not sections:
        raise DiagError("Загварт дор хаяж нэг хэсэг байх ёстой.")
    seen: set[str] = set()
    out, count = [], 0

    def unique(value: Any, fallback: str) -> str:
        key = str(value).strip().replace(POS_SEP, "_") if value not in (None, "") else fallback
        n = 1
        while key in seen:
            n += 1
            key = f"{fallback}_{n}"
        if len(key) > 40:
            raise DiagError("Мөрийн дугаар (id) хэт урт байна.")
        seen.add(key)
        return key

    for si, sec in enumerate(sections, 1):
        if not isinstance(sec, dict):
            raise DiagError("Хэсгийн бүтэц буруу байна.")
        title = _str(sec.get("title"), 100, f"{si}-р хэсгийн нэр", required=True)
        items_raw = sec.get("items")
        if not isinstance(items_raw, list) or not items_raw:
            raise DiagError(f"«{title}» хэсэгт дор хаяж нэг мөр байх ёстой.")
        sid = unique(sec.get("id"), f"s{si}")
        items = []
        for ii, it in enumerate(items_raw, 1):
            if not isinstance(it, dict):
                raise DiagError("Мөрийн бүтэц буруу байна.")
            label = _str(it.get("label"), 150, f"«{title}» хэсгийн {ii}-р мөрийн нэр", required=True)
            kind = str(it.get("type") or "check")
            if kind not in TYPES:
                raise DiagError(f"«{label}»: төрөл буруу байна.")
            item: dict[str, Any] = {
                "id": unique(it.get("id"), f"{sid}i{ii}"),
                "label": label,
                "type": kind,
                "required": bool(it.get("required")),
            }
            if kind == "select":
                opts = it.get("options")
                if not isinstance(opts, list) or len(opts) < 2:
                    raise DiagError(f"«{label}»: дор хаяж хоёр сонголт оруулна уу.")
                clean_opts, ids = [], set()
                for oi, o in enumerate(opts, 1):
                    o = o if isinstance(o, dict) else {"label": o}
                    olabel = _str(o.get("label"), 60, f"«{label}» сонголт", required=True)
                    oid = str(o.get("id") or f"o{oi}").strip()
                    if oid in ids:
                        oid = f"o{oi}_{len(ids)}"
                    ids.add(oid)
                    entry = {"id": oid, "label": olabel}
                    if o.get("level") in LEVELS:
                        entry["level"] = o["level"]
                    clean_opts.append(entry)
                item["options"] = clean_opts
            if kind == "number" and it.get("unit"):
                item["unit"] = _str(it.get("unit"), 12, f"«{label}» нэгж")
            if it.get("positions"):
                item["positions"] = _positions(it["positions"], label)
            items.append(item)
            count += 1
        out.append({"id": sid, "title": title, "items": items})
    if count > MAX_ITEMS:
        raise DiagError(f"Загварт {MAX_ITEMS}-аас олон мөр байж болохгүй.")
    return {"sections": out}


def _positions(raw: Any, label: str) -> list[dict[str, str]]:
    """The positions of an item (Урд зүүн, Урд баруун...): at least two, ids made of letters, digits and _."""
    if not isinstance(raw, list) or len(raw) < 2:
        raise DiagError(f"«{label}»: дор хаяж хоёр байрлал оруулна уу.")
    if len(raw) > MAX_POSITIONS:
        raise DiagError(f"«{label}»: {MAX_POSITIONS}-аас олон байрлал байж болохгүй.")
    out: list[dict[str, str]] = []
    ids: set[str] = set()
    for pi, p in enumerate(raw, 1):
        p = p if isinstance(p, dict) else {"label": p}
        plabel = _str(p.get("label"), 30, f"«{label}» байрлалын нэр", required=True)
        pid = re.sub(r"[^A-Za-z0-9_]", "", str(p.get("id") or ""))[:12] or f"p{pi}"
        if pid in ids:
            pid = f"p{pi}"
            while pid in ids:
                pid += "_"
        ids.add(pid)
        out.append({"id": pid, "label": plabel})
    return out


def items_of(schema: dict[str, Any]) -> list[dict[str, Any]]:
    return [it for sec in schema.get("sections", []) for it in sec.get("items", [])]


def cells_of(schema: dict[str, Any]) -> list[tuple[str, dict[str, Any], str | None]]:
    """Every answer place: (answer key, item, position label). An item without positions is one cell."""
    out: list[tuple[str, dict[str, Any], str | None]] = []
    for it in items_of(schema):
        if it.get("positions"):
            out.extend((f"{it['id']}{POS_SEP}{p['id']}", it, p["label"]) for p in it["positions"])
        else:
            out.append((it["id"], it, None))
    return out


def options_of(item: dict[str, Any]) -> list[dict[str, Any]]:
    return CHECK_OPTIONS if item["type"] == "check" else item.get("options", [])


def _empty(value: Any) -> bool:
    return value is None or value == ""


def validate_answers(schema: dict[str, Any], raw: Any, require: bool) -> dict[str, dict[str, Any]]:
    """Answers kept only for the schema's items, values checked by type. With `require`, every required item must
    have a value (finishing a report)."""
    raw = raw if isinstance(raw, dict) else {}
    out: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for key, item, pos in cells_of(schema):
        name = f"{item['label']} ({pos})" if pos else item["label"]
        a = raw.get(key)
        a = a if isinstance(a, dict) else {"value": a}
        value, note = a.get("value"), _str(a.get("note"), 500, f"«{name}» тэмдэглэл")
        kind = item["type"]
        if not _empty(value):
            if kind in ("check", "select"):
                if str(value) not in {o["id"] for o in options_of(item)}:
                    raise DiagError(f"«{name}»: сонголт буруу байна.")
                value = str(value)
            elif kind == "number":
                try:
                    num = Decimal(str(value).replace(" ", "").replace(",", "."))
                except InvalidOperation:
                    raise DiagError(f"«{name}»: тоо оруулна уу.") from None
                if not num.is_finite():
                    raise DiagError(f"«{name}»: тоо оруулна уу.")
                value = int(num) if num == num.to_integral_value() else float(num)
            elif kind == "yesno":
                if value not in (True, False, "true", "false", "yes", "no"):
                    raise DiagError(f"«{name}»: Тийм эсвэл Үгүй сонгоно уу.")
                value = value in (True, "true", "yes")
            else:
                value = _str(value, 1000, f"«{name}»")
        if _empty(value):
            value = None
            if require and item.get("required"):
                missing.append(name)
        if value is not None or note:
            out[key] = {"value": value, "note": note}
    if missing:
        shown = ", ".join(missing[:5]) + ("..." if len(missing) > 5 else "")
        raise DiagError(f"Заавал бөглөх мөрүүд дутуу байна: {shown}")
    return out


def level_of(item: dict[str, Any], value: Any) -> str | None:
    if item["type"] not in ("check", "select") or value is None:
        return None
    for o in options_of(item):
        if o["id"] == value:
            return o.get("level")
    return None


def auto_severity(schema: dict[str, Any], answers: dict[str, dict[str, Any]]) -> str:
    levels = {level_of(it, answers.get(key, {}).get("value")) for key, it, _ in cells_of(schema)}
    return "bad" if "bad" in levels else "warn" if "warn" in levels else "good"


def progress(schema: dict[str, Any], answers: dict[str, dict[str, Any]]) -> dict[str, int]:
    cells = cells_of(schema)
    done = sum(1 for key, _, _ in cells if not _empty(answers.get(key, {}).get("value")))
    return {"answered": done, "total": len(cells)}


# ------------------------------------------------------------------------------------------------ database helpers
def _blob(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "read"):
        value = value.read()
    if isinstance(value, bytes | memoryview):
        value = bytes(value).decode("utf-8")
    return str(value)


def _json(value: Any, default: Any) -> Any:
    text = _blob(value)
    try:
        return json.loads(text) if text else default
    except ValueError:
        return default


def _dump(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _int(value: Any, label: str, low: int = 1, high: int = 2**31 - 1) -> int | None:
    if value is None or value == "":
        return None
    try:
        n = int(str(value).strip())
    except ValueError:
        raise DiagError(f"{label} бүхэл тоо байх ёстой.") from None
    if not low <= n <= high:
        raise DiagError(f"{label} буруу байна.")
    return n


def _exists(c: Any, table: str, pk: str, value: int | None) -> None:
    if value is None:
        return
    c.execute(f"SELECT 1 FROM {table} WHERE {pk} = %s", [value])
    if c.fetchone() is None:
        raise DiagError("Холбогдох бичлэг олдсонгүй.")


# ------------------------------------------------------------------------------------------------ templates
TEMPLATE_COLS = (
    "t.TEMPLATE_ID, t.NAME, t.DESCRIPTION, t.KIND, t.VERSION, t.IS_SYSTEM, t.ISACTIVE, t.WORK_IDENT, t.PRICE, "
    "t.DURATION_MIN, t.SORT_NO, t.REG_DATE, t.REG_USER, t.MODIFIED_DATE, t.MODIFIED_USER, "
    "(SELECT COUNT(*) FROM DG_REPORTS r WHERE r.TEMPLATE_IDENT = t.TEMPLATE_ID)"
)
TEMPLATE_KEYS = (
    "id",
    "name",
    "description",
    "kind",
    "version",
    "system",
    "active",
    "work_id",
    "price",
    "duration_min",
    "sort_no",
    "created_at",
    "created_by",
    "modified_at",
    "modified_by",
    "report_count",
)


def _template(r: tuple[Any, ...]) -> dict[str, Any]:
    d = dict(zip(TEMPLATE_KEYS, (clean(v) for v in r), strict=True))
    d["system"], d["active"] = bool(r[5]), bool(r[6])
    return d


def list_templates(include_archived: bool) -> list[dict[str, Any]]:
    where = "" if include_archived else " WHERE t.ISACTIVE"
    with connection.cursor() as c:
        c.execute(
            f"SELECT {TEMPLATE_COLS}, t.SCHEMA_JSON FROM DG_TEMPLATES t{where} "
            "ORDER BY t.ISACTIVE DESC, t.SORT_NO, t.NAME"
        )
        rows = []
        for r in c.fetchall():
            d = _template(r[:-1])
            d["item_count"] = len(items_of(_json(r[-1], {})))
            rows.append(d)
    return rows


def load_template(pk: int) -> dict[str, Any] | None:
    with connection.cursor() as c:
        c.execute(f"SELECT {TEMPLATE_COLS}, t.SCHEMA_JSON FROM DG_TEMPLATES t WHERE t.TEMPLATE_ID = %s", [pk])
        r = c.fetchone()
    if r is None:
        return None
    d = _template(r[:-1])
    d["schema"] = _json(r[-1], {"sections": []})
    d["item_count"] = len(items_of(d["schema"]))
    return d


def _template_cols(body: dict[str, Any], partial: bool) -> dict[str, Any]:
    cols: dict[str, Any] = {}
    if "name" in body or not partial:
        cols["NAME"] = _str(body.get("name"), 100, "Загварын нэр", required=True)
    if "description" in body:
        cols["DESCRIPTION"] = _str(body.get("description"), 500, "Тайлбар")
    if "kind" in body or not partial:
        kind = str(body.get("kind") or "general")
        if kind not in KINDS:
            raise DiagError("Загварын төрөл буруу байна.")
        cols["KIND"] = kind
    if "schema" in body or not partial:
        cols["SCHEMA_JSON"] = _dump(validate_schema(body.get("schema")))
    if "work_id" in body:
        cols["WORK_IDENT"] = _int(body.get("work_id"), "Ажил")
    if "price" in body:
        price = body.get("price")
        try:
            cols["PRICE"] = None if price in (None, "") else Decimal(str(price).replace(" ", "").replace(",", ""))
        except InvalidOperation:
            raise DiagError("Үнэ тоо байх ёстой.") from None
        if cols["PRICE"] is not None and cols["PRICE"] < 0:
            raise DiagError("Үнэ сөрөг байж болохгүй.")
    if "duration_min" in body:
        cols["DURATION_MIN"] = _int(body.get("duration_min"), "Хугацаа (мин)", 1, 1440)
    if "sort_no" in body:
        cols["SORT_NO"] = _int(body.get("sort_no"), "Эрэмбэ", -999, 9999) or 0
    if "active" in body:
        cols["ISACTIVE"] = bool(body.get("active"))
    return cols


def create_template(user: str, body: dict[str, Any]) -> int:
    cols = _template_cols(body, partial=False)
    with connection.cursor() as c:
        _exists(c, "WORKS", "WORK_ID", cols.get("WORK_IDENT"))
        c.execute("SELECT GEN_ID(GEN_DG_TEMPLATES_ID, 1) FROM RDB$DATABASE")
        pk = int(c.fetchone()[0])
        row = {"TEMPLATE_ID": pk, "REG_USER": user[:20], **cols}
        c.execute(
            f"INSERT INTO DG_TEMPLATES ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})", list(row.values())
        )
    return pk


def update_template(pk: int, user: str, body: dict[str, Any]) -> bool:
    cols = _template_cols(body, partial=True)
    with connection.cursor() as c:
        c.execute("SELECT IS_SYSTEM, SCHEMA_JSON FROM DG_TEMPLATES WHERE TEMPLATE_ID = %s WITH LOCK", [pk])
        r = c.fetchone()
        if r is None:
            return False
        system, old_schema = bool(r[0]), _json(r[1], {})
        if system and set(cols) - {"SORT_NO"}:
            raise Locked("Системийн үндсэн загварыг засах боломжгүй. «Хуулах» товчоор хуулж засна уу.")
        _exists(c, "WORKS", "WORK_ID", cols.get("WORK_IDENT"))
        if "SCHEMA_JSON" in cols and json.loads(cols["SCHEMA_JSON"]) != old_schema:
            c.execute("SELECT COUNT(*) FROM DG_REPORTS WHERE TEMPLATE_IDENT = %s", [pk])
            if c.fetchone()[0]:
                cols["VERSION"] = None  # placeholder: VERSION + 1 below
        if not cols:
            return True
        sets = ", ".join("VERSION = VERSION + 1" if k == "VERSION" else f"{k} = %s" for k in cols)
        values = [v for k, v in cols.items() if k != "VERSION"]
        c.execute(
            f"UPDATE DG_TEMPLATES SET {sets}, MODIFIED_USER = %s WHERE TEMPLATE_ID = %s", [*values, user[:20], pk]
        )
    return True


def delete_template(pk: int) -> str | None:
    """'deleted', 'archived' (it has reports) or None (no such template)."""
    with connection.cursor() as c:
        c.execute("SELECT IS_SYSTEM FROM DG_TEMPLATES WHERE TEMPLATE_ID = %s WITH LOCK", [pk])
        r = c.fetchone()
        if r is None:
            return None
        if r[0]:
            raise Locked("Системийн үндсэн загварыг устгах боломжгүй.")
        c.execute("SELECT COUNT(*) FROM DG_REPORTS WHERE TEMPLATE_IDENT = %s", [pk])
        if c.fetchone()[0]:
            c.execute("UPDATE DG_TEMPLATES SET ISACTIVE = FALSE WHERE TEMPLATE_ID = %s", [pk])
            return "archived"
        c.execute("DELETE FROM DG_TEMPLATES WHERE TEMPLATE_ID = %s", [pk])
        return "deleted"


def duplicate_template(pk: int, user: str) -> int | None:
    t = load_template(pk)
    if t is None:
        return None
    name = f"{t['name']} (хуулбар)"[:100]
    return create_template(
        user,
        {
            "name": name,
            "description": t["description"],
            "kind": t["kind"],
            "schema": t["schema"],
            "work_id": t["work_id"],
            "price": t["price"],
            "duration_min": t["duration_min"],
        },
    )


# ------------------------------------------------------------------------------------------------ reports
REPORT_COLS = (
    "r.REPORT_ID, r.DOC_NO, r.TEMPLATE_IDENT, r.TEMPLATE_VERSION, r.TEMPLATE_NAME, r.BRANCH_IDENT, r.CARS_IDENT, "
    "r.CAR_NO, r.CAR_TEXT, r.MILEAGE, r.CUST_IDENT, r.CUST_NAME, r.PHONE, r.SERVCARD_IDENT, r.BOOKING_IDENT, "
    "r.MECHANIC_IDENT, r.MECHANIC_NAME, r.STATUS, r.SEVERITY, r.SUMMARY, r.RECOMMENDATION, r.FINISHED_DATE, "
    "r.FINISHED_USER, "
    "r.REG_DATE, r.REG_USER, r.MODIFIED_DATE, b.DESCRIPTION"
)
REPORT_KEYS = (
    "id",
    "doc_no",
    "template_id",
    "template_version",
    "template_name",
    "branch_id",
    "car_id",
    "car_no",
    "car_text",
    "mileage",
    "customer_id",
    "customer_name",
    "phone",
    "repair_id",
    "booking_id",
    "mechanic_id",
    "mechanic_name",
    "status",
    "severity",
    "summary",
    "recommendation",
    "finished_at",
    "finished_by",
    "created_at",
    "created_by",
    "modified_at",
    "branch_name",
)
REPORT_FROM = "FROM DG_REPORTS r LEFT JOIN BRANCH b ON b.BRANCH_ID = r.BRANCH_IDENT "


def list_reports(
    day_from: date, day_to: date, plate: str | None, severity: str | None, status: str | None, template: int | None
) -> list[dict[str, Any]]:
    where = ["r.REG_DATE >= %s", "r.REG_DATE < %s"]
    params: list[Any] = [
        datetime.combine(day_from, datetime.min.time()),
        datetime.combine(day_to + timedelta(days=1), datetime.min.time()),
    ]
    if plate:
        where.append("UPPER(r.CAR_NO) LIKE UPPER(CAST(%s AS VARCHAR(20)))")
        params.append(f"%{plate.strip()}%")
    if severity:
        where.append("r.SEVERITY = %s")
        params.append(severity)
    if status:
        where.append("r.STATUS = %s")
        params.append(status)
    if template:
        where.append("r.TEMPLATE_IDENT = %s")
        params.append(template)
    with connection.cursor() as c:
        c.execute(
            f"SELECT FIRST 1000 {REPORT_COLS} {REPORT_FROM} WHERE {' AND '.join(where)} ORDER BY r.REG_DATE DESC",
            params,
        )
        return [dict(zip(REPORT_KEYS, (clean(v) for v in r), strict=True)) for r in c.fetchall()]


def load_report(pk: int) -> dict[str, Any] | None:
    with connection.cursor() as c:
        c.execute(f"SELECT {REPORT_COLS}, r.TEMPLATE_JSON, r.ANSWERS_JSON {REPORT_FROM} WHERE r.REPORT_ID = %s", [pk])
        r = c.fetchone()
    if r is None:
        return None
    d = dict(zip(REPORT_KEYS, (clean(v) for v in r[:-2]), strict=True))
    d["schema"] = _json(r[-2], {"sections": []})
    d["answers"] = _json(r[-1], {})
    d["auto_severity"] = auto_severity(d["schema"], d["answers"])
    d["progress"] = progress(d["schema"], d["answers"])
    return d


def _report_cols(c: Any, body: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """The columns a create or a draft update may set (everything but the template)."""
    cols: dict[str, Any] = {}
    if "answers" in body:
        cols["ANSWERS_JSON"] = _dump(validate_answers(schema, body.get("answers"), require=False))
    for key, col, size, label in (
        ("car_no", "CAR_NO", 8, "Улсын дугаар"),
        ("car_text", "CAR_TEXT", 80, "Машин"),
        ("customer_name", "CUST_NAME", 80, "Харилцагч"),
        ("phone", "PHONE", 30, "Утас"),
        ("summary", "SUMMARY", 800, "Дүгнэлт"),
        ("recommendation", "RECOMMENDATION", 800, "Зөвлөмж"),
    ):
        if key in body:
            cols[col] = _str(body.get(key), size, label)
    if cols.get("CAR_NO"):
        cols["CAR_NO"] = cols["CAR_NO"].upper()
    if "mileage" in body:
        cols["MILEAGE"] = _int(body.get("mileage"), "Гүйлт", 0, 9_999_999)
    if "severity" in body:
        sev = body.get("severity") or None
        if sev is not None and sev not in SEVERITIES:
            raise DiagError("Дүгнэлтийн түвшин буруу байна.")
        cols["SEVERITY"] = sev
    for key, col, table, pk in (
        ("branch_id", "BRANCH_IDENT", "BRANCH", "BRANCH_ID"),
        ("car_id", "CARS_IDENT", "CARS", "CARS_ID"),
        ("customer_id", "CUST_IDENT", "CUSTOMER", "CUST_ID"),
        ("repair_id", "SERVCARD_IDENT", "SERVCARDS", "SERVCARD_ID"),
        ("booking_id", "BOOKING_IDENT", "OB_BOOKINGS", "BOOKING_ID"),
    ):
        if key in body:
            cols[col] = _int(body.get(key), key)
            _exists(c, table, pk, cols[col])
    if "mechanic_id" in body:
        mech = _int(body.get("mechanic_id"), "Засварчин")
        cols["MECHANIC_IDENT"], cols["MECHANIC_NAME"] = mech, None
        if mech is not None:
            c.execute("SELECT DESCRIPTION FROM CUSTOMER WHERE CUST_ID = %s", [mech])
            m = c.fetchone()
            if m is None:
                raise DiagError("Ийм засварчин олдсонгүй.")
            cols["MECHANIC_NAME"] = str(m[0] or "").strip()[:80] or None
    if "mechanic_name" in body and not cols.get("MECHANIC_IDENT"):
        cols["MECHANIC_NAME"] = _str(body.get("mechanic_name"), 80, "Засварчин")
    # A plate MACS already knows: link the car (and its owner when none was chosen).
    if cols.get("CAR_NO") and not cols.get("CARS_IDENT"):
        c.execute("SELECT FIRST 1 CARS_ID, REQCUST_IDENT FROM CARS WHERE UPPER(CAR_NO) = %s", [cols["CAR_NO"]])
        found = c.fetchone()
        if found:
            cols["CARS_IDENT"] = found[0]
            if found[1] and not cols.get("CUST_IDENT"):
                cols["CUST_IDENT"] = found[1]
    return cols


def create_report(user: str, body: dict[str, Any]) -> int:
    template = _int(body.get("template_id"), "Загвар")
    if template is None:
        raise DiagError("Загвар сонгоно уу.")
    with connection.cursor() as c:
        c.execute("SELECT NAME, VERSION, SCHEMA_JSON, ISACTIVE FROM DG_TEMPLATES WHERE TEMPLATE_ID = %s", [template])
        t = c.fetchone()
        if t is None:
            raise DiagError("Ийм загвар олдсонгүй.")
        if not t[3]:
            raise DiagError("Энэ загвар архивлагдсан байна.")
        schema = _json(t[2], {"sections": []})
        cols = _report_cols(c, body, schema)
        if not (cols.get("CAR_NO") or cols.get("CAR_TEXT") or cols.get("CARS_IDENT")):
            raise DiagError("Улсын дугаар эсвэл машины мэдээлэл оруулна уу.")
        c.execute("SELECT GEN_ID(GEN_DG_REPORTS_ID, 1) FROM RDB$DATABASE")
        pk = int(c.fetchone()[0])
        row = {
            "REPORT_ID": pk,
            "TEMPLATE_IDENT": template,
            "TEMPLATE_VERSION": t[1],
            "TEMPLATE_NAME": str(t[0]).strip(),
            "TEMPLATE_JSON": _dump(schema),
            "REG_USER": user[:20],
            **cols,
        }
        c.execute(
            f"INSERT INTO DG_REPORTS ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})", list(row.values())
        )
    return pk


def _draft(c: Any, pk: int) -> dict[str, Any] | None:
    c.execute(
        "SELECT STATUS, TEMPLATE_JSON, ANSWERS_JSON, SEVERITY FROM DG_REPORTS WHERE REPORT_ID = %s WITH LOCK", [pk]
    )
    r = c.fetchone()
    if r is None:
        return None
    if str(r[0]).strip() != "draft":
        raise Locked("Дууссан оношилгоог засах боломжгүй.")
    return {"schema": _json(r[1], {"sections": []}), "answers": _json(r[2], {}), "severity": r[3]}


def update_report(pk: int, user: str, body: dict[str, Any]) -> bool:
    with connection.cursor() as c:
        d = _draft(c, pk)
        if d is None:
            return False
        cols = _report_cols(c, body, d["schema"])
        if cols:
            cols["MODIFIED_USER"] = user[:20]
            c.execute(
                f"UPDATE DG_REPORTS SET {', '.join(f'{k} = %s' for k in cols)} WHERE REPORT_ID = %s",
                [*cols.values(), pk],
            )
    return True


def finish_report(pk: int, user: str, body: dict[str, Any]) -> bool:
    """Saves what is sent, checks the required items and closes the report."""
    with connection.cursor() as c:
        d = _draft(c, pk)
        if d is None:
            return False
        cols = _report_cols(c, body, d["schema"])
        answers = json.loads(cols["ANSWERS_JSON"]) if "ANSWERS_JSON" in cols else d["answers"]
        validate_answers(d["schema"], answers, require=True)
        severity = cols.get("SEVERITY", d["severity"]) or auto_severity(d["schema"], answers)
        cols.update({"SEVERITY": severity, "STATUS": "done", "FINISHED_USER": user[:20], "MODIFIED_USER": user[:20]})
        c.execute(
            f"UPDATE DG_REPORTS SET {', '.join(f'{k} = %s' for k in cols)} WHERE REPORT_ID = %s", [*cols.values(), pk]
        )
    return True


def delete_report(pk: int) -> bool:
    with connection.cursor() as c:
        if _draft(c, pk) is None:
            return False
        c.execute("DELETE FROM DG_REPORTS WHERE REPORT_ID = %s", [pk])
    return True
