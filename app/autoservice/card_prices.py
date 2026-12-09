"""The price a repair card line starts with, as the desktop program sets it when a work or an item is picked.

Source: Source_XData/Source_Service/order_aggreg.pas and order_kuzov.pas (github infosystems-mn/autoservice); both
shops follow the same rules.

- A card may use a customer's price list ("Зарах үнэ", SERVCARDS.PRICE_LIST_IDENT; USECUST_PRICE = 1 with one,
  qryServCardsPRICE_LIST_IDENTValidate:1740). The lists offered are the customer's active ones on the card's date
  (qryCustPriceList with PreparePriceTypeControl:1580); when the customer has exactly one it is chosen by itself
  (load mode 1, on picking the customer). It cannot change once the card has lines.
- An item's price on such a card (qryServTransITEM_IDENTChange:3256): the list's row for the item's name
  (PRICE_LIST_ITEM, qryFindCustPrice, as of the line's date) turns the item's price (GET_ITEMPRICE) into the line's
  price and discount by its ONLY_DISCOUNT: 0 the list price; 1 the item price less the list's discount %; 2 the
  item price raised by the discount %; 3 the item price plus the list price; 4 less it; 5 the item price less the
  list price as an amount (a discount %). The line keeps the list's id in DETAILORDER_IDENT.
- A work's (qryServJobsWORK_IDENTChange:2090): PRICE_LIST_WORK as of the card's entry date, ONLY_DISCOUNT 0-4 the
  same way (5 is not handled there: the work's price stays).
- An internal-expense card uses no list: its items are priced at their cost, C2TOTAL / C2QTY of CALC_ITEMPRICEBAL
  as of the line's date (0 without stock), that is without VAT.

The web's screen fills a new line with the catalogue price; `apply` gives such a line the price above instead, and
`extend_known` lets the line checks accept it from a user without the right to change prices.
"""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from autoservice import pricing

LISTS = (
    "SELECT l.PRICE_LIST_ID, l.DESCRIPTION, l.ISVAT, l.STARTDATE, l.ENDDATE FROM PRICE_LIST l "
    "LEFT JOIN PRICE_LIST_CLIENT c ON c.PRICE_LIST_IDENT = l.PRICE_LIST_ID "
    "WHERE l.ISACTIVE = 'yes' AND c.CUST_IDENT = %s AND l.STARTDATE <= %s AND l.ENDDATE > %s "
    "GROUP BY l.PRICE_LIST_ID, l.DESCRIPTION, l.ISVAT, l.STARTDATE, l.ENDDATE ORDER BY l.PRICE_LIST_ID DESC"
)

_ROW = (
    "SELECT FIRST 1 i.PRICE, i.PRICE_LIST_IDENT, i.DISCOUNT, i.ONLY_DISCOUNT FROM {table} i "
    "LEFT JOIN PRICE_LIST p ON i.PRICE_LIST_IDENT = p.PRICE_LIST_ID "
    "LEFT JOIN PRICE_LIST_CLIENT c ON p.PRICE_LIST_ID = c.PRICE_LIST_IDENT "
    "WHERE i.{key} = %s AND c.CUST_IDENT = %s AND p.ISACTIVE = 'yes' AND p.STARTDATE <= %s AND p.ENDDATE > %s "
    "AND p.PRICE_LIST_ID = %s"
)
ITEM_ROW = _ROW.format(table="PRICE_LIST_ITEM", key="ITEMNAME_IDENT")  # qryFindCustPrice
WORK_ROW = _ROW.format(table="PRICE_LIST_WORK", key="WORK_IDENT")  # qryFindCustWorkPrice

LIST_LOCKED = "Баримтад бараа, ажил үйлчилгээ бичигдсэн бол үнийн жагсаалтыг өөрчлөх боломжгүй."
LIST_NOT_OFFERED = "Энэ үнийн жагсаалт тухайн харилцагчид энэ өдөр хүчинтэй биш байна."


@dataclass(frozen=True)
class Offer:
    """A line's starting price (VAT included, as the screen shows it), discount % and the list it came from."""

    price: float
    disc: float = 0.0
    list_id: int | None = None


def _day(when: Any) -> date:
    """The desktop passes these dates AsDate (qryFindCustPrice, qryCustPriceList): the day only."""
    return when.date() if isinstance(when, datetime) else when


def price_lists(c: Any, customer_id: int | None, when: Any) -> list[dict[str, Any]]:
    """The customer's price lists the card may use on `when` (qryCustPriceList)."""
    if not customer_id:
        return []
    day = _day(when)
    c.execute(LISTS, [customer_id, day, day])
    return [
        {
            "id": int(r[0]),
            "name": (r[1] or "").strip(),
            "vat": (r[2] or "").strip().lower() == "yes",
            "from": r[3].isoformat() if r[3] else None,
            "to": r[4].isoformat() if r[4] else None,
        }
        for r in c.fetchall()
    ]


def auto_list(lists: list[dict[str, Any]]) -> int | None:
    """PreparePriceTypeControl(1): the only list there is, else none."""
    return lists[0]["id"] if len(lists) == 1 else None


def from_list(mode: Any, base: float, price: Any, disc: Any, work: bool = False) -> tuple[float, float]:
    """(price, discount %) a list row makes of the catalogue price `base`, by its ONLY_DISCOUNT."""
    m, p, d = int(mode or 0), float(price or 0), float(disc or 0)
    if m == 0:
        return p, 0.0
    if m == 1:
        return base, d
    if m == 2:
        return base + base * d / 100, 0.0
    if m == 3:
        return base + p, 0.0
    if m == 4:
        return base - p, 0.0
    if m == 5 and not work:
        return base, (p * 100 / base if base > 0 else 0.0)
    return base, 0.0


def cost(quantity: Any, total: Any) -> float:
    """An internal card's item price: the stock's average cost, 0 without stock (order_aggreg.pas:3409-3414)."""
    q, t = float(quantity or 0), float(total or 0)
    return t / q if q > 0.0001 and t > 0 else 0.0


@dataclass(frozen=True)
class Card:
    customer_id: int | None
    price_list_id: int | None
    internal: bool
    entry: datetime
    vat_rate: float  # the VAT % a line with VAT carries on this card (0 when the card counts no VAT)


def card_of(data: dict[str, Any], now: datetime | None = None) -> Card:
    return Card(
        data.get("customer_id"),
        data.get("price_list_id"),
        bool(data.get("internal")),
        data.get("date_in") or now or datetime.now(),
        pricing.VAT_RATE if data.get("vat_on", True) else 0.0,
    )


def item_base(c: Any, item_id: int, when: Any) -> tuple[float, float]:
    """(price, discount) of the item on that date: GET_ITEMPRICE (the card window's qryItemInfo), ITEM.PRICE when
    it has no row."""
    c.execute("SELECT PRICE, DISCOUNT FROM GET_ITEMPRICE(%s, NULL, %s)", [item_id, when])
    row = c.fetchone()
    if row is not None and row[0] is not None:
        return float(row[0] or 0), float(row[1] or 0)
    c.execute("SELECT PRICE FROM ITEM WHERE ITEM_ID = %s", [item_id])
    row = c.fetchone()
    return (float(row[0] or 0) if row else 0.0), 0.0


def item_offer(c: Any, card: Card, item_id: int, when: Any) -> Offer | None:
    """What the desktop puts on a new part line of this card, or None when it is the plain catalogue price."""
    if card.internal:
        c.execute("SELECT C2QTY, C2TOTAL FROM CALC_ITEMPRICEBAL(%s, NULL, %s, NULL, NULL)", [item_id, when])
        row = c.fetchone() or (0, 0)
        return Offer(round(cost(row[0], row[1]) * (1 + card.vat_rate / 100), 6))
    if not (card.price_list_id and card.customer_id):
        return None
    c.execute("SELECT ITEMNAME_IDENT FROM ITEM WHERE ITEM_ID = %s", [item_id])
    name = c.fetchone()
    if name is None or name[0] is None:
        return None
    day = _day(when)
    c.execute(ITEM_ROW, [name[0], card.customer_id, day, day, card.price_list_id])
    row = c.fetchone()
    if row is None:
        return None
    base, _ = item_base(c, item_id, when)
    price, disc = from_list(row[3], base, row[0], row[2])
    return Offer(price, disc, int(row[1]))


def work_offer(c: Any, card: Card, work_id: int) -> Offer | None:
    """What the desktop puts on a new work line of this card, or None when it is the work's own price."""
    if card.internal or not (card.price_list_id and card.customer_id):
        return None
    day = _day(card.entry)
    c.execute(WORK_ROW, [work_id, card.customer_id, day, day, card.price_list_id])
    row = c.fetchone()
    if row is None:
        return None
    c.execute("SELECT PRICE FROM WORKS WHERE WORK_ID = %s", [work_id])
    work = c.fetchone()
    price, disc = from_list(row[3], float(work[0] or 0) if work else 0.0, row[0], row[2], work=True)
    return Offer(price, disc, int(row[1]))


def _plain(line: dict[str, Any], catalogue: set[float]) -> bool:
    """A new line as the screen fills it: a catalogue price and no discount."""
    price = float(line["price"])
    return float(line["disc"]) == 0 and any(abs(price - p) <= 0.005 for p in catalogue)


def apply(c: Any, data: dict[str, Any], now: datetime) -> None:
    """Give the card's new lines (no line_id) that still carry the catalogue price the desktop's starting price."""
    card = card_of(data, now)
    for line in data["works"]:
        if line.get("line_id") is not None:
            continue
        offer = work_offer(c, card, int(line["ref"]))
        if offer is None:
            continue
        c.execute("SELECT PRICE FROM WORKS WHERE WORK_ID = %s", [line["ref"]])
        row = c.fetchone()
        if row is not None and _plain(line, {float(row[0] or 0)}):
            line["price"], line["disc"] = offer.price, offer.disc
    for line in data["parts"]:
        if line.get("line_id") is not None:
            continue
        when = line.get("date") or now
        offer = item_offer(c, card, int(line["ref"]), when)
        if offer is None:
            continue
        c.execute("SELECT PRICE FROM ITEM WHERE ITEM_ID = %s", [line["ref"]])
        row = c.fetchone()
        catalogue = {float(row[0] or 0)} if row else set()
        catalogue.add(item_base(c, int(line["ref"]), when)[0])
        if _plain(line, catalogue):
            line["price"], line["disc"] = offer.price, offer.disc
            line["price_list_id"] = offer.list_id


def extend_known(c: Any, data: dict[str, Any], works: Any, parts: Any, now: datetime) -> None:
    """Add the card's own starting prices to what the line checks accept (line_checks.Known)."""
    card = card_of(data, now)
    for line in data["works"]:
        offer = work_offer(c, card, int(line["ref"]))
        if offer is not None:
            works.add(line["ref"], offer.price, offer.disc)
    for line in data["parts"]:
        offer = item_offer(c, card, int(line["ref"]), line.get("date") or now)
        if offer is not None:
            parts.add(line["ref"], offer.price, offer.disc)


def resolve_list(
    lists: list[dict[str, Any]],
    asked: int | None,
    explicit: bool,
    stored: int | None,
    customer_changed: bool,
    has_lines: bool,
    new_card: bool,
) -> int | None:
    """The price list the card keeps. `lists` are the customer's offered lists; `asked` what the request names
    (when `explicit`). Without a request: a new card, or one whose customer changed while it has no lines, takes
    the only list (PreparePriceTypeControl(1)); otherwise the card keeps its list."""
    offered = {x["id"] for x in lists}
    if explicit:
        if asked != stored and has_lines:
            raise ValueError(LIST_LOCKED)
        if asked is not None and asked not in offered and asked != stored:
            raise ValueError(LIST_NOT_OFFERED)
        return asked
    if new_card or (customer_changed and not has_lines):
        return auto_list(lists)
    return stored
