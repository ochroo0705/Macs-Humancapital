"""A card line's starting price as the desktop sets it (order_aggreg.pas qryServTransITEM_IDENTChange:3256,
qryServJobsWORK_IDENTChange:2090, PreparePriceTypeControl:1580; order_kuzov.pas the same): the customer's price
list, an internal card's cost. No database: a scripted cursor."""

from datetime import datetime
from typing import Any

import pytest

from autoservice import card_prices as cp
from autoservice import line_checks as lc
from autoservice import repairs
from autoservice.tests.test_promo_works import Cursor

NOW = datetime(2026, 12, 9, 10, 30)


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        (0, (900.0, 0.0)),  # the list price
        (1, (1000.0, 7.0)),  # the item price less the list's discount %
        (2, (1070.0, 0.0)),  # raised by it
        (3, (1900.0, 0.0)),  # plus the list price
        (4, (100.0, 0.0)),  # less it
        (5, (1000.0, 90.0)),  # less the list price as an amount: 900 of 1000 = 90 %
        (None, (900.0, 0.0)),  # no mode: 0
    ],
)
def test_a_list_row_turns_the_item_price_by_its_only_discount(mode: Any, expected: tuple[float, float]) -> None:
    assert cp.from_list(mode, 1000.0, 900, 7) == pytest.approx(expected)


def test_works_do_not_take_mode_5_and_an_amount_of_a_free_item_is_no_discount() -> None:
    assert cp.from_list(5, 1000.0, 900, 7, work=True) == (1000.0, 0.0)
    assert cp.from_list(5, 0.0, 900, 7) == (0.0, 0.0)


@pytest.mark.parametrize(
    ("qty", "total", "expected"), [(4, 1000, 250.0), (0, 1000, 0.0), (4, 0, 0.0), (None, None, 0.0)]
)
def test_an_internal_card_prices_an_item_at_its_average_cost(qty: Any, total: Any, expected: float) -> None:
    assert cp.cost(qty, total) == expected


LISTS = [{"id": 31}, {"id": 30}]


def test_the_only_list_is_taken_by_itself() -> None:
    assert cp.auto_list([{"id": 31}]) == 31
    assert cp.auto_list(LISTS) is None and cp.auto_list([]) is None


def test_a_new_card_and_a_new_customer_without_lines_take_the_only_list() -> None:
    assert cp.resolve_list([{"id": 31}], None, False, None, True, False, True) == 31
    assert cp.resolve_list([{"id": 31}], None, False, 30, True, False, False) == 31
    # The same customer, or lines on the card: the card keeps its list.
    assert cp.resolve_list([{"id": 31}], None, False, 30, False, False, False) == 30
    assert cp.resolve_list([{"id": 31}], None, False, 30, True, True, False) == 30


def test_a_named_list_must_be_offered_and_cannot_change_once_there_are_lines() -> None:
    assert cp.resolve_list(LISTS, 30, True, None, False, False, True) == 30
    assert cp.resolve_list(LISTS, None, True, 30, False, False, False) is None  # taken off
    with pytest.raises(ValueError, match="хүчинтэй биш"):
        cp.resolve_list(LISTS, 99, True, None, False, False, True)
    with pytest.raises(ValueError, match="өөрчлөх боломжгүй"):
        cp.resolve_list(LISTS, 31, True, 30, False, True, False)
    assert cp.resolve_list([], 30, True, 30, False, True, False) == 30  # keeping an expired list is fine


def _data(**over: Any) -> dict[str, Any]:
    base = {
        "customer_id": 812,
        "price_list_id": 31,
        "internal": False,
        "date_in": NOW,
        "vat_on": True,
        "works": [],
        "parts": [],
    }
    return base | over


def _part(price: float = 1000.0, **over: Any) -> dict[str, Any]:
    return {"ref": 55, "qty": 1, "price": price, "disc": 0.0, "card": 0, "vat": True, "line_id": None} | over


ITEM = [
    ("ITEMNAME_IDENT FROM ITEM", [(4401,)]),
    ("PRICE_LIST_ITEM", [(900, 31, 7, 1)]),  # mode 1: the item price less 7 %
    ("GET_ITEMPRICE", [(1000, 0)]),
    ("SELECT PRICE FROM ITEM", [(1000,)]),
]


def test_a_new_part_at_the_catalogue_price_takes_the_customers_list() -> None:
    data = _data(parts=[_part()])
    c = Cursor(ITEM)
    cp.apply(c, data, NOW)
    assert data["parts"][0]["price"] == 1000.0 and data["parts"][0]["disc"] == 7.0
    assert data["parts"][0]["price_list_id"] == 31
    # The list row is looked up for the item's name, the customer, the day and the card's list.
    assert c.ran("PRICE_LIST_ITEM") == [[4401, 812, NOW.date(), NOW.date(), 31]]


def test_a_price_the_user_typed_or_a_saved_line_is_kept() -> None:
    typed, saved = _part(1200.0), _part(line_id=17)
    data = _data(parts=[typed, saved])
    cp.apply(Cursor(ITEM), data, NOW)
    assert typed["price"] == 1200.0 and typed["disc"] == 0.0
    assert saved["disc"] == 0.0 and "price_list_id" not in saved


def test_a_card_without_a_list_leaves_the_catalogue_price() -> None:
    data = _data(price_list_id=None, parts=[_part()])
    c = Cursor(ITEM)
    cp.apply(c, data, NOW)
    assert data["parts"][0]["disc"] == 0.0 and not c.ran("PRICE_LIST_ITEM")


def test_an_internal_card_takes_the_cost_with_vat() -> None:
    data = _data(internal=True, parts=[_part()])
    c = Cursor([("CALC_ITEMPRICEBAL", [(4, 2000)]), *ITEM])
    cp.apply(c, data, NOW)
    assert data["parts"][0]["price"] == pytest.approx(550.0)  # 2000 / 4 = 500 without VAT, 10 % on top
    assert not c.ran("PRICE_LIST_ITEM")  # no list on an internal card


def test_a_new_work_takes_the_list_as_of_the_cards_entry_date() -> None:
    work = {"ref": 432, "qty": 1, "price": 85000.0, "disc": 0.0, "card": 0, "vat": True, "line_id": None}
    data = _data(works=[work])
    c = Cursor([("PRICE_LIST_WORK", [(80000, 31, 0, 0)]), ("FROM WORKS WHERE WORK_ID", [(85000,)])])
    cp.apply(c, data, NOW)
    assert work["price"] == 80000.0
    assert c.ran("PRICE_LIST_WORK") == [[432, 812, NOW.date(), NOW.date(), 31]]


def test_the_line_checks_accept_the_starting_prices() -> None:
    works, parts = lc.Known(), lc.Known()
    cp.extend_known(Cursor(ITEM), _data(parts=[_part()]), works, parts, NOW)
    assert 1000.0 in parts.prices[55] and 7.0 in parts.discounts[55]
    # A user without the price and discount rights may then save the list's discount.
    lc.check_prices([_part(disc=7.0)], parts, "Сэлбэг", False, False, {}, card_no="x")


def test_the_card_request_names_its_list_or_leaves_it_to_the_card() -> None:
    body = {"vehicle_id": 1, "customer": "Бат", "works": [{"ref": 432, "qty": 1, "price": 1}]}
    car = {"car_id": 5, "owner": "Бат", "phone": "", "plate": "1234УБА"}
    repairs_vehicle = repairs.vehicle
    try:
        repairs.vehicle = lambda _id: car  # type: ignore[assignment]
        assert repairs.parse(body)["price_list_explicit"] is False
        named = repairs.parse(body | {"price_list_id": 31})
        assert named["price_list_explicit"] is True and named["price_list_id"] == 31
        assert repairs.parse(body | {"price_list_id": None})["price_list_id"] is None
    finally:
        repairs.vehicle = repairs_vehicle  # type: ignore[assignment]


def test_the_price_lists_route_needs_a_token() -> None:
    from django.test import Client

    assert Client().get("/api/autoservice/price-lists?customer_id=812").status_code == 401
