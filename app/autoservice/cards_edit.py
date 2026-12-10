"""Saving discount cards the way the desktop's windows do.

  DIS_CARD                 NewDiscountCustomer.pas / DiscountCustomer.pas (qryDiscardBeforePost, NewRecord, Delete)
  DISCOUNT_TRANS           incrementKartBonus.pas «Бонус оноо нэмж олгох»: a row with NB (the amount), only for a
                           bonus collecting card (DCODE -1, DiscountCustomer.Action1Execute)
  DISCOUNT_PERCENT         the «Интервал» tab of the card window: MINVALUE, MAXVALUE, DPERCENT
  DIS_CARD_CONFIG(+_DETAIL, _ITEMS)   discountAmount_Configs.pas «Хөнгөлөлтийн картын тохиргоо»

Ids come from the generators the desktop calls (GetID('SP_GEN_...') reads GEN_ID(GEN_..., 1)).
"""

from datetime import date, datetime
from typing import Any

from django.db import IntegrityError, connection, transaction

from autoservice.cards import TYPES
from autoservice.teller_catalog import next_id


class CardError(ValueError):
    """The request cannot be saved; the message is shown to the user."""


VOUCHER = -3  # dctVaucher
BONUS = -1  # dctBonus
BY_MONEY = -4  # dctByMoney: the only type with a limit setting (LGroupDiscardConfig)
NO_CONFIG = -1  # qryDisc_Config's «Хязгаарлахгүй»

# body key -> (DIS_CARD column, label, size in characters)
TEXTS = {
    "card_no": ("CARDNO", "Картын дугаар", 20),
    "owner": ("OWNERNAME", "Эзэмшигч", 80),
    "partner": ("WITHOWNER", "Хамт эзэмшигч", 200),
    "register": ("REGISTERNO", "Регистрийн дугаар", 20),
    "phone": ("PHONENUMBER", "Утас", 50),
    "plate": ("CAR_NO", "Улсын дугаар", 8),
    "security_code": ("SECURITY_CODE", "Нууц код", 4),
}
MONEY = {
    "percent": ("DISCOUNT_PERCENT", "Хөнгөлөлтийн хувь"),
    "opening": ("CUST_C1", "Бонус онооны эхний үлдэгдэл"),
    "opening_bonus": ("CUST_C2", "Эхний үлдэгдэл"),
}
LIMIT_TYPES = (0, 1, 2)  # DIS_CARD_CONFIG_DETAIL.DTYPE (discountAmount_Configs.dfm tvDetailDTYPE)


def _text(value: Any, label: str, size: int) -> str | None:
    s = "" if value is None else str(value).strip()
    if len(s) > size:
        raise CardError(f"«{label}» хэт урт байна ({size} тэмдэгтээс ихгүй).")
    return s or None


def _number(value: Any, label: str, low: float = 0, high: float = 1e12) -> float:
    if value in (None, ""):
        return 0.0
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise CardError(f"«{label}» тоо байх ёстой.") from None
    if not low <= n <= high:
        raise CardError(f"«{label}» буруу байна.")
    return n


def _day(value: Any, label: str) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise CardError(f"«{label}» огноо YYYY-MM-DD хэлбэртэй байх ёстой.") from None


def card_types() -> list[dict[str, Any]]:
    """qryheader of NewDiscountCustomer: the four built-in types and the DISCOUNT_HEADER rows of DISCOUNTTYPE 9."""
    with connection.cursor() as c:
        c.execute(
            "SELECT DCODE, DESCRIPTION FROM DISCOUNT_HEADER WHERE DESCRIPTION IS NOT NULL AND DISCOUNTTYPE = 9 "
            "ORDER BY DCODE DESC"
        )
        headers = [{"dcode": int(r[0]), "name": str(r[1]).strip()} for r in c.fetchall()]
    return [*headers, *({"dcode": k, "name": v} for k, v in TYPES.items())]


def _dcode(c: Any, value: Any) -> int:
    try:
        dcode = int(value)
    except (TypeError, ValueError):
        raise CardError("Картын төрлийг сонгоно уу.") from None
    if dcode in TYPES:
        return dcode
    c.execute("SELECT 1 FROM DISCOUNT_HEADER WHERE DCODE = %s AND DISCOUNTTYPE = 9", [dcode])
    if c.fetchone() is None:
        raise CardError("Картын төрөл олдсонгүй.")
    return dcode


def parse_card(c: Any, body: dict[str, Any], pk: int | None) -> dict[str, Any]:
    out: dict[str, Any] = {"DCODE": _dcode(c, body.get("dcode"))}
    for key, (col, label, size) in TEXTS.items():
        if key in body or pk is None:
            out[col] = _text(body.get(key), label, size)
    for key, (col, label) in MONEY.items():
        if key in body or pk is None:
            out[col] = _number(body.get(key), label, 0, 100 if key == "percent" else 1e12)
    if "issued" in body or pk is None:
        out["VALID_SINCE"] = _day(body.get("issued"), "Олгосон огноо") or date.today()
    if "valid_days" in body or pk is None:
        out["VALID_DAYS"] = int(_number(body.get("valid_days"), "Хүчинтэй хоног", 0, 1_000_000))
    if "expires" in body or pk is None:
        out["EXPIRE_DATE"] = _day(body.get("expires"), "Дуусах огноо")
    if "config_id" in body or pk is None:
        raw = body.get("config_id")
        cfg = None if raw in (None, "", NO_CONFIG) else int(_number(raw, "Хязгаарлалт", 1, 2e9))
        if cfg is not None:
            c.execute("SELECT 1 FROM DIS_CARD_CONFIG WHERE ID = %s", [cfg])
            if c.fetchone() is None:
                raise CardError("«Хязгаарлалт» олдсонгүй.")
        out["CONFIG_IDENT"] = cfg if out["DCODE"] == BY_MONEY else None
    if "customer_id" in body:
        cid = body.get("customer_id")
        out["CUST_IDENT"] = None if cid in (None, "") else int(_number(cid, "Харилцагч", 1, 2e9))
    # qryDiscardBeforePost
    if not out.get("CARDNO", "x" if pk else None):
        raise CardError("Картын дугаарыг оруулна уу.")
    if "CARDNO" in out:
        c.execute("SELECT 1 FROM DIS_CARD WHERE TRIM(CARDNO) = %s AND DISCOUNT_CARD <> %s", [out["CARDNO"], pk or 0])
        if c.fetchone():
            raise CardError("Картын дугаар давхардаж байна")
    if out["DCODE"] == VOUCHER:
        expires = out.get("EXPIRE_DATE", "keep")
        if expires == "keep" and pk:
            c.execute("SELECT EXPIRE_DATE FROM DIS_CARD WHERE DISCOUNT_CARD = %s", [pk])
            row = c.fetchone()
            expires = row[0] if row else None
        if expires is None:
            raise CardError("Хүчинтэй хугацааг оруулна уу!!!")
    return out


def save_card(body: dict[str, Any], pk: int | None = None) -> int:
    with connection.cursor() as c:
        if pk is not None:
            c.execute("SELECT 1 FROM DIS_CARD WHERE DISCOUNT_CARD = %s", [pk])
            if c.fetchone() is None:
                raise LookupError
        data = parse_card(c, body, pk)
        if pk is None:
            pk = next_id(c, "GEN_DIS_CARD_ID")
            data = {"DISCOUNT_CARD": pk, **data}
            cols = ", ".join(data)
            c.execute(
                f"INSERT INTO DIS_CARD ({cols}) VALUES ({', '.join(['%s'] * len(data))})",  # noqa: S608 - constants
                list(data.values()),
            )
        else:
            sets = ", ".join(f"{col} = %s" for col in data)
            c.execute(
                f"UPDATE DIS_CARD SET {sets} WHERE DISCOUNT_CARD = %s",  # noqa: S608 - constant columns
                [*data.values(), pk],
            )
    return pk


def delete_card(pk: int) -> None:
    """qryDiscardRecordDelete: no check of its own, so a card with usage stops at FK_DISCOUNT_TRANS_1 as on the
    desktop; DIS_CARD_AD0 logs the deletion (SAVE_DELETEDRECORD)."""
    with connection.cursor() as c:
        try:
            with transaction.atomic():
                c.execute("DELETE FROM DIS_CARD WHERE DISCOUNT_CARD = %s", [pk])
        except IntegrityError:
            raise CardError("Энэ картаар гүйлгээ хийгдсэн тул устгах боломжгүй.") from None
        if not c.rowcount:
            raise LookupError


def add_bonus(pk: int, body: dict[str, Any]) -> int:
    """incrementKartBonus: a DISCOUNT_TRANS row with the amount in NB and the rest 0."""
    amount = _number(body.get("amount"), "Үнийн дүн", -1e12, 1e12)
    if not amount:
        raise CardError("Онооны дүнг оруулна уу.")
    when = body.get("date")
    stamp = datetime.combine(_day(when, "Огноо"), datetime.now().time()) if when else datetime.now()
    with connection.cursor() as c:
        c.execute("SELECT DCODE FROM DIS_CARD WHERE DISCOUNT_CARD = %s", [pk])
        row = c.fetchone()
        if row is None:
            raise LookupError
        if int(row[0] or 0) != BONUS:
            raise CardError("Бонус оноо зөвхөн бонус цуглуулах картад нэмнэ.")
        tid = next_id(c, "GEN_DISCOUNT_TRANS_ID")
        c.execute(
            "INSERT INTO DISCOUNT_TRANS (DTRANS_ID, DISCOUNT_CARD, NB, HAD, BBD, HB, DPERCENT, DDATE) "
            "VALUES (%s, %s, %s, 0, 0, 0, 0, %s)",
            [tid, pk, amount, stamp],
        )
    return tid


# ---------- DISCOUNT_PERCENT ----------


def parse_interval(body: dict[str, Any]) -> list[Any]:
    low = _number(body.get("min"), "Доод дүн")
    high = _number(body.get("max"), "Дээд дүн")
    percent = _number(body.get("percent"), "Хувь", 0, 100)
    if high and high < low:
        raise CardError("Дээд дүн доод дүнгээс бага байна.")
    return [low, high, percent]


def save_interval(body: dict[str, Any], pk: int | None = None) -> int:
    values = parse_interval(body)
    with connection.cursor() as c:
        if pk is None:
            pk = next_id(c, "GEN_DISCOUNT_PERCENT_ID")
            c.execute(
                "INSERT INTO DISCOUNT_PERCENT (DISC_PERCENT_ID, MINVALUE, MAXVALUE, DPERCENT) VALUES (%s, %s, %s, %s)",
                [pk, *values],
            )
        else:
            c.execute(
                "UPDATE DISCOUNT_PERCENT SET MINVALUE = %s, MAXVALUE = %s, DPERCENT = %s WHERE DISC_PERCENT_ID = %s",
                [*values, pk],
            )
            if not c.rowcount:
                raise LookupError
    return pk


def delete_interval(pk: int) -> None:
    with connection.cursor() as c:
        c.execute("DELETE FROM DISCOUNT_PERCENT WHERE DISC_PERCENT_ID = %s", [pk])
        if not c.rowcount:
            raise LookupError


# ---------- DIS_CARD_CONFIG ----------


def save_config(body: dict[str, Any], pk: int | None = None) -> int:
    """The header (a name); every id comes from SP_GEN_DIS_CARD_ID as in qryHeaderNewRecord."""
    name = _text(body.get("name"), "Тохиргооны нэр", 80)
    if not name:
        raise CardError("Тохиргооны нэрийг оруулна уу.")
    with connection.cursor() as c:
        if pk is None:
            pk = next_id(c, "GEN_DIS_CARD_ID")
            c.execute("INSERT INTO DIS_CARD_CONFIG (ID, DESCRIPTION) VALUES (%s, %s)", [pk, name])
        else:
            c.execute("UPDATE DIS_CARD_CONFIG SET DESCRIPTION = %s WHERE ID = %s", [name, pk])
            if not c.rowcount:
                raise LookupError
    return pk


def delete_config(pk: int) -> None:
    with connection.cursor() as c:
        c.execute("SELECT 1 FROM DIS_CARD WHERE CONFIG_IDENT = %s ROWS 1", [pk])
        if c.fetchone():
            raise CardError("Энэ тохиргоог карт ашиглаж байгаа тул устгах боломжгүй.")
        c.execute(
            "DELETE FROM DIS_CARD_CONFIG_ITEMS WHERE DETAIL_IDENT IN "
            "(SELECT ID FROM DIS_CARD_CONFIG_DETAIL WHERE CONFIG_IDENT = %s)",
            [pk],
        )
        c.execute("DELETE FROM DIS_CARD_CONFIG_DETAIL WHERE CONFIG_IDENT = %s", [pk])
        c.execute("DELETE FROM DIS_CARD_CONFIG WHERE ID = %s", [pk])
        if not c.rowcount:
            raise LookupError


def add_store(pk: int, body: dict[str, Any]) -> int:
    """btnAddClick: a shop once per setting, its type, amount and «Өдөрт нэг л удаа ашиглана»."""
    shop = int(_number(body.get("store_id"), "Дэлгүүрийн ID", 1, 2e9))
    try:
        kind = int(body.get("type", 0))
    except (TypeError, ValueError):
        kind = -1
    if kind not in LIMIT_TYPES:
        raise CardError("Төрлийг сонгоно уу.")
    amount = _number(body.get("amount"), "Мөнгөн дүн")
    with connection.cursor() as c:
        c.execute("SELECT 1 FROM DIS_CARD_CONFIG WHERE ID = %s", [pk])
        if c.fetchone() is None:
            raise LookupError
        c.execute("SELECT 1 FROM DIS_CARD_CONFIG_DETAIL WHERE CONFIG_IDENT = %s AND SHOPID = %s", [pk, shop])
        if c.fetchone():
            raise CardError("Дэлгүүр жагсаалтад нэмэгдсэн байна.")
        did = next_id(c, "GEN_DIS_CARD_ID")
        c.execute(
            "INSERT INTO DIS_CARD_CONFIG_DETAIL (ID, CONFIG_IDENT, DTYPE, AMOUNT, SHOPID, USEONE) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            [did, pk, kind, amount, shop, 1 if body.get("daily") else 0],
        )
    return did


def delete_store(detail: int) -> None:
    with connection.cursor() as c:
        c.execute("DELETE FROM DIS_CARD_CONFIG_ITEMS WHERE DETAIL_IDENT = %s", [detail])
        c.execute("DELETE FROM DIS_CARD_CONFIG_DETAIL WHERE ID = %s", [detail])
        if not c.rowcount:
            raise LookupError


def add_good(detail: int, body: dict[str, Any]) -> int:
    """The goods grid (cxGrid3) is open only for a shop of type 1 (tblDetailAfterScroll)."""
    ref = int(_number(body.get("ref"), "Бараа", 1, 2e9))
    with connection.cursor() as c:
        c.execute("SELECT DTYPE FROM DIS_CARD_CONFIG_DETAIL WHERE ID = %s", [detail])
        row = c.fetchone()
        if row is None:
            raise LookupError
        if int(row[0] or 0) != 1:
            raise CardError("Бараа зөвхөн «Зөвхөн сонгосон бараануудаас нэгийг үнэгүй» төрөлд нэмнэ.")
        c.execute("SELECT 1 FROM ITEM WHERE ITEMNAME_IDENT = %s ROWS 1", [ref])
        if c.fetchone() is None:
            raise CardError("Бараа олдсонгүй.")
        c.execute("SELECT 1 FROM DIS_CARD_CONFIG_ITEMS WHERE DETAIL_IDENT = %s AND ITEMNAME_IDENT = %s", [detail, ref])
        if c.fetchone():
            raise CardError("Бараа жагсаалтад нэмэгдсэн байна.")
        iid = next_id(c, "GEN_DIS_CARD_ID")
        c.execute(
            "INSERT INTO DIS_CARD_CONFIG_ITEMS (ID, ITEMNAME_IDENT, DETAIL_IDENT) VALUES (%s, %s, %s)",
            [iid, ref, detail],
        )
    return iid


def delete_good(detail: int, ref: int) -> None:
    with connection.cursor() as c:
        c.execute("DELETE FROM DIS_CARD_CONFIG_ITEMS WHERE DETAIL_IDENT = %s AND ITEMNAME_IDENT = %s", [detail, ref])
        if not c.rowcount:
            raise LookupError
