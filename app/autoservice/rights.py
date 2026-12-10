"""The desktop AutoService program's user rights (SECURITY.RGHT_SERV), read the way the desktop reads them.

Source: the desktop program (github infosystems-mn/autoservice, Source_XData/Source_Service). Each rule below names
the file and line it copies.

- A right is a short code; a user holds it when the code occurs anywhere in RGHT_SERV: a plain substring test,
  `Pos(CheckRight, dm1.UserRight) > 0` (dm.pas:1149 ChkMACSRight). So "allain1kin" holds all, ai, n1 and ki.
- The codes (AccInit.pas:478-505): g general accountant, j boss (read only), all every right, ai / n1 aggregate
  repair engineer / accountant, ki / n2 body repair engineer / accountant, tt / tm teller / teller manager.
- SYSDBA is given g + n1 + n2 + tm + all whatever its row says (car_main.pas:1303).

Login and /me report them so the web can hide what a user may not do, and the API refuses (403) what they do not
allow (guard.py; settings.AUTOSERVICE_ENFORCE_RIGHTS, default True, turns that off).

The desktop's second layer, the per-window SECURITY_DETAIL rows (used when SECURITY.USE_DETAIL = 'y'), is not read.
"""

from typing import Any

GENERAL = "g"
BOSS = "j"
ALL = "all"
AGGREG = "ai"
AGGREG_ACNT = "n1"
KUZOV = "ki"
KUZOV_ACNT = "n2"
TELLER = "tt"
TELLER_MGR = "tm"
# MACS's own codes that some windows also accept (AccInit.pas:479-487); tested as substrings like the rest.
CASH, CASH_KEEPER, RECPAY, ITEM, ITEM_KEEPER, ASSET = "c", "kn", "rp", "i", "bn", "a"

# Any one of these lets a user into the program at all (car_main.pas:1315-1328).
APP_CODES = (GENERAL, AGGREG, AGGREG_ACNT, KUZOV, KUZOV_ACNT, TELLER, TELLER_MGR, BOSS, ALL)

# j is the boss: "дарга буюу зөвхөн SELECT эрхтэй хэрэглэгч" (AccInit.pas:488). A window opened with j shows its data
# but writes nothing (the desktop leaves that to SECURITY_DETAIL); the web reads a window's open codes without j as
# the right to write there.
WRITE_CODES = tuple(c for c in APP_CODES if c != BOSS)  # the web's own screens: bookings, diagnosis

SYSDBA_RIGHTS = GENERAL + AGGREG_ACNT + KUZOV_ACNT + TELLER_MGR + ALL  # car_main.pas:1304


def effective(username: str, rights_serv: str | None) -> str:
    """The rights string the desktop works with for this user: SYSDBA's fixed set, otherwise RGHT_SERV trimmed."""
    if username.strip().upper() == "SYSDBA":
        return SYSDBA_RIGHTS
    return (rights_serv or "").strip()


def has(rights: str, code: str) -> bool:
    """ChkMACSRight: the code occurs in the rights string. An empty code is never held (Delphi Pos('', s) = 0)."""
    return bool(code) and code in rights


def any_of(rights: str, *codes: str) -> bool:
    return any(has(rights, c) for c in codes)


def same_user(a: str | None, b: str | None) -> bool:
    """The desktop compares UpperCase(REG_USER) with the logged-in name (order_aggreg.pas:1625)."""
    return bool((a or "").strip()) and (a or "").strip().upper() == (b or "").strip().upper()


def permissions(rights: str) -> dict[str, Any]:
    """What this rights string allows, by screen, as the desktop decides it.

    A repair card is edited (header, works, parts, finish, delete) by its shop's accountant, or by its engineer
    when they registered the card: `n1 or (ai and REG_USER = me)` (order_aggreg.pas:1624, 1798, 1812, 2521, 2879,
    2900, 2916, 3174, 3187, 3203). The body-repair unit checks its menu and view with ki / n2 (car_main.pas:1662,
    order_kuzov.pas:1000) but its edit checks with the aggregate codes n1 / ai (order_kuzov.pas, 31 places), an
    oversight: the web accepts either pair on a body card, so nobody loses what the desktop lets them do.
    """

    def can(*codes: str) -> bool:
        return any_of(rights, *codes)

    return {
        "use_app": can(*APP_CODES),
        "aggregate": {
            # mnAggregCards (car_main.pas:1643) and EnterServCard1 (order_aggreg.pas:1052)
            "view": can(ALL, GENERAL, BOSS, AGGREG, AGGREG_ACNT),
            "edit_any": can(AGGREG_ACNT),
            "edit_own": can(AGGREG),
            # The header discount and the garage days / price (order_aggreg.pas:1105, 1113-1114).
            "garage": can(ALL, AGGREG_ACNT),
        },
        "body": {
            # mnKuzovCards (car_main.pas:1662) and order_kuzov.pas:1000
            "view": can(ALL, GENERAL, BOSS, KUZOV, KUZOV_ACNT),
            "edit_any": can(KUZOV_ACNT, AGGREG_ACNT),
            "edit_own": can(KUZOV, AGGREG),
            # The body unit checks its own accountant here (order_kuzov.pas:1054-1057).
            "garage": can(ALL, KUZOV_ACNT),
        },
        # The payment window itself (FinTrns_Srv.pas:174); the card's edit right is needed too (order_aggreg.pas:1624).
        "pay": can(GENERAL, AGGREG_ACNT, KUZOV_ACNT, BOSS, ALL),
        # Changing or deleting someone else's payment line (order_aggreg.pas:2401, 3865); one's own needs no right.
        "payments_any_user": can(ALL),
        # "Буцаах": reopen a finished card (order_aggreg.pas:4445, order_kuzov.pas:3992).
        "undo": can(ALL),
        # The card's discount field (order_aggreg.pas:1105).
        "card_discount": can(ALL, AGGREG_ACNT),
        # The internal-expense account of a card: read-only without g / n1, on body cards too (order_aggreg.pas:1311,
        # order_kuzov.pas:1237). The card's "settle later" box takes no right (order_aggreg.pas:1302 runs after 1115).
        "expense_account": can(GENERAL, AGGREG_ACNT),
        # Teller module menu (car_main.pas:1683).
        "teller": can(ALL, BOSS, TELLER_MGR, TELLER),
        # Teller codes (Teller_cod.pas): opened with g / tm / j / all (:53-58), changed by tm only (:65).
        "teller_codes": {"view": can(GENERAL, TELLER_MGR, BOSS, ALL), "edit": can(TELLER_MGR)},
        # The teller windows (Source_Teller), each opened with its own codes; j only reads, as everywhere on the web.
        # Model -> parts (model_ref.pas:163) and catalog entry (edit_part.pas:203): g / tm / j / all; only tm
        # links two parts (edit_part.pas gbxSyncronize). Part search with its talon (find_parts.pas:380), the quest
        # (parts_order.pas) and the report (TellerReport.pas): g / tt / tm / j / all. Asked parts (quest_lst.pas):
        # g / tm / j / all. Without tm a user sees only their own talons and quests.
        "teller_windows": {
            "catalog": can(GENERAL, TELLER_MGR, BOSS, ALL),
            "catalog_edit": can(GENERAL, TELLER_MGR, ALL),
            "sync": can(TELLER_MGR),
            "search": can(GENERAL, TELLER, TELLER_MGR, BOSS, ALL),
            "docs_edit": can(GENERAL, TELLER, TELLER_MGR, ALL),
            "asked": can(GENERAL, TELLER_MGR, BOSS, ALL),
            "manager": can(TELLER_MGR),
        },
        # Захиалгын модуль: its windows open with g / j / all (car_main.pas MenuItemClick); j reads only. What a user
        # may do inside is their SECURITY.ENQ_UTYPE (orders.py).
        "orders": {"view": can(GENERAL, BOSS, ALL), "edit": can(GENERAL, ALL)},
        # User rights, password and configuration buttons (car_main.pas:1639-1641).
        "admin": can(ALL),
        # Хэрэглэгчийн эрх өөрчлөх window (UserList.pas:76-102, ChngRght.pas:101-103): g / j / all open it; j is
        # read-only as everywhere on the web.
        "users": {"view": can(GENERAL, BOSS, ALL), "edit": can(GENERAL, ALL)},
        # Price quotes (EditPriceVote.pas): opened with 525-531, lines changed with 1256-1408.
        "quotes": {
            "view": can(GENERAL, AGGREG, AGGREG_ACNT, KUZOV, KUZOV_ACNT, BOSS, ALL),
            "edit_any": can(AGGREG_ACNT),
            "edit_own": can(AGGREG),
        },
        # Car types, makes, manufacturers, work types and works (car_ref.pas:100-107), without j.
        "dirs_write": can(GENERAL, AGGREG, AGGREG_ACNT, KUZOV, KUZOV_ACNT, TELLER_MGR, ALL),
        # Ажил үйлчилгээ and Ажлын ангилал (WS_works.pas: dscWorks.AutoEdit := ChkMACSRight(rgAll)).
        "works_write": can(ALL),
        # Засварчид, инженерүүд (emp_autoservice.pas EnterAutosrvEmps): the window opens with g / n1 / n2 / j / all and
        # its arrows write at once; j reads only, as everywhere on the web.
        "mechanics": {
            "view": can(GENERAL, AGGREG_ACNT, KUZOV_ACNT, BOSS, ALL),
            "edit": can(GENERAL, AGGREG_ACNT, KUZOV_ACNT, ALL),
        },
        # Customers (NEWCUST.pas:168-178).
        "customers_write": can(
            ALL, GENERAL, AGGREG_ACNT, KUZOV_ACNT, CASH, CASH_KEEPER, RECPAY, ITEM, ITEM_KEEPER, ASSET
        ),
        "vehicles": {
            # A new vehicle owner (NewCarOwner.pas:141-147, without j) ...
            "add": can(GENERAL, AGGREG, AGGREG_ACNT, KUZOV, KUZOV_ACNT, ALL),
            # ... changing or deleting one (NewCarOwner.pas:172, CarOwners.pas:187, 201).
            "edit": can(ALL, AGGREG_ACNT, KUZOV_ACNT),
        },
        # Promotions, DISCOUNTWORK_HEADER (DiscountWorkEdit.pas:102-108), without j.
        "promotions_write": can(GENERAL, AGGREG, AGGREG_ACNT, KUZOV, KUZOV_ACNT, ALL),
        # Discount settings, DISCOUNT_HEADER (Discounts.pas:164).
        "discounts_write": can(ITEM, ALL),
        # Discount cards (DiscountCustomer.pas): the desktop leaves them to SECURITY_DETAIL, which the web does not
        # read, so they follow the directories' rule.
        "cards_write": can(GENERAL, AGGREG, AGGREG_ACNT, KUZOV, KUZOV_ACNT, TELLER_MGR, ALL),
        # The configuration window (car_cfg.pas:272).
        "settings_advanced": can(GENERAL, BOSS, ALL),
        # ... and its «Хадгалах» (btnPost, SECURITY_DETAIL update): j reads only, as everywhere on the web.
        "settings_edit": can(GENERAL, ALL),
        # Хэрэглэгчийн дансны тохиргоо (UserAcc.pas EnterUserAcc: all / g).
        "user_accounts_write": can(GENERAL, ALL),
        # The web's own screens (online bookings, diagnosis): anyone in the program but a read-only boss.
        "write": can(*WRITE_CODES),
    }


def _shop(kind: int) -> str:
    return "body" if kind == 2 else "aggregate"  # SERVCARDS.SERVCARD_TYPE: 1 aggregate, 2 body (repairs.py)


def can_edit_card(rights: str, kind: int, reg_user: str | None, username: str) -> bool:
    """May this user change (or delete, finish) a repair card registered by `reg_user`? A new card is the user's own."""
    p = permissions(rights)[_shop(kind)]
    return p["edit_any"] or (p["edit_own"] and (reg_user is None or same_user(reg_user, username)))


def can_pay(rights: str, kind: int, reg_user: str | None, username: str) -> bool:
    """May this user take a payment on the card: the card's edit right (order_aggreg.pas:1624) and the payment
    window's (FinTrns_Srv.pas:174)."""
    return can_edit_card(rights, kind, reg_user, username) and permissions(rights)["pay"]


def can_edit_quote(rights: str, reg_user: str | None, username: str) -> bool:
    """May this user change (or delete) a price quote registered by `reg_user` (EditPriceVote.pas:1256 and on:
    n1, or ai on one's own quote). A new quote is the user's own."""
    p = permissions(rights)["quotes"]
    return p["edit_any"] or (p["edit_own"] and (reg_user is None or same_user(reg_user, username)))


def can_change_payment(rights: str, payment_user: str | None, username: str) -> bool:
    """May this user change or delete a payment line written by `payment_user` (order_aggreg.pas:2401, 3865)."""
    return has(rights, ALL) or same_user(payment_user, username)
