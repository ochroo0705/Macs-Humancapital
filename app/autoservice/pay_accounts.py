"""The accounts and customers of a repair card's payment (one JOURNAL row, JOURNALCODE 'GEN'), picked as the desktop's
"Мөнгөн орлого бүртгэх" window picks them (Source_Service/FinTrns_Srv.pas: EnterJournal and btnPostClick).

Debit (the money comes in to):
  * option CARSERVICE_USEBANKACC on: each payment method (BANKS row) with an account (RECACC) is offered and debited;
    a method without one is not offered. Its customer is BANKS.RECCUST_IDENT; without one, the shop's customer
    (INFO.AGGREG_CUST / KUZOV_CUST) for bank_id > 0, none for bank_id < 0 (the desktop reads the user's customer only
    when the option is off, so there it has 0 and writes NULL).
  * option off: every BANKS row is offered and all of them debit the user's cash account (SECURITY.KN_DBACC) for the
    user's customer (SECURITY.CUST_IDENT), else the shop's customer. A user without a cash account cannot take money.
Credit (the card's debt is settled on): the shop's receivable account (INFO.AGGREG_ACCRP / KUZOV_ACCRP) for the card's
customer (SERVCARDS.REQCUST_IDENT, else the shop's customer: order_aggreg.pas:1643, order_kuzov.pas:1558).
A customer id that is not above 0 is written as NULL, as the desktop does.
"""

from dataclasses import dataclass
from typing import Any

from autoservice.quotes import QuoteError

AGGREGATE, BODY = 1, 2  # SERVCARDS.SERVCARD_TYPE, as repairs.py

USER_CASH_MISSING = "Энэ хэрэглэгчийн кассын дансны тохиргоо дутуу байна!"
SHOP_ACCOUNT_MISSING = "Автосервисийн тооцооны дансны тохиргоо дутуу байна!"


class AccountError(QuoteError):
    """A payment cannot be written because an account is not set up."""


@dataclass(frozen=True)
class Bank:
    """A BANKS row: a payment method."""

    id: int
    name: str
    account: str  # RECACC, trimmed; "" when none
    customer: int | None  # RECCUST_IDENT


@dataclass(frozen=True)
class Method:
    """A payment method as offered to this user: what its JOURNAL row debits."""

    id: int
    name: str
    account: str
    customer: int | None


@dataclass(frozen=True)
class Setup:
    """What the accounts are picked from."""

    use_bank_account: bool  # option CARSERVICE_USEBANKACC
    banks: tuple[Bank, ...]  # in the desktop's order (BANKS by DESCRIPTION)
    user_account: str  # SECURITY.KN_DBACC of the user, trimmed
    user_customer: int | None  # SECURITY.CUST_IDENT
    shop_account: str  # INFO.AGGREG_ACCRP / KUZOV_ACCRP, trimmed
    shop_customer: int | None  # INFO.AGGREG_CUST / KUZOV_CUST


def _customer(value: int | None) -> int | None:
    return value if value is not None and value > 0 else None


def methods(s: Setup) -> list[Method]:
    """The payment methods the user may take money with, each with the account and customer it debits."""
    if s.use_bank_account:
        out = []
        for b in s.banks:
            if not b.account:
                continue
            if b.customer is not None:
                customer = b.customer
            else:
                customer = None if b.id < 0 else s.shop_customer
            out.append(Method(b.id, b.name, b.account, _customer(customer)))
        return out
    if not s.user_account:
        raise AccountError(USER_CASH_MISSING)
    customer = _customer(s.user_customer) or s.shop_customer
    return [Method(b.id, b.name, s.user_account, _customer(customer)) for b in s.banks]


def method(s: Setup, bank_id: int) -> Method:
    for m in methods(s):
        if m.id == bank_id:
            return m
    raise AccountError("Төлбөрийн төрөл олдсонгүй эсвэл данс нь тохируулаагүй байна.")


def credit(s: Setup, card_customer: int | None) -> tuple[str, int | None]:
    """The receivable account and customer a payment of the card settles."""
    if not s.shop_account:
        raise AccountError(SHOP_ACCOUNT_MISSING)
    return s.shop_account, _customer(card_customer) or _customer(s.shop_customer)


# --- reading the setup ---------------------------------------------------------------------------------------------


def _trim(value: Any) -> str:
    return str(value or "").strip()


def load(c: Any, user: str, kind: int = AGGREGATE) -> Setup:
    """Read the setup with an open cursor (dm.pas LoadMacsOption, qryInfo, qryBank, qrySecurity)."""
    c.execute("SELECT VAL FROM MACS_OPTIONS WHERE UPPER(IDENT) = 'CARSERVICE_USEBANKACC'")
    row = c.fetchone()
    use_bank = _trim(row[0] if row else "").lower() == "true"  # the desktop compares with 'True'
    prefix = "KUZOV" if kind == BODY else "AGGREG"
    c.execute(f"SELECT {prefix}_ACCRP, {prefix}_CUST FROM INFO")  # noqa: S608 - prefix is one of two constants
    info = c.fetchone() or (None, None)
    c.execute("SELECT BANK_ID, DESCRIPTION, RECACC, RECCUST_IDENT FROM BANKS ORDER BY DESCRIPTION")
    banks = tuple(Bank(int(i), _trim(n), _trim(a), cu) for i, n, a, cu in c.fetchall())
    user_account, user_customer = "", None
    if not use_bank:
        c.execute("SELECT KN_DBACC, CUST_IDENT FROM SECURITY WHERE UPPER(USER_NAME) = %s", [_trim(user).upper()])
        sec = c.fetchone()
        if sec:
            user_account, user_customer = _trim(sec[0]), sec[1]
    return Setup(use_bank, banks, user_account, user_customer, _trim(info[0]), info[1])
