"""The desktop's checks on repair card lines (line_checks.py), without a database."""

from datetime import datetime

import pytest

from autoservice import line_checks as lc

NOW = datetime(2026, 12, 8, 12, 0)
ON = lc.Options(
    register_sales=True, edit_price=True, edit_discount=True, price_users=("DASH",), discount_users=("uugan",)
)


def line(ref: int, qty: float = 1, price: float = 1000, disc: float = 0, date: datetime | None = None) -> dict:
    return {"ref": ref, "qty": qty, "price": price, "disc": disc, "card": 0, "vat": True, "date": date}


def known(**prices: tuple[float, ...]) -> lc.Known:
    k = lc.Known()
    for ref, values in prices.items():
        for v in values:
            k.add(int(ref[1:]), v, 0)
    return k


# --- who may change prices and discounts ---------------------------------------------------------------------------


def test_user_lists_compare_upper_case_and_trimmed() -> None:
    assert lc.listed("dash", (" Dash ",)) and not lc.listed("dash", ("dashnyam",)) and not lc.listed("", ("",))


def test_price_needs_the_option_the_parts_grid_and_the_list() -> None:
    assert lc.may_edit_price(ON, "dash") and not lc.may_edit_price(ON, "uugan")
    assert not lc.may_edit_price(lc.Options(**{**ON.__dict__, "edit_price": False}), "dash")
    # the desktop ties price editing to the parts grid being editable (option 3001), works included
    assert not lc.may_edit_price(lc.Options(**{**ON.__dict__, "register_sales": False}), "dash")


def test_discount_has_its_own_option_and_list() -> None:
    assert lc.may_edit_discount(ON, "UUGAN") and not lc.may_edit_discount(ON, "dash")
    assert not lc.may_edit_discount(lc.Options(**{**ON.__dict__, "edit_discount": False}), "uugan")
    assert not lc.may_edit_discount(lc.Options(), "uugan")  # no option rows at all: nobody


def test_a_line_may_keep_any_price_the_program_gives() -> None:
    k = known(r7=(1000.0, 800.0))  # e.g. the work's price and its people-time cost
    lc.check_prices([line(7, price=1000), line(7, price=800.004)], k, "Ажил", False, False, {})
    with pytest.raises(lc.LineError, match="Ажил №1 «Тос солих»: үнийг"):
        lc.check_prices([line(7, price=999)], k, "Ажил", False, False, {7: "Тос солих"})
    lc.check_prices([line(7, price=999)], k, "Ажил", True, False, {})  # a listed user may


def test_a_line_without_any_known_price_is_refused_unless_allowed() -> None:
    with pytest.raises(lc.LineError):
        lc.check_prices([line(9, price=0)], lc.Known(), "Сэлбэг", False, False, {})
    lc.check_prices([line(9, price=5)], lc.Known(), "Сэлбэг", True, False, {})


def test_discount_zero_or_known_passes_else_needs_the_right() -> None:
    k = lc.Known()
    k.add(3, 500, 5)  # e.g. the item's own discount (GET_ITEMPRICE) or the quote's
    lc.check_prices([line(3, price=500, disc=0), line(3, price=500, disc=5)], k, "Сэлбэг", False, False, {})
    with pytest.raises(lc.LineError, match="хөнгөлөлтийн хувийг"):
        lc.check_prices([line(3, price=500, disc=10)], k, "Сэлбэг", False, False, {})
    lc.check_prices([line(3, price=500, disc=10)], k, "Сэлбэг", False, True, {})


# --- parts with option 3001 off ------------------------------------------------------------------------------------


def test_parts_stay_as_they_are_when_sales_are_not_entered_on_cards() -> None:
    off = lc.Options()
    old = [line(5, qty=2, price=300)]
    lc.check_parts_allowed(off, [line(5, qty=2, price=300.001)], old)  # unchanged (as the screen sends it back)
    lc.check_parts_allowed(off, [], [])
    with pytest.raises(lc.LineError, match="CARSERVICE_SERVTRANS"):
        lc.check_parts_allowed(off, [line(5, qty=3, price=300)], old)
    with pytest.raises(lc.LineError):
        lc.check_parts_allowed(off, [line(6)], [])
    with pytest.raises(lc.LineError):
        lc.check_parts_allowed(off, [], old)  # removing one is a change too
    lc.check_parts_allowed(ON, [line(6)], [])


# --- stock ---------------------------------------------------------------------------------------------------------


def test_only_items_asked_beyond_what_the_card_holds_are_checked() -> None:
    old = [line(5, qty=2, date=datetime(2026, 12, 1))]
    assert lc.stock_needs([line(5, qty=2)], old, NOW, {}) == []  # untouched
    assert lc.stock_needs([line(5, qty=1)], old, NOW, {}) == []  # less
    (need,) = lc.stock_needs([line(5, qty=1), line(5, qty=2)], old, NOW, {5: "Шүүлтүүр"})
    assert (need.wanted, need.held, need.held_counted, need.when, need.name) == (3, 2, 2, NOW, "Шүүлтүүр")


def test_the_cards_own_quantity_counts_only_up_to_the_check_date() -> None:
    old = [line(5, qty=2, date=datetime(2026, 12, 20))]  # dated after the new line's date
    (need,) = lc.stock_needs([line(5, qty=3, date=datetime(2026, 12, 5))], old, NOW, {})
    assert need.when == datetime(2026, 12, 5)  # the balance is taken as of the requested line's date
    assert (need.held, need.held_counted) == (2, 0)  # which does not yet count the card's later line


def test_stock_is_refused_beyond_the_balance() -> None:
    need = lc.StockNeed(5, "Шүүлтүүр", wanted=3, when=NOW, held=2, held_counted=2)
    lc.check_stock(need, balance=1)  # 1 left + the card's own 2 = 3
    with pytest.raises(lc.LineError, match=r"«Шүүлтүүр» барааны үлдэгдэл 2 байна: 3-г"):
        lc.check_stock(need, balance=0)
    new = lc.StockNeed(6, "Тос", wanted=1.5, when=NOW, held=0, held_counted=0)
    lc.check_stock(new, balance=1.5)
    with pytest.raises(lc.LineError, match="үлдэгдэл -1 байна"):
        lc.check_stock(new, balance=-1)


def test_stock_check_follows_the_setting(settings: object) -> None:
    assert lc.stock_check_on()
    settings.AUTOSERVICE_CHECK_STOCK = False  # type: ignore[attr-defined]
    assert not lc.stock_check_on()
