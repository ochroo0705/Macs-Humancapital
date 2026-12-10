"""Saving the configuration window (car_cfg.pas «Хадгалах», btnPostClick) to MACS.

  Үндсэн / Бусад     INFO, the columns the window binds (car_cfg.dfm), in one UPDATE (INFO has one row)
  Advanced           MACS_OPTIONS 3001-3007 (dm1.SaveMacsOption); a user list is saved only while its switch is on
  Pictures           INFO.PIC1 / PIC2 (TcxDBImage, TdxSmartImage: the image file's bytes as they are)

The account pickers offer what the desktop's lookups do: income accounts are ACCOUNT_TYPE 51 (qryIncAcc), the
settlement and receivable accounts 12 or 31 (qryAcc), the expense accounts 70 (qryExpenseAcc), the discount account
any account (qryDiscAcc); «Ажил <-> Бараа» is an ITEM with ITEMTYP 10 (qryOtherItem). Asset accounts, printers and the
form mode stay per machine (the Windows registry / an INI file on the desktop, the browser here).
"""

import base64
import binascii
from typing import Any

from django.db import connection

from autoservice.program_settings import SHOPS


class SettingsError(ValueError):
    """The request cannot be saved; the message is shown to the user."""


ACCOUNT_SIZE = 12  # INFO char(48) bytes, UTF-8
SEGMENT_SIZE = 8  # INFO.*_SEGMENT char(32)
MEMO_SIZE = 100  # NAKLAD_TXT / AKT_TXT varchar(400)
PICTURE_LIMIT = 2 * 1024 * 1024
LOCK_LIMIT = 86_400

# shop key in the body -> (INFO column suffix, label, account types allowed; () = any)
SHOP_ACCOUNTS = {
    "income_account": ("INCACC", "Орлогын данс", ("51",)),
    "other_income_account": ("OTHERINCACC", "Бусад орлогын данс", ("51",)),
    "receivable_account": ("ACCRP", "Авлагын данс", ("12", "31")),
    "settlement_account": ("ACC", "Тооцооны данс", ("12", "31")),
    "discount_account": ("DISCACC", "Хөнгөлөлтийн данс", ()),
    "expense_account": ("EXPACC", "Дотоод зардал данс", ("70",)),
}
# the item of «Ажил <-> Бараа», per shop
SHOP_ITEM = {"agg": "ITEM_IDENT", "body": "ITEM2_IDENT"}

# MACS_OPTIONS as dm.pas names them: key -> (OPTION_ID, IDENT, COMMENT)
OPTIONS = {
    "register_sales": (3001, "CARSERVICE_SERVTRANS", "Автосервисийн програмд борлуулалт шууд бүртгэх"),
    "teller_module": (3002, "CARSERVICE_TELLERMODULE", "Автосервисийн програмд теллерийн стандарт хайлт харуулах"),
    "edit_price": (3003, "CARSERVICE_EDITPRICE", "Автосервисийн програмд борлуулалтын үнийг засах эсэх"),
    "use_bank_account": (3005, "CARSERVICE_USEBANKACC", "Орлого бүртгэхдээ төлбөрийн хэлбэрт тохируулсан данс ашиглах"),
    "edit_discount": (3006, "CARSERVICE_EDITDISCOUNT", "Автосервисийн програмд хөнгөлөлтийн хувийг засах эсэх"),
}
USER_OPTIONS = {  # the list, and the switch it belongs to
    "price_users": (
        3004,
        "CARSERVICE_EDITPRICE_USERS",
        "Автосервисийн програмд борлуулалтын үнийг засах хэрэглэгчдийн жагсаалт",
        "edit_price",
    ),
    "discount_users": (
        3007,
        "CARSERVICE_EDITDISC_USERS",
        "Автосервисийн програмд хөнгөлөлтийн хувийг засах хэрэглэгчдийн жагсаалт",
        "edit_discount",
    ),
}


def _text(value: Any, label: str, size: int) -> str | None:
    s = "" if value is None else str(value).strip()
    if len(s) > size:
        raise SettingsError(f"«{label}» хэт урт байна ({size} тэмдэгтээс ихгүй).")
    return s or None


def _int(value: Any, label: str, low: int, high: int) -> int | None:
    if value in (None, ""):
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise SettingsError(f"«{label}» тоо байх ёстой.") from None
    if not low <= n <= high:
        raise SettingsError(f"«{label}» {low}-{high} хооронд байх ёстой.")
    return n


def _account(c: Any, value: Any, label: str, types: tuple[str, ...]) -> str | None:
    code = _text(value.get("number") if isinstance(value, dict) else value, label, ACCOUNT_SIZE)
    if code is None:
        return None
    c.execute("SELECT ACCOUNT_TYPE FROM ACCOUNT WHERE ACCNO = %s", [code])
    row = c.fetchone()
    if row is None:
        raise SettingsError(f"«{label}»: {code} данс олдсонгүй.")
    if types and str(row[0]).strip() not in types:
        raise SettingsError(f"«{label}»: {code} данс энэ талбарт тохирохгүй ({', '.join(types)} төрлийн данс).")
    return code


def _exists(c: Any, sql: str, pk: int, message: str) -> int:
    c.execute(sql, [pk])
    if c.fetchone() is None:
        raise SettingsError(message)
    return pk


def parse_main(body: dict[str, Any]) -> dict[str, Any]:
    """{INFO column: value} for the keys sent (a key left out keeps its value)."""
    out: dict[str, Any] = {}
    with connection.cursor() as c:
        if "store_account" in body:
            out["STORE_ACC"] = _text(_num(body["store_account"]), "Бараа материалын данс", ACCOUNT_SIZE)
        if "asset_account" in body:
            out["ACC1"] = _text(_num(body["asset_account"]), "Хөрөнгийн данс", ACCOUNT_SIZE)
        if "by_hours" in body:
            out["IS_PEOPLETIME"] = 1 if body["by_hours"] else 0
        if "lock_seconds" in body:
            out["RECLAM_SEC"] = _int(body["lock_seconds"], "Амрах хугацаа /секунд/", 0, LOCK_LIMIT)
        if "act_text" in body:
            out["AKT_TXT"] = _text(body["act_text"], "Акт дээр хэвлэгдэх текст", MEMO_SIZE)
        if "sheet_text" in body:
            out["NAKLAD_TXT"] = _text(body["sheet_text"], "Нарядан дээр хэвлэгдэх текст", MEMO_SIZE)
        shops = body.get("shops") or {}
        if not isinstance(shops, dict):
            raise SettingsError("Тохиргоо буруу байна.")
        for shop, prefix in SHOPS.items():
            s = shops.get(shop)
            if s is None:
                continue
            if not isinstance(s, dict):
                raise SettingsError("Тохиргоо буруу байна.")
            for key, (suffix, label, types) in SHOP_ACCOUNTS.items():
                if key in s:
                    out[f"{prefix}_{suffix}"] = _account(c, s[key], label, types)
            if "customer_id" in s or "customer" in s:
                raw = s.get(
                    "customer_id", (s.get("customer") or {}).get("id") if isinstance(s.get("customer"), dict) else None
                )
                cid = _int(raw, "Харилцагч", 1, 2_000_000_000)
                out[f"{prefix}_CUST"] = cid and _exists(
                    c, "SELECT 1 FROM CUSTOMER WHERE CUST_ID = %s", cid, "«Харилцагч» олдсонгүй."
                )
            if "segment" in s:
                out[f"{prefix}_SEGMENT"] = _text(s["segment"], "Сегмент", SEGMENT_SIZE)
            if "last_number" in s:
                out[f"{prefix}_LASTNUMBER"] = _int(s["last_number"], "Сүүлийн дугаар", 0, 2_000_000_000) or 0
            if "item_id" in s:
                item = _int(s["item_id"], "Ажил <-> Бараа", 1, 2_000_000_000)
                out[SHOP_ITEM[shop]] = item and _exists(
                    c,
                    "SELECT 1 FROM ITEM WHERE ITEM_ID = %s AND ITEMTYP = 10",
                    item,
                    "«Ажил <-> Бараа» олдсонгүй.",
                )
    if not out:
        raise SettingsError("Өөрчлөх утга алга.")
    return out


def _num(value: Any) -> Any:
    return value.get("number") if isinstance(value, dict) else value


def save_main(data: dict[str, Any]) -> None:
    sets = ", ".join(f"{col} = %s" for col in data)
    with connection.cursor() as c:
        c.execute(f"UPDATE INFO SET {sets}", list(data.values()))  # noqa: S608 - constant column names


def item_choices() -> list[dict[str, Any]]:
    """qryOtherItem: the items «Ажил <-> Бараа» may name."""
    with connection.cursor() as c:
        c.execute(
            "SELECT ITEM_ID, DESCRIPTION, BARCODE FROM ITEM WHERE ITEMTYP = 10 ORDER BY DESCRIPTION, BARCODE, ITEM_ID"
        )
        return [
            {"id": r[0], "name": (r[1] or "").strip(), "barcode": (r[2] or "").strip() or None} for r in c.fetchall()
        ]


def shop_items() -> dict[str, int | None]:
    with connection.cursor() as c:
        c.execute("SELECT ITEM_IDENT, ITEM2_IDENT FROM INFO")
        row = c.fetchone() or (None, None)
    return {"agg": row[0], "body": row[1]}


def accounts(kind: str) -> list[dict[str, str]]:
    """The account pickers: income (51), settlement (12, 31), expense (70) or all."""
    types = {"income": ("51",), "settlement": ("12", "31"), "expense": ("70",), "all": ()}.get(kind)
    if types is None:
        raise SettingsError("Дансны төрөл буруу байна.")
    where = f" WHERE ACCOUNT_TYPE IN ({', '.join(['%s'] * len(types))})" if types else ""
    with connection.cursor() as c:
        c.execute(f"SELECT ACCNO, DESCRIPTION FROM ACCOUNT{where} ORDER BY ACCNO", list(types))  # noqa: S608
        return [{"number": (r[0] or "").strip(), "name": (r[1] or "").strip()} for r in c.fetchall()]


# ---------- Advanced (MACS_OPTIONS) ----------


def _set_option(c: Any, option_id: int, ident: str, comment: str, value: str) -> None:
    c.execute("UPDATE MACS_OPTIONS SET VAL = %s WHERE OPTION_ID = %s", [value, option_id])
    if not c.rowcount:
        c.execute(
            "INSERT INTO MACS_OPTIONS (OPTION_ID, IDENT, COMMENT, VAL) VALUES (%s, %s, %s, %s)",
            [option_id, ident, comment, value],
        )


def parse_advanced(body: dict[str, Any]) -> dict[str, Any]:
    raw = body.get("options")
    if not isinstance(raw, dict):
        raise SettingsError("Тохиргоо буруу байна.")
    options = {key: bool(raw.get(key)) for key in OPTIONS}
    with connection.cursor() as c:
        c.execute("SELECT USER_NAME FROM SECURITY")
        known = {str(u).strip().lower(): str(u).strip() for (u,) in c.fetchall()}
    lists: dict[str, list[str]] = {}
    for key in USER_OPTIONS:
        names = body.get(key) or []
        if not isinstance(names, list):
            raise SettingsError("Хэрэглэгчдийн жагсаалт буруу байна.")
        out = []
        for n in names:
            name = known.get(str(n).strip().lower())
            if name is None:
                raise SettingsError(f"«{n}» хэрэглэгч олдсонгүй.")
            if name not in out:
                out.append(name)
        lists[key] = out
    return {"options": options, **lists}


def save_advanced(data: dict[str, Any]) -> None:
    """btnPostClick: every switch as 'True' / 'False'; a user list only while its switch is on."""
    with connection.cursor() as c:
        for key, (option_id, ident, comment) in OPTIONS.items():
            _set_option(c, option_id, ident, comment, "True" if data["options"][key] else "False")
        for key, (option_id, ident, comment, switch) in USER_OPTIONS.items():
            if data["options"][switch]:
                _set_option(c, option_id, ident, comment, ",".join(data[key]))


# ---------- pictures ----------

PICTURE_COLUMN = {1: "PIC1", 2: "PIC2"}
SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF8", "image/gif"),
    (b"BM", "image/bmp"),
)


def picture_type(data: bytes) -> str | None:
    return next((t for sig, t in SIGNATURES if data.startswith(sig)), None)


def picture(n: int) -> bytes | None:
    with connection.cursor() as c:
        c.execute(f"SELECT {PICTURE_COLUMN[n]} FROM INFO")  # noqa: S608 - constant column
        row = c.fetchone()
    value = row[0] if row else None
    if value is None:
        return None
    return bytes(value.read() if hasattr(value, "read") else value)


def parse_picture(body: dict[str, Any]) -> bytes | None:
    """{data: base64 or a data: URL} -> the bytes; {data: null} clears the picture."""
    raw = body.get("data")
    if raw in (None, ""):
        return None
    s = str(raw)
    if s.startswith("data:"):
        s = s.split(",", 1)[-1]
    try:
        data = base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError):
        raise SettingsError("Зураг буруу байна.") from None
    if len(data) > PICTURE_LIMIT:
        raise SettingsError("Зураг 2 MB-аас том байж болохгүй.")
    if picture_type(data) is None:
        raise SettingsError("Зөвхөн PNG, JPEG, GIF, BMP зураг оруулна.")
    return data


def save_picture(n: int, data: bytes | None) -> None:
    with connection.cursor() as c:
        c.execute(f"UPDATE INFO SET {PICTURE_COLUMN[n]} = %s", [data])  # noqa: S608 - constant column


# ---------- user accounts (UserAcc.pas) ----------

# body key (as registry "user-accounts" names it) -> (SECURITY column, label, account types; () = any)
USER_ACCOUNTS = {
    **{
        f"{shop}_{key}": (f"{prefix}_{col}", f"{title}: {label}", types)
        for shop, prefix, title in (("agg", "AGGREG", "Агрегат"), ("body", "KUZOV", "Кузов"))
        for key, col, label, types in (
            ("income", "INCACC", "Орлогын данс", ()),
            ("other_income", "OTHERINCACC", "Бусад орлогын данс", ()),
            ("receivable", "ACCRP", "Авлагын данс", ("12", "31")),  # qryAcc
            ("settlement", "ACC", "Тооцооны данс", ("12", "31")),
            ("discount", "DISCACC", "Хөнгөлөлтийн данс", ()),
        )
    },
    "pay_cash": ("AGR_DBACC1", "Бэлэн мөнгө (дебет)", ()),
    "pay_bank": ("AGR_DBACC2", "Банк (дебет)", ()),
    "pay_credit": ("AGR_CRACC", "Кредит данс", ()),
}
USER_CUSTOMERS = {
    "agg_customer_id": ("AGGREG_CUST", "Агрегат: Харилцагч"),
    "body_customer_id": ("KUZOV_CUST", "Кузов: Харилцагч"),
    "pay_customer_id": ("AGR_CRCUST", "Кредит харилцагч"),
}


def parse_user_accounts(body: dict[str, Any]) -> dict[str, Any]:
    """{SECURITY column: value} for the keys sent; accounts and customers must exist."""
    out: dict[str, Any] = {}
    with connection.cursor() as c:
        for key, (col, label, types) in USER_ACCOUNTS.items():
            if key in body:
                out[col] = _account(c, body[key], label, types)
        for key, (col, label) in USER_CUSTOMERS.items():
            if key in body:
                cid = _int(body[key], label, 1, 2_000_000_000)
                out[col] = cid and _exists(c, "SELECT 1 FROM CUSTOMER WHERE CUST_ID = %s", cid, f"«{label}» олдсонгүй.")
    if not out:
        raise SettingsError("Өөрчлөх утга алга.")
    return out


def save_user_accounts(username: str, data: dict[str, Any]) -> bool:
    """Only the account columns of an existing login: adding or deleting a login is not done from here."""
    sets = ", ".join(f"{col} = %s" for col in data)
    with connection.cursor() as c:
        c.execute(
            f"UPDATE SECURITY SET {sets} WHERE UPPER(USER_NAME) = UPPER(%s)",  # noqa: S608 - constant columns
            [*data.values(), username],
        )
        return bool(c.rowcount)
