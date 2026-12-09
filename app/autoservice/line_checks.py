"""Checks on a repair card's lines before they are written, as the desktop AutoService program makes them.

Source: the desktop program (github infosystems-mn/autoservice, Source_XData/Source_Service).

- Parts (SERV_TRANS) are entered on a card only when MACS option CARSERVICE_SERVTRANS (3001) is 'True'; otherwise
  the parts grid is read-only (order_aggreg.pas:3578, order_kuzov.pas:3298). A missing option counts as off
  (car_main.pas:1386: `S = 'True'`).
- A line's price (PRICE_NT) can be changed only when CARSERVICE_EDITPRICE (3003) is on, the parts grid is editable
  (3001) and the user is named in CARSERVICE_EDITPRICE_USERS (3004) (order_aggreg.pas:1276-1285); its discount only
  when CARSERVICE_EDITDISCOUNT (3006) is on, the grid is editable and the user is in CARSERVICE_EDITDISC_USERS (3007)
  (order_aggreg.pas:1288-1297). The same rule holds for works and parts, and on body cards (order_kuzov.pas:1205).
  The card's own discount button, one percent on every work and one on every part, needs no list
  (order_aggreg.pas:3566, 4594-4632) while no discount card is attached.
  Without the right a line keeps the price and discount the program puts there itself: the work's price (or its
  people-time cost, order_aggreg.pas:4666), the item's price and discount (GET_ITEMPRICE, order_aggreg.pas:3332,
  3401), what a pulled quote says (order_aggreg.pas:2729-2761), what the line already had on the card, or the
  card's own starting price (card_prices: the customer's price list, an internal card's cost).
- A stock item (ITEMTYP 1) cannot be put on a card in a larger quantity than its balance, C2QTY of
  CALC_ITEMPRICEBAL as of the line's date, the line's own movement left out (order_aggreg.pas:3497-3537,
  SetSerialFilter 3679). The desktop has this behind an INI switch (CheckC2, on by default, dm.pas:1690); here it is
  settings.AUTOSERVICE_CHECK_STOCK (default True).

The pure functions take plain data so they can be tested without a database; `collect` reads that data.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from django.conf import settings

from autoservice import card_prices, pricing
from autoservice.quotes import QuoteError

PRICE_TOLERANCE = 0.005  # money: half a möngö
QTY_TOLERANCE = 0.000005  # the desktop's own (order_aggreg.pas:3530)


class LineError(QuoteError):
    """A line the user may not write; the message says which one and why."""


@dataclass(frozen=True)
class Options:
    """The MACS options and user lists these checks follow (program_settings.advanced)."""

    register_sales: bool = False  # 3001 CARSERVICE_SERVTRANS
    edit_price: bool = False  # 3003
    edit_discount: bool = False  # 3006
    price_users: tuple[str, ...] = ()  # 3004
    discount_users: tuple[str, ...] = ()  # 3007


@dataclass
class Known:
    """Per work / item id: the prices and discounts a line may carry without the right to change them."""

    prices: dict[int, set[float]] = field(default_factory=lambda: defaultdict(set))
    discounts: dict[int, set[float]] = field(default_factory=lambda: defaultdict(set))

    def add(self, ref: int, price: Any = None, discount: Any = None) -> None:
        if price is not None:
            self.prices[ref].add(float(price))
        if discount is not None:
            self.discounts[ref].add(float(discount))


def listed(user: str, users: Iterable[str]) -> bool:
    """Is the user named in a comma list of MACS user names (compared upper-case, as the desktop does)."""
    me = user.strip().upper()
    return bool(me) and any(u.strip().upper() == me for u in users)


def may_edit_price(opts: Options, user: str) -> bool:
    return opts.register_sales and opts.edit_price and listed(user, opts.price_users)


def may_edit_discount(opts: Options, user: str) -> bool:
    return opts.register_sales and opts.edit_discount and listed(user, opts.discount_users)


def _near(value: float, choices: Iterable[float], tolerance: float = PRICE_TOLERANCE) -> bool:
    return any(abs(value - c) <= tolerance for c in choices)


def _signature(lines: Iterable[dict[str, Any]]) -> list[tuple[Any, ...]]:
    return sorted(
        (int(x["ref"]), round(float(x["qty"]), 6), round(float(x["price"]), 2), round(float(x["disc"]), 4))
        for x in lines
    )


def check_parts_allowed(opts: Options, parts: list[dict[str, Any]], existing: list[dict[str, Any]]) -> None:
    """With option 3001 off the parts stay as they are on the card (none on a new card)."""
    if opts.register_sales or _signature(parts) == _signature(existing):
        return
    raise LineError(
        "Сэлбэгийн мөр нэмэх, засах боломжгүй: «Сэлбэгийг засварын картаар бүртгэх» (CARSERVICE_SERVTRANS) "
        "тохиргоо унтраалттай байна. Сэлбэгийг MACS-ийн борлуулалтаар бүртгэнэ."
    )


def same_discount_everywhere(lines: list[dict[str, Any]], card_no: str) -> bool:
    """Every line carries one and the same discount, on a card without a discount card: what the card's
    "Хөнгөлөлт" button gives, one percent for all works and one for all parts. The desktop lets anyone who edits an
    open card use it (order_aggreg.pas:3566, 4594-4632), and disables it once a discount card is attached (4878)."""
    return not card_no and len({round(float(x["disc"]), 4) for x in lines}) == 1


def check_prices(
    lines: list[dict[str, Any]],
    known: Known,
    label: str,
    may_price: bool,
    may_discount: bool,
    names: dict[int, str],
    card_no: str = "",
) -> None:
    """Refuse a line whose price or discount differs from every value the program would have put there itself."""
    may_discount = may_discount or same_discount_everywhere(lines, card_no)
    for n, line in enumerate(lines, 1):
        ref = int(line["ref"])
        name = names.get(ref) or str(ref)
        if not may_price and not _near(float(line["price"]), known.prices.get(ref, ())):
            raise LineError(
                f"{label} №{n} «{name}»: үнийг өөрчлөх эрх танд байхгүй "
                "(«Үнэ засах» тохиргоо болон үнэ засах хэрэглэгчдийн жагсаалт)."
            )
        disc = float(line["disc"])
        if not may_discount and disc > PRICE_TOLERANCE and not _near(disc, known.discounts.get(ref, ())):
            raise LineError(
                f"{label} №{n} «{name}»: хөнгөлөлтийн хувийг өөрчлөх эрх танд байхгүй "
                "(«Хөнгөлөлт засах» тохиргоо болон хэрэглэгчдийн жагсаалт)."
            )


@dataclass(frozen=True)
class StockNeed:
    """One item of the request: how much of it the card is to hold, as of when (its latest line's date)."""

    ref: int
    name: str
    wanted: float
    when: datetime


def stock_needs(
    parts: list[dict[str, Any]], existing: list[dict[str, Any]], now: datetime, names: dict[int, str]
) -> list[StockNeed]:
    """Items whose requested quantity is more than the card already holds: only those are checked (lines the user
    did not touch pass, as on the desktop, which checks a line when its quantity or item changes)."""
    wanted: dict[int, float] = defaultdict(float)
    when: dict[int, datetime] = {}
    for p in parts:
        ref = int(p["ref"])
        wanted[ref] += float(p["qty"])
        d = p.get("date") or now
        when[ref] = max(when.get(ref, d), d)
    out = []
    for ref, qty in wanted.items():
        held = sum(float(e["qty"]) for e in existing if int(e["ref"]) == ref)
        if qty - held > QTY_TOLERANCE:
            out.append(StockNeed(ref, names.get(ref) or str(ref), qty, when[ref]))
    return out


def check_stock(need: StockNeed, balance: float) -> None:
    """`balance` is C2QTY as of need.when with none of this card's lines in it (the desktop likewise leaves the
    line's own movement out, TransID of CALC_ITEMPRICEBAL)."""
    if need.wanted - balance > QTY_TOLERANCE:
        raise LineError(
            f"«{need.name}» барааны үлдэгдэл {_qty(balance)} байна: {_qty(need.wanted)}-г картад бичих боломжгүй."
        )


def _qty(v: float) -> str:
    """1, 2.5, 1,250 — a quantity without trailing zeros."""
    return f"{v:,.3f}".rstrip("0").rstrip(".")


def stock_check_on() -> bool:
    return bool(getattr(settings, "AUTOSERVICE_CHECK_STOCK", True))


# --- reading what the checks need ----------------------------------------------------------------------------------


def load_options() -> Options:
    from autoservice import program_settings  # program_settings imports repairs, which imports this module

    adv = program_settings.advanced()
    o = adv["options"]
    return Options(
        register_sales=o["register_sales"],
        edit_price=o["edit_price"],
        edit_discount=o["edit_discount"],
        price_users=tuple(adv["price_users"]),
        discount_users=tuple(adv["discount_users"]),
    )


def _marks(ids: list[int]) -> str:
    return ", ".join(["%s"] * len(ids))


def existing_lines(c: Any, pk: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The card's works and parts as stored now. `price` and `disc` are what the screen was given for the line
    (pricing.line_from_db, called as repairs._work_lines / _part_lines call it); `prices` adds the raw columns."""
    c.execute(
        "SELECT WORK_IDENT, QUANTITY, PRICE, DISC_PERCENT, CARD_PERCENT, PRICE_NT, BASEPRICE, PROC_N "
        "FROM SERVJOBS WHERE SERVCARD_IDENT = %s",
        [pk],
    )
    works = []
    for ref, qty, price, disc, card, price_nt, base, rate in c.fetchall():
        shown = pricing.line_from_db(qty, price, disc, card, rate, price_nt, base, rate)
        works.append({**shown, "ref": ref, "prices": [shown["price"], price_nt, base]})
    c.execute(
        "SELECT ITEM_IDENT, QUANTITY, PRICE, DISCOUNT, CARD_PERCENT, VAT_AMOUNT, PRICE_NT, PROC_N, PRICE2, TRANSDATE "
        "FROM SERV_TRANS WHERE SERVCARD_IDENT = %s",
        [pk],
    )
    parts = []
    for ref, qty, price, disc, card, vat, price_nt, rate, price2, when in c.fetchall():
        shown = pricing.line_from_db(qty, price, disc, card, vat, price_nt, price_nt, rate)
        parts.append({**shown, "ref": ref, "date": when, "prices": [shown["price"], price_nt, price2]})
    return works, parts


def known_values(
    c: Any,
    data: dict[str, Any],
    old_works: list[dict[str, Any]],
    old_parts: list[dict[str, Any]],
    now: datetime,
) -> tuple[Known, Known, dict[int, str], dict[int, str]]:
    """What works and parts may carry without the right to change prices: catalogue, quote and the card's own lines.
    Also the names of the works and items, for the messages."""
    works, parts = Known(), Known()
    for olds, known in ((old_works, works), (old_parts, parts)):
        for old in olds:
            known.add(old["ref"], discount=old["disc"])
            for p in old["prices"]:
                known.add(old["ref"], p)
    if data.get("quote_id"):
        c.execute(
            "SELECT WORK_IDENT, PRICE_NT, BASEPRICE, DISCOUNT FROM PRICEVOTEJOB WHERE PRICEVOTE_IDENT = %s",
            [data["quote_id"]],
        )
        for ref, price, base, disc in c.fetchall():
            works.add(ref, price, disc)
            works.add(ref, base)
        c.execute(
            "SELECT ITEM_IDENT, PRICE_NT, BASEPRICE, DISCOUNT FROM PRICEVOTEITEM WHERE PRICEVOTE_IDENT = %s",
            [data["quote_id"]],
        )
        for ref, price, base, disc in c.fetchall():
            parts.add(ref, price, disc)
            parts.add(ref, base)
    work_names: dict[int, str] = {}
    refs = sorted({int(w["ref"]) for w in data["works"]})
    if refs:
        c.execute(f"SELECT WORK_ID, PRICE, COST, DESCRIPTION FROM WORKS WHERE WORK_ID IN ({_marks(refs)})", refs)  # noqa: S608
        for ref, price, cost, name in c.fetchall():
            works.add(ref, price or 0)
            if cost is not None:
                works.add(ref, cost)  # people-time works are priced at the work's cost
            work_names[ref] = (name or "").strip()
    item_names: dict[int, str] = {}
    for line in data["parts"]:
        ref = int(line["ref"])
        if ref in item_names:
            continue
        c.execute("SELECT PRICE, DESCRIPTION, BARCODE FROM ITEM WHERE ITEM_ID = %s", [ref])
        row = c.fetchone()
        if row is None:
            continue  # _item() refuses an unknown item with its own message
        parts.add(ref, row[0] or 0)
        item_names[ref] = (row[1] or row[2] or "").strip()
        c.execute("SELECT PRICE, DISCOUNT FROM GET_ITEMPRICE(%s, NULL, %s)", [ref, line.get("date") or now])
        price = c.fetchone()
        if price is not None:
            parts.add(ref, price[0], price[1])
    card_prices.extend_known(c, data, works, parts, now)  # the customer's price list, an internal card's cost
    return works, parts, work_names, item_names


def balance(c: Any, ref: int, when: datetime) -> tuple[bool, float]:
    """(is it a stock item, C2QTY as of `when`) for an item; non-stock items are never checked."""
    c.execute("SELECT ITEMTYP FROM ITEM WHERE ITEM_ID = %s", [ref])
    row = c.fetchone()
    if row is None or int(row[0] or 0) != 1:
        return False, 0.0
    c.execute("SELECT C2QTY FROM CALC_ITEMPRICEBAL(%s, NULL, %s, NULL, NULL)", [ref, when])
    bal = c.fetchone()
    return True, float(bal[0] or 0) if bal else 0.0


def check_card(c: Any, pk: int | None, data: dict[str, Any], user: str) -> list[StockNeed]:
    """Parts and price checks for a card about to be written (pk None = a new card); call it before its lines are
    written. Returns the stock to check with check_stock_written once they are."""
    now = datetime.now().replace(microsecond=0)
    old_works, old_parts = existing_lines(c, pk) if pk is not None else ([], [])
    opts = load_options()
    check_parts_allowed(opts, data["parts"], old_parts)
    works, parts, work_names, item_names = known_values(c, data, old_works, old_parts, now)
    may_price, may_discount = may_edit_price(opts, user), may_edit_discount(opts, user)
    card_no = data.get("card_no") or ""
    check_prices(data["works"], works, "Ажил", may_price, may_discount, work_names, card_no)
    check_prices(data["parts"], parts, "Сэлбэг", may_price, may_discount, item_names, card_no)
    return stock_needs(data["parts"], old_parts, now, item_names) if stock_check_on() else []


def check_stock_written(c: Any, pk: int, needs: list[StockNeed]) -> None:
    """The stock check once the card's part lines are written (same transaction; a refusal rolls them back). The
    card's lines of the item are in the balance by then (their TRANSAC rows), so they are added back: the balance
    without them, as of the item's latest line on the card, must cover what the card holds. A second is added to
    that moment so that the lines of that very second are in the balance too."""
    for need in needs:
        c.execute(
            "SELECT MAX(TRANSDATE), SUM(QUANTITY) FROM SERV_TRANS WHERE SERVCARD_IDENT = %s AND ITEM_IDENT = %s",
            [pk, need.ref],
        )
        latest, held = c.fetchone() or (None, None)
        when = (latest or need.when) + timedelta(seconds=1)
        stocked, after = balance(c, need.ref, when)
        if stocked:
            held_qty = float(held or 0)
            check_stock(StockNeed(need.ref, need.name, held_qty, when), after + held_qty)
