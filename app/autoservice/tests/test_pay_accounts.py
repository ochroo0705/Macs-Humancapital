"""Payment journal accounts picked as the desktop's FinTrns_Srv.pas picks them. No database."""

from typing import Any

import pytest
from django.test import Client
from pytest import MonkeyPatch

from autoservice import pay_accounts as pa
from autoservice import repairs, tokens

# The dev database's payment methods (BANKS by DESCRIPTION) and shop setup.
BANKS = (
    pa.Bank(-4, "PASS", "", None),
    pa.Bank(-3, "QPay", "", None),
    pa.Bank(21, "БЭЛНЭЭР", "1001-000", None),
    pa.Bank(-2, "Бэлнээр", "", None),
    pa.Bank(-1, "Зээлээр", "", None),
    pa.Bank(19, "ХХБ", "1101-000", None),
    pa.Bank(20, "ХХБ-ПОС", "1101-004", None),
)


def setup(**kw: Any) -> pa.Setup:
    base: dict[str, Any] = dict(
        use_bank_account=True,
        banks=BANKS,
        user_account="",
        user_customer=None,
        shop_account="1207-001",
        shop_customer=4348,
    )
    base.update(kw)
    return pa.Setup(**base)


def test_bank_accounts_offer_only_methods_with_an_account_for_the_shop_customer() -> None:
    got = pa.methods(setup())
    assert [(m.id, m.account, m.customer) for m in got] == [
        (21, "1001-000", 4348),
        (19, "1101-000", 4348),
        (20, "1101-004", 4348),
    ]


def test_a_method_customer_wins_and_negative_methods_get_none() -> None:
    banks = (pa.Bank(19, "ХХБ", "1101-000", 777), pa.Bank(-3, "QPay", "1101-009", None), pa.Bank(5, "X", "1", 0))
    got = {m.id: m.customer for m in pa.methods(setup(banks=banks))}
    # bank_id < 0 without a customer: the desktop has no user customer there (it reads it only with the option off)
    assert got == {19: 777, -3: None, 5: None}  # 0 is written as NULL


def test_user_cash_account_when_bank_accounts_are_off() -> None:
    got = pa.methods(setup(use_bank_account=False, user_account="1201-001", user_customer=4395))
    assert len(got) == len(BANKS)  # every method, even those without an account
    assert {(m.account, m.customer) for m in got} == {("1201-001", 4395)}
    shop = pa.methods(setup(use_bank_account=False, user_account="1201-001", user_customer=None))
    assert {m.customer for m in shop} == {4348}


def test_no_cash_account_no_payment() -> None:
    with pytest.raises(pa.AccountError, match="кассын дансны"):
        pa.methods(setup(use_bank_account=False))


def test_method_must_be_offered() -> None:
    assert pa.method(setup(), 20).account == "1101-004"
    with pytest.raises(pa.AccountError):
        pa.method(setup(), -2)  # no account with bank accounts on
    with pytest.raises(pa.AccountError):
        pa.method(setup(), 999)


def test_credit_is_the_shop_receivable_for_the_card_customer() -> None:
    assert pa.credit(setup(), 4895) == ("1207-001", 4895)
    assert pa.credit(setup(), None) == ("1207-001", 4348)
    with pytest.raises(pa.AccountError, match="тооцооны дансны"):
        pa.credit(setup(shop_account=""), 4895)


class _Cursor:
    def __init__(self, answers: list[Any]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, list[Any]]] = []
        self.last: Any = None

    def execute(self, sql: str, params: list[Any] | None = None) -> None:
        self.calls.append((sql, list(params or [])))
        self.last = self.answers.pop(0)

    def fetchone(self) -> Any:
        return self.last

    def fetchall(self) -> Any:
        return self.last


def test_load_reads_the_body_shop_and_the_user_only_with_the_option_off() -> None:
    c = _Cursor([("False",), ("1207-002   ", 9), [(19, "ХХБ ", "1101-000  ", None)], ("1201-001  ", 4395)])
    s = pa.load(c, "dashnyam", pa.BODY)
    assert s == pa.Setup(False, (pa.Bank(19, "ХХБ", "1101-000", None),), "1201-001", 4395, "1207-002", 9)
    assert "KUZOV_ACCRP" in c.calls[1][0] and c.calls[3][1] == ["DASHNYAM"]
    on = _Cursor([("True",), ("1207-001", 4348), []])
    assert pa.load(on, "dashnyam").use_bank_account and len(on.calls) == 3  # no SECURITY read


def test_payment_methods_route_answers_the_reason_instead_of_failing(monkeypatch: MonkeyPatch) -> None:
    def missing(user: str) -> list[dict[str, Any]]:
        assert user == "kasa"
        raise pa.AccountError(pa.USER_CASH_MISSING)

    monkeypatch.setattr(repairs, "pay_methods", missing)
    token, _ = tokens.issue("kasa", "")
    r = Client().get("/api/autoservice/payment-methods", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200 and r.json() == {"results": [], "problem": pa.USER_CASH_MISSING}
