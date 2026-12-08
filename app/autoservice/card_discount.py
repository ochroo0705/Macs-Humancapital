"""A discount card on an aggregate repair card, as the desktop's «Хөнгөлөлтийн карт» (F9) window does it
(DiscountEnter.pas; order_aggreg.pas:4562 btnDisCardClick, 4743 mnDiscountDelClick).

Applying a card writes, in one transaction:
  * one DISCOUNT_TRANS row for the card and the repair card (bonus, stepped and money-amount cards only): the amount
    bought (HAD), the amount bonus is counted on (BBD), the bonus added (NB) and used (HB), the percent, the day, the
    card number and the shop (btnOKClick:272-309);
  * one percent on every work line (SERVJOBS.DISC_PERCENT), and on every part line (SERV_TRANS.DISCOUNT) when parts
    are entered on cards (option 3001), with the prices after discount worked out again (CARD_PERCENT is left as it is,
    as the desktop leaves it);
  * the card on the repair card: SERVCARDS.DISCOUNT_CARD and DISC_PERCENT.
Taking it off sets the percents back to 0, deletes the DISCOUNT_TRANS row and clears the card. While a card is on, the
«Хөнгөлөлт» button is off (order_aggreg.pas:4599, 4878); the lines may still be edited.

The amounts are those of CALC_SERVCARDBAL before any discount (WTOTAL + MATTOTAL), as the desktop takes them. Body
cards have no such window in the desktop program (order_kuzov), so they are refused.

What the desktop takes from the workstation's POS options (CASHIER_CONFIG, CheckPosOption) is read from the same
table: the shop number (Shopid, default 100) and whether the card's code is asked (UseSecurityCode). Settings may fix
them: AUTOSERVICE_SHOP_ID. Deliberately stricter than the desktop: the code (when asked) and the card's expiry are
checked for every card type; the desktop skips the expiry once a code is typed and the code for cards of a discount
header (DiscountEnter.pas:453-470).
"""

import json
import math
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from django.conf import settings
from django.db import connection

from autoservice import line_checks, pricing
from autoservice.quotes import _insert
from autoservice.repairs import AGGREGATE, FINISHED, RepairError, RepairLocked, _status, _text

BONUS, STEPPED, VOUCHER, MONEY = -1, -2, -3, -4  # DIS_CARD.DCODE (GET_BONUSINFO)
WRITES_TRANS = (BONUS, STEPPED, MONEY)  # the types btnOKClick writes a DISCOUNT_TRANS row for
UNLIMITED = -1  # DIS_CARD.CONFIG_IDENT -1: a money-amount card without limits
DEFAULT_SHOP = 100  # CheckPosOption('Shopid', '100')

NOT_FOUND = "Ийм дугаартай хөнгөлөлтийн карт олдсонгүй."
NO_LINES = "Засварын хуудсанд бараа, ажил үйлчилгээ байхгүй байна."
EXPIRED = "Хөнгөлөлтийн хугацаа дууссан байна."
WRONG_CODE = "Нууц үг буруу байна."
NO_CODE = "Картны нууц үгээ оруулна уу."
NO_CARD_NO = "Хөнгөлөлтийн картны дугаараа оруулна уу."
ALREADY = "Хөнгөлөлтийн карт холбогдсон байна. Өөр карт хэрэглэхийн өмнө үүнийг цуцална уу."
NONE_ON = "Энэ картад хөнгөлөлтийн карт холбогдоогүй байна."
BODY_REFUSED = "Кузов засварын картад хөнгөлөлтийн карт хэрэглэдэггүй (desktop програмд ч байхгүй)."
FINISHED_REFUSED = "Дууссан картын хөнгөлөлтийг өөрчлөх боломжгүй."


class CardError(RepairError):
    """A discount card that may not be used on this repair card; the message says why."""


@dataclass(frozen=True)
class Card:
    """A DIS_CARD row with its discount header (qryGetDiscard)."""

    id: int
    card_no: str
    dcode: int
    owner: str = ""
    with_owner: str = ""
    code: str = ""
    expires: date | None = None  # DIS_CARD.EXPIRE_DATE (bonus, stepped, money cards)
    ends: date | None = None  # DISCOUNT_HEADER.ENDDATE (cards of a discount header)
    valid_days: int = 0
    config: int | None = None
    max_percent: float = 0.0  # DISCOUNT_HEADER.USE_MAXPERCENT: part of the amount bonus may pay
    max_price: float = 0.0  # DISCOUNT_HEADER.ALLOW_MAXPRICE


@dataclass(frozen=True)
class Bonus:
    """GET_BONUSINFO: the bonus balance, the purchases counted, and the percent the card gives now."""

    balance: float = 0.0
    bought: float = 0.0
    percent: float = 0.0


@dataclass(frozen=True)
class Limit:
    """A money-amount card's limit at this shop (DIS_CARD_CONFIG_DETAIL) and what it already gave today."""

    kind: int  # DTYPE: 0 up to an amount; 1 / 2 one item free; UNLIMITED
    amount: float = 0.0
    once_a_day: bool = False
    used_today: float = 0.0  # sum of HB of today's DISCOUNT_TRANS rows of the card at this shop
    any_today: bool = False
    name: str = ""


# --- the rules (no database) ---------------------------------------------------------------------------------------


def check_card(card: Card | None, code: str, ask_code: bool, today: date) -> Card:
    """Get_DiscountCard: the card exists, its code matches (when the POS asks for it) and it has not expired."""
    if card is None:
        raise CardError(NOT_FOUND)
    if ask_code:
        if not code.strip():
            raise CardError(NO_CODE)
        if code.strip() != card.code.strip():
            raise CardError(WRONG_CODE)
    end = card.ends if card.dcode > BONUS else card.expires
    if end is not None and end < today:
        raise CardError(EXPIRED)
    return card


def bonus_cap(card: Card, total: float) -> float:
    """The bonus a bonus card must use when its header caps it (USE_MAXPERCENT); 0 = no cap (Get_DiscountCard)."""
    if card.max_percent <= 0:
        return 0.0
    if card.max_price == 0 or 0 < card.max_price < total:
        return total * card.max_percent / 100
    return total


def offer(card: Card, bonus: Bonus, total: float, limit: Limit | None) -> dict[str, Any]:
    """What the window shows once the card is read: the percent, the balance, the amount allowed and the amount it
    proposes to use."""
    out: dict[str, Any] = {
        "card_id": card.id,
        "card_no": card.card_no,
        "owner": card.owner,
        "with_owner": card.with_owner,
        "dcode": card.dcode,
        "total": round(total, 2),
        "percent": bonus.percent,
        "balance": None,
        "bought": None,
        "allowed": None,
        "use": None,  # None: the card takes no amount
        "limit": "",
    }
    if card.dcode == BONUS:
        cap = bonus_cap(card, total)
        out |= {"balance": bonus.balance, "allowed": round(cap, 2) if cap else None, "use": round(cap, 2) if cap else 0}
    elif card.dcode == STEPPED:
        out |= {"bought": bonus.bought}
    elif card.dcode == MONEY and limit is not None:
        if limit.kind == UNLIMITED:
            out |= {"use": round(total, 2), "limit": "Хязгаарлалтгүй карт"}
        elif limit.kind == 0:
            allowed = limit.amount - limit.used_today
            out |= {
                "allowed": round(allowed, 2),
                "use": round(allowed, 2),
                "limit": f"{limit.name}, Мөнгөн дүнгээр хөнгөлөх",
            }
        else:
            out["limit"] = limit.name
    return out


def check_money_limit(limit: Limit | None) -> Limit:
    """Get_DiscountCard for a money-amount card: the shop has a limit, and a once-a-day card was not used today."""
    if limit is None:
        raise CardError("Энэ дэлгүүр дээр мөнгөн дүнгээр хөнгөлөх тохиргоо хийгдээгүй байна.")
    if limit.kind != UNLIMITED and limit.once_a_day and limit.any_today:
        raise CardError("Энэ картаар өнөөдөр гүйлгээ хийгдсэн тул боломжгүй.")
    if limit.kind in (1, 2):  # "one of the chosen goods free": the desktop window takes no amount and gives nothing
        raise CardError("Нэг барааг үнэгүй болгох карт засварын картад хэрэглэх боломжгүй.")
    return limit


def check_use(card: Card, bonus: Bonus, total: float, used: float, limit: Limit | None) -> None:
    """btnOKClick's checks of the amount typed in."""
    if not math.isfinite(used) or used < 0:
        raise CardError("Дүн сөрөг биш тоо байх ёстой.")
    if card.dcode == BONUS:
        cap = bonus_cap(card, total)
        if bonus.balance < used:
            raise CardError("Зарцуулах бонус үлдэгдэл бонусаас хэтэрсэн байна.")
        if cap > 0 and abs(used - cap) > 0.01:
            raise CardError(f"Үнийн дүнгийн {card.max_percent:g}%-д бонус ашиглах боломжтой.")
        if used > total:
            raise CardError("Бонусаар төлөх дүн нийт дүнгээс их байж болохгүй.")
    elif card.dcode == MONEY and limit is not None:
        if limit.kind in (UNLIMITED, 0) and int(used - total) > 0:  # Trunc(used - total) > 0
            raise CardError("Төлөх дүнгээс их дүн оруулж болохгүй.")
        if limit.kind == 0 and limit.amount - limit.used_today < used:
            raise CardError("Зөвшөөрөх дүнгээс илүү ашиглах боломжгүй.")


def line_percent(card: Card, bonus: Bonus, total: float, used: float) -> float:
    """The discount percent every line gets: the bonus used as a share of the amount (bonus cards), else the card's
    percent (btnOKClick:261-268)."""
    if card.dcode == BONUS:
        return used * 100 / total if total > 0 else 0.0
    return bonus.percent


def trans_values(card: Card, bonus: Bonus, total: float, used: float) -> dict[str, float] | None:
    """HAD / BBD / NB / HB / DPERCENT of the DISCOUNT_TRANS row, or None for card types that write none."""
    if card.dcode not in WRITES_TRANS:
        return None
    added = total * bonus.percent / 100  # AddedBonus
    if card.dcode == STEPPED:
        bbd, nb, hb = total, 0.0, 0.0
    elif card.dcode == MONEY:
        bbd, nb, hb = total, 0.0, added  # as the desktop writes it (the percent of these cards is 0, so HB is 0)
    else:
        bbd = total - used if total - used > 0 else total
        nb, hb = added, used
    return {"HAD": total, "BBD": bbd, "NB": nb, "HB": hb, "DPERCENT": bonus.percent}


def shop_options(rows: list[tuple[Any, Any]], fixed: Any = None) -> tuple[int, bool]:
    """(shop number, ask the card's code) from the POS options (CASHIER_CONFIG.CONFIG_TEXT JSON, its SHOPID column).
    All the POS must agree on the shop unless AUTOSERVICE_SHOP_ID fixes it; the code is asked if any POS asks it."""
    shops: set[int] = set()
    ask = False
    for text, column in rows:
        try:
            cfg = json.loads(text) if text else {}
        except ValueError:
            cfg = {}
        cfg = cfg if isinstance(cfg, dict) else {}
        value = cfg.get("Shopid", column)
        if str(value or "").strip().lstrip("-").isdigit():
            shops.add(int(str(value).strip()))
        ask = ask or str(cfg.get("UseSecurityCode", "FALSE")).strip().upper() == "TRUE"
    if fixed not in (None, ""):
        return int(fixed), ask
    if len(shops) > 1:
        raise CardError(
            "POS-уудын дэлгүүрийн дугаар (Shopid) ялгаатай байна: серверийн AUTOSERVICE_SHOP_ID тохиргоог хийнэ үү."
        )
    return (shops.pop() if shops else DEFAULT_SHOP), ask


# --- reading -------------------------------------------------------------------------------------------------------


def _day(v: Any) -> date | None:
    if v is None:
        return None
    return v.date() if isinstance(v, datetime) else v


def pos_options(c: Any) -> tuple[int, bool]:
    c.execute("SELECT CONFIG_TEXT, SHOPID FROM CASHIER_CONFIG WHERE BYJSON = 1")
    return shop_options(list(c.fetchall()), getattr(settings, "AUTOSERVICE_SHOP_ID", None))


def find_card(c: Any, card_no: str) -> Card | None:
    """qryGetDiscard by card number; vouchers (-3) are not taken here."""
    c.execute(
        "SELECT d.DISCOUNT_CARD, d.CARDNO, d.DCODE, d.OWNERNAME, d.WITHOWNER, d.SECURITY_CODE, d.EXPIRE_DATE, "
        "h.ENDDATE, d.VALID_DAYS, d.CONFIG_IDENT, h.USE_MAXPERCENT, h.ALLOW_MAXPRICE "
        "FROM DIS_CARD d LEFT JOIN DISCOUNT_HEADER h ON h.DCODE = d.DCODE "
        "WHERE d.CARDNO = %s AND (d.DCODE IS NULL OR d.DCODE <> -3)",
        [card_no],
    )
    r = c.fetchone()
    if r is None:
        return None
    return Card(
        id=int(r[0]),
        card_no=_text(r[1]) or card_no,
        dcode=int(r[2] or 0),
        owner=_text(r[3]) or "",
        with_owner=_text(r[4]) or "",
        code=_text(r[5]) or "",
        expires=_day(r[6]),
        ends=_day(r[7]),
        valid_days=int(r[8] or 0),
        config=None if r[9] is None else int(r[9]),
        max_percent=float(r[10] or 0),
        max_price=float(r[11] or 0),
    )


def bonus_info(c: Any, card: Card) -> Bonus:
    c.execute("SELECT BC2, HAHU, DPERC FROM GET_BONUSINFO(%s, %s, %s)", [card.id, card.valid_days, card.dcode])
    r = c.fetchone() or (0, 0, 0)
    return Bonus(float(r[0] or 0), float(r[1] or 0), float(r[2] or 0))


def money_limit(c: Any, card: Card, shop: int, today: date) -> Limit | None:
    """FindDiscard / Get_DiscountCard for a money-amount card (-4)."""
    if card.config is None:
        raise CardError("Картын хязгаарлалтын төрлийг зааж өгөөгүй байна.")
    if card.config == UNLIMITED:
        return Limit(UNLIMITED)
    c.execute(
        "SELECT FIRST 1 c.DESCRIPTION, d.DTYPE, d.AMOUNT, d.USEONE FROM DIS_CARD_CONFIG c "
        "JOIN DIS_CARD_CONFIG_DETAIL d ON d.CONFIG_IDENT = c.ID WHERE c.ID = %s AND d.SHOPID = %s",
        [card.config, shop],
    )
    r = c.fetchone()
    if r is None:
        return None
    c.execute(
        "SELECT COUNT(*), SUM(HB) FROM DISCOUNT_TRANS WHERE DISCOUNT_CARD = %s AND DDATE >= %s AND SHOPID = %s",
        [card.id, datetime.combine(today, datetime.min.time()), shop],
    )
    n, used = c.fetchone() or (0, 0)
    return Limit(
        int(r[1] or 0), float(r[2] or 0), int(r[3] or 0) == 1, float(used or 0), int(n or 0) > 0, _text(r[0]) or ""
    )


def _repair(c: Any, pk: int, kind: int) -> tuple[int | None, int | None]:
    """(status, the card's discount card) of a repair card; status None when there is no such card."""
    status = _status(c, pk, kind)
    if status is None:
        return None, None
    if kind != AGGREGATE:
        raise CardError(BODY_REFUSED)
    if status == FINISHED:
        raise RepairLocked(FINISHED_REFUSED)
    c.execute("SELECT DISCOUNT_CARD FROM SERVCARDS WHERE SERVCARD_ID = %s", [pk])
    linked = c.fetchone()[0]
    return status, None if linked is None else int(linked)


def _total(c: Any, pk: int) -> float:
    c.execute("SELECT WTOTAL, MATTOTAL FROM CALC_SERVCARDBAL(%s)", [pk])
    works, parts = c.fetchone() or (0, 0)
    total = float(works or 0) + float(parts or 0)
    if total <= 0.01:
        raise CardError(NO_LINES)
    return total


def _read(c: Any, pk: int, card_no: str, code: str, today: date) -> tuple[Card, Bonus, float, Limit | None, int]:
    if not card_no.strip():
        raise CardError(NO_CARD_NO)
    total = _total(c, pk)
    shop, ask = pos_options(c)
    card = check_card(find_card(c, card_no.strip()), code, ask, today)
    limit = check_money_limit(money_limit(c, card, shop, today)) if card.dcode == MONEY else None
    return card, bonus_info(c, card), total, limit, shop


# --- the routes' work ----------------------------------------------------------------------------------------------


def asks_code() -> bool:
    with connection.cursor() as c:
        return pos_options(c)[1]


def lookup(pk: int, kind: int, card_no: str, code: str) -> dict[str, Any] | None:
    """Read a card for the window (nothing is written); None when there is no such repair card."""
    with connection.cursor() as c:
        status, linked = _repair(c, pk, kind)
        if status is None:
            return None
        if linked is not None:
            raise RepairLocked(ALREADY)
        card, bonus, total, limit, _ = _read(c, pk, card_no, code, date.today())
        return offer(card, bonus, total, limit)


def apply(pk: int, kind: int, card_no: str, code: str, used: float) -> bool:
    """Put the card on the repair card (call inside a transaction). False when there is no such repair card."""
    today = date.today()
    with connection.cursor() as c:
        status, linked = _repair(c, pk, kind)
        if status is None:
            return False
        if linked is not None:
            raise RepairLocked(ALREADY)
        card, bonus, total, limit, shop = _read(c, pk, card_no, code, today)
        if card.dcode not in (BONUS, MONEY):
            used = 0.0  # the window asks no amount for the other cards
        check_use(card, bonus, total, used, limit)
        values = trans_values(card, bonus, total, used)
        if values is not None:
            row = values | {
                "DDATE": datetime.combine(today, datetime.min.time()),  # Date: the day, no time
                "CARDNO": card.card_no,
                "DISCOUNT_CARD": card.id,
                "SHOPID": shop,
            }
            c.execute(
                "SELECT DTRANS_ID FROM DISCOUNT_TRANS WHERE DISCOUNT_CARD = %s AND SERVCARD_IDENT = %s", [card.id, pk]
            )
            held = c.fetchone()
            if held is None:
                c.execute("SELECT ID FROM SP_GEN_DISCOUNT_TRANS_ID")
                _insert(c, "DISCOUNT_TRANS", {"DTRANS_ID": int(c.fetchone()[0]), "SERVCARD_IDENT": pk} | row)
            else:  # linked to this repair card before: the desktop edits that row
                sets = ", ".join(f"{k} = %s" for k in row)
                c.execute(f"UPDATE DISCOUNT_TRANS SET {sets} WHERE DTRANS_ID = %s", [*row.values(), held[0]])  # noqa: S608
        percent = line_percent(card, bonus, total, used)
        _set_percent(c, pk, percent)
        c.execute(
            "UPDATE SERVCARDS SET DISCOUNT_CARD = %s, DISC_PERCENT = %s WHERE SERVCARD_ID = %s", [card.id, percent, pk]
        )
    return True


def remove(pk: int, kind: int) -> bool:
    """Take the card off (mnDiscountDelClick). False when there is no such repair card."""
    with connection.cursor() as c:
        status, linked = _repair(c, pk, kind)
        if status is None:
            return False
        if linked is None:
            raise RepairLocked(NONE_ON)
        _set_percent(c, pk, 0.0)
        c.execute("DELETE FROM DISCOUNT_TRANS WHERE DISCOUNT_CARD = %s AND SERVCARD_IDENT = %s", [linked, pk])
        c.execute("UPDATE SERVCARDS SET DISCOUNT_CARD = NULL, DISC_PERCENT = 0 WHERE SERVCARD_ID = %s", [pk])
    return True


def repriced(qty: Any, price_nt: Any, percent: float, card: Any, rate: Any) -> dict[str, float]:
    """A stored line's prices after its discount becomes `percent` (pricing.line_to_db at the line's own VAT rate)."""
    r = float(rate or 0)
    line = {
        "qty": float(qty or 0),
        "price": float(price_nt or 0),
        "disc": percent,
        "card": float(card or 0),
        "vat": r > 0,
    }
    return pricing.line_to_db(line, True, r)


def _set_percent(c: Any, pk: int, percent: float) -> None:
    """One discount percent on all the card's works, and on its parts when they are entered on cards."""
    c.execute(
        "SELECT SERVJOB_ID, QUANTITY, PRICE_NT, CARD_PERCENT, PROC_N FROM SERVJOBS WHERE SERVCARD_IDENT = %s", [pk]
    )
    for job_id, qty, price_nt, card, rate in c.fetchall():
        db = repriced(qty, price_nt, percent, card, rate)
        c.execute(
            "UPDATE SERVJOBS SET DISC_PERCENT = %s, PRICE = %s, TOTAL = %s WHERE SERVJOB_ID = %s",
            [percent, db["PRICE"], db["TOTAL"], job_id],
        )
    if not line_checks.load_options().register_sales:  # dm1.ServTransEntry
        return
    c.execute(
        "SELECT TRANS_ID, QUANTITY, PRICE_NT, CARD_PERCENT, PROC_N FROM SERV_TRANS WHERE SERVCARD_IDENT = %s", [pk]
    )
    for trans_id, qty, price_nt, card, rate in c.fetchall():
        db = repriced(qty, price_nt, percent, card, rate)
        c.execute(
            "UPDATE SERV_TRANS SET DISCOUNT = %s, PRICE = %s, TOTAL = %s, VAT_AMOUNT = %s WHERE TRANS_ID = %s",
            # SERV_TRANS keeps the VAT of one unit (repairs._trans_values)
            [percent, db["PRICE"], db["TOTAL"], round(db["PRICE"] * db["PROC_N"] / 100, 6), trans_id],
        )
