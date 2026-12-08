"""The discount card window's rules (card_discount), checked against rows the desktop wrote in the dev database.
No database."""

from datetime import date
from typing import Any

import pytest

from autoservice import card_discount as cd
from autoservice import repairs

TODAY = date(2026, 12, 8)


def _card(**kw: Any) -> cd.Card:
    return cd.Card(**({"id": 3040, "card_no": "99908770", "dcode": cd.BONUS, "code": "1234"} | kw))


# --- reading the card ----------------------------------------------------------------------------------------------


def test_a_card_that_is_not_there_is_refused() -> None:
    with pytest.raises(cd.CardError, match="олдсонгүй"):
        cd.check_card(None, "", False, TODAY)


def test_the_code_is_checked_only_when_the_pos_asks_for_it() -> None:
    card = _card()
    assert cd.check_card(card, "", False, TODAY) is card
    assert cd.check_card(card, " 1234 ", True, TODAY) is card
    with pytest.raises(cd.CardError, match="нууц үгээ"):
        cd.check_card(card, "", True, TODAY)
    with pytest.raises(cd.CardError, match="буруу"):
        cd.check_card(card, "9999", True, TODAY)


def test_expiry_is_the_cards_own_date_or_its_discount_headers() -> None:
    with pytest.raises(cd.CardError, match="дууссан"):
        cd.check_card(_card(expires=date(2026, 12, 7)), "", False, TODAY)
    cd.check_card(_card(expires=TODAY), "", False, TODAY)  # the last day still counts
    header_card = _card(dcode=1, expires=date(2020, 1, 1), ends=date(2027, 1, 1))
    cd.check_card(header_card, "", False, TODAY)  # a header's card follows the header's end
    with pytest.raises(cd.CardError):
        cd.check_card(_card(dcode=1, ends=date(2026, 1, 1)), "", False, TODAY)


# --- the amounts ---------------------------------------------------------------------------------------------------


def test_a_bonus_card_spends_part_of_its_balance_as_one_percent_on_every_line() -> None:
    # card 19315: works 85000 + parts 88000, 80000 bonus used -> 46.2427... % on the work and on the part
    card, bonus = _card(), cd.Bonus(balance=200000, percent=0)
    cd.check_use(card, bonus, 173000, 80000, None)
    assert cd.line_percent(card, bonus, 173000, 80000) == pytest.approx(46.24277456647399)
    assert cd.trans_values(card, bonus, 173000, 80000) == {
        "HAD": 173000,
        "BBD": 93000,
        "NB": 0.0,
        "HB": 80000,
        "DPERCENT": 0,
    }


def test_a_bonus_card_also_earns_its_percent() -> None:
    # DISCOUNT_TRANS 73 (card 19307): 2238500 bought, 50000 used, 5 % earned
    values = cd.trans_values(_card(), cd.Bonus(balance=100000, percent=5), 2238500, 50000)
    assert values == {"HAD": 2238500, "BBD": 2188500, "NB": 111925.0, "HB": 50000, "DPERCENT": 5}


def test_bonus_is_refused_beyond_the_balance_or_the_amount() -> None:
    card = _card()
    with pytest.raises(cd.CardError, match="үлдэгдэл"):
        cd.check_use(card, cd.Bonus(balance=1000), 5000, 1500, None)
    with pytest.raises(cd.CardError, match="нийт дүнгээс"):
        cd.check_use(card, cd.Bonus(balance=10000), 5000, 6000, None)
    for bad in (-1, float("nan"), float("inf")):
        with pytest.raises(cd.CardError, match="сөрөг"):
            cd.check_use(card, cd.Bonus(balance=10000), 5000, bad, None)


def test_a_capped_bonus_card_must_use_exactly_its_share() -> None:
    card = _card(max_percent=20)
    assert cd.bonus_cap(card, 100000) == 20000
    assert cd.bonus_cap(_card(max_percent=20, max_price=50000), 100000) == 20000  # the cap price is below the amount
    assert cd.bonus_cap(_card(max_percent=20, max_price=500000), 100000) == 100000
    assert cd.bonus_cap(_card(), 100000) == 0
    cd.check_use(card, cd.Bonus(balance=50000), 100000, 20000, None)
    with pytest.raises(cd.CardError, match="20%"):
        cd.check_use(card, cd.Bonus(balance=50000), 100000, 10000, None)


def test_a_stepped_card_gives_its_percent_and_counts_the_whole_amount() -> None:
    card, bonus = _card(dcode=cd.STEPPED), cd.Bonus(bought=500000, percent=3)
    assert cd.line_percent(card, bonus, 40000, 0) == 3
    assert cd.trans_values(card, bonus, 40000, 0) == {"HAD": 40000, "BBD": 40000, "NB": 0.0, "HB": 0.0, "DPERCENT": 3}


def test_a_money_card_is_written_as_the_desktop_writes_it() -> None:
    # DISCOUNT_TRANS 76 (card 19309, a -4 card): HAD = BBD = 40000, nothing added or used, no percent on the lines
    card, bonus = _card(dcode=cd.MONEY), cd.Bonus()
    assert cd.trans_values(card, bonus, 40000, 10000) == {
        "HAD": 40000,
        "BBD": 40000,
        "NB": 0.0,
        "HB": 0.0,
        "DPERCENT": 0.0,
    }
    assert cd.line_percent(card, bonus, 40000, 10000) == 0.0


def test_cards_of_a_discount_header_write_no_trans_row() -> None:
    assert cd.trans_values(_card(dcode=1), cd.Bonus(percent=5), 1000, 0) is None


def test_money_card_limits() -> None:
    with pytest.raises(cd.CardError, match="тохиргоо хийгдээгүй"):
        cd.check_money_limit(None)
    with pytest.raises(cd.CardError, match="өнөөдөр"):
        cd.check_money_limit(cd.Limit(0, 100000, once_a_day=True, any_today=True))
    with pytest.raises(cd.CardError, match="үнэгүй"):
        cd.check_money_limit(cd.Limit(1))
    limit = cd.Limit(0, 100000, used_today=30000)
    card = _card(dcode=cd.MONEY)
    cd.check_use(card, cd.Bonus(), 90000, 70000, limit)
    with pytest.raises(cd.CardError, match="Зөвшөөрөх"):
        cd.check_use(card, cd.Bonus(), 90000, 70001, limit)
    with pytest.raises(cd.CardError, match="Төлөх дүнгээс"):
        cd.check_use(card, cd.Bonus(), 50000, 51000, cd.Limit(cd.UNLIMITED))
    cd.check_use(card, cd.Bonus(), 50000, 50000.9, cd.Limit(cd.UNLIMITED))  # Trunc: under one tugrik over passes


def test_the_window_proposes_what_the_desktop_fills_in() -> None:
    o = cd.offer(_card(max_percent=10), cd.Bonus(balance=5000, percent=2), 30000, None)
    assert (o["balance"], o["allowed"], o["use"], o["percent"]) == (5000, 3000, 3000, 2)
    o = cd.offer(_card(dcode=cd.MONEY), cd.Bonus(), 30000, cd.Limit(0, 100000, used_today=80000, name="VIP"))
    assert (o["allowed"], o["use"]) == (20000, 20000) and "VIP" in o["limit"]
    assert cd.offer(_card(dcode=cd.MONEY), cd.Bonus(), 30000, cd.Limit(cd.UNLIMITED))["use"] == 30000
    assert cd.offer(_card(dcode=cd.STEPPED), cd.Bonus(bought=7), 30000, None)["use"] is None


# --- the lines -----------------------------------------------------------------------------------------------------


def test_lines_are_repriced_as_the_desktop_stored_them() -> None:
    # card 19315 at 46.2427 %: the work 85000 -> PRICE 41539.67; the part 4 x 22000 -> 10751.45 each, 43005.78
    pct = 46.24277456647399
    job = cd.repriced(1, 85000, pct, 0, 10)
    assert job["PRICE"] == pytest.approx(41539.67419863374) and job["TOTAL"] == pytest.approx(41539.67419863374)
    part = cd.repriced(4, 22000, pct, 0, 10)
    assert part["PRICE"] == pytest.approx(10751.445086705202) and part["TOTAL"] == pytest.approx(43005.78034682081)
    assert cd.repriced(2, 1000, 0, 0, 0) == pytest.approx(cd.repriced(2, 1000, 0, 0, None))


# --- the POS options -----------------------------------------------------------------------------------------------


def test_the_shop_and_the_code_come_from_the_pos_options() -> None:
    rows = [('{"Shopid": "300", "UseSecurityCode": "FALSE"}', 300), ('{"Shopid": "300"}', 300)]
    assert cd.shop_options(rows) == (300, False)
    assert cd.shop_options([*rows, ('{"UseSecurityCode": "TRUE"}', 300)]) == (300, True)
    assert cd.shop_options([]) == (100, False)  # CheckPosOption('Shopid', '100')
    assert cd.shop_options([("not json", 205)]) == (205, False)
    with pytest.raises(cd.CardError, match="AUTOSERVICE_SHOP_ID"):
        cd.shop_options([('{"Shopid": "300"}', 300), ('{"Shopid": "10"}', 10)])
    assert cd.shop_options([('{"Shopid": "300"}', 300), ('{"Shopid": "10"}', 10)], fixed="10") == (10, False)


# --- a save keeps the card's discount card -------------------------------------------------------------------------


class _Cursor:
    def __init__(self, held: str | None) -> None:
        self.held = held

    def execute(self, sql: str, params: list[Any]) -> None:
        pass

    def fetchone(self) -> tuple[str] | None:
        return None if self.held is None else (self.held,)


def test_a_save_may_not_put_on_or_change_a_discount_card() -> None:
    repairs._check_card_no(_Cursor(None), None, "")
    repairs._check_card_no(_Cursor("99908770"), 19315, "99908770")
    repairs._check_card_no(_Cursor(None), 19000, "")
    for held, sent in ((None, "99908770"), ("99908770", ""), ("99908770", "111111")):
        with pytest.raises(repairs.RepairError, match="цонхоор"):
            repairs._check_card_no(_Cursor(held), 19000, sent)
    with pytest.raises(repairs.RepairError, match="цонхоор"):
        repairs._check_card_no(_Cursor(None), None, "111111")
