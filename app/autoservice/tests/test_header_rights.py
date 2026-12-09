"""Header fields the desktop disables for users without their right (order_aggreg.pas:1105-1115, 1311;
order_kuzov.pas:1054-1058, 1237): the garage needs all or the shop's accountant, the internal-expense account
g or n1 on either shop. The "settle later" box takes no right."""

from typing import Any

from autoservice import repairs, rights


def _data(kind: int = repairs.AGGREGATE, **over: Any) -> dict[str, Any]:
    return {"kind": kind, "garage": 0, "internal": False, "expense_acct": "", "settle_later": False} | over


def _stored(**over: Any) -> dict[str, Any]:
    return {"garage_on": False, "garage": 0.0, "expense_acct": None} | over


def _perms(code: str) -> dict[str, Any]:
    return rights.permissions(code)


def test_garage_needs_the_shops_accountant() -> None:
    data = _data(garage=15000)
    assert repairs.header_refusal(data, None, _perms("ai"), "") == repairs.GARAGE_RIGHT
    assert repairs.header_refusal(_data(garage=15000), None, _perms("n1"), "") is None
    assert repairs.header_refusal(_data(garage=15000), None, _perms("all"), "") is None
    # Body cards check n2 there, not n1 (order_kuzov.pas:1054).
    body = repairs.BODY
    assert repairs.header_refusal(_data(body, garage=15000), None, _perms("n1"), "") == repairs.GARAGE_RIGHT
    assert repairs.header_refusal(_data(body, garage=15000), None, _perms("n2"), "") is None


def test_an_engineer_keeps_the_garage_the_card_holds() -> None:
    held = _stored(garage_on=True, garage=5000.0)
    assert repairs.header_refusal(_data(garage=5000), held, _perms("ai"), "") is None
    assert repairs.header_refusal(_data(garage=0), held, _perms("ai"), "") == repairs.GARAGE_RIGHT


def test_settle_later_takes_no_right() -> None:
    assert repairs.header_refusal(_data(settle_later=True), _stored(), _perms("ai"), "") is None


def test_expense_account_needs_g_or_n1_on_both_shops() -> None:
    assert repairs.header_refusal(_data(internal=True, expense_acct="7003-003"), None, _perms("g"), "7001") is None
    assert repairs.header_refusal(_data(internal=True, expense_acct="7003-003"), None, _perms("n1"), "7001") is None
    refused = _data(repairs.BODY, internal=True, expense_acct="7003-003")
    assert repairs.header_refusal(refused, None, _perms("n2"), "7001") == repairs.EXPENSE_RIGHT


def test_without_the_right_a_new_internal_card_gets_the_info_account() -> None:
    data = _data(internal=True)
    assert repairs.header_refusal(data, None, _perms("ai"), "7001-001") is None
    assert data["expense_acct"] == "7001-001"
    # Sending that same account is fine; another one is not.
    assert repairs.header_refusal(_data(internal=True, expense_acct="7001-001"), None, _perms("ai"), "7001-001") is None
    assert (
        repairs.header_refusal(_data(internal=True, expense_acct="7003-003"), None, _perms("ai"), "7001-001")
        == repairs.EXPENSE_RIGHT
    )


def test_without_the_right_a_saved_card_keeps_its_account() -> None:
    held = _stored(expense_acct="7003-003 ")
    data = _data(internal=True)
    assert repairs.header_refusal(data, held, _perms("ai"), "7001-001") is None
    assert data["expense_acct"] == "7003-003"
    assert repairs.header_refusal(_data(internal=True, expense_acct="7001-001"), held, _perms("ai"), "") == (
        repairs.EXPENSE_RIGHT
    )
