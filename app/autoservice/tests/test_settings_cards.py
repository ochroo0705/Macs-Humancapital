"""Saving the configuration window (car_cfg.pas), user accounts (UserAcc.pas) and discount cards
(DiscountCustomer.pas, incrementKartBonus.pas, discountAmount_Configs.pas) against the desktop. No database:
a scripted cursor answers each SELECT by the start of its SQL."""

import base64
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from autoservice import cards_edit, promotions, rights, settings_edit


class Cursor:
    def __init__(self, answers: dict[str, list[tuple[Any, ...]]]) -> None:
        self.answers = answers
        self.sql: list[tuple[str, list[Any]]] = []
        self._rows: list[tuple[Any, ...]] = []
        self.rowcount = 1
        self._next = 500

    def execute(self, sql: str, params: list[Any] | None = None) -> None:
        self.sql.append((sql, list(params or [])))
        if "GEN_ID" in sql:
            self._next += 1
            self._rows = [(self._next,)]
            return
        self._rows = next((rows for start, rows in self.answers.items() if sql.startswith(start)), [])

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows


class Connection:
    def __init__(self, cursor: Cursor) -> None:
        self.c = cursor

    @contextmanager
    def cursor(self) -> Iterator[Cursor]:
        yield self.c


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> Any:
    def make(answers: dict[str, list[tuple[Any, ...]]] | None = None) -> Cursor:
        c = Cursor(answers or {})
        for module in (settings_edit, cards_edit):
            monkeypatch.setattr(module, "connection", Connection(c))
        return c

    return make


# ---------- rights ----------


@pytest.mark.parametrize(("code", "edit"), [("g", True), ("all", True), ("j", False), ("ai", False)])
def test_settings_and_user_accounts_rights(code: str, edit: bool) -> None:
    p = rights.permissions(code)
    assert p["settings_edit"] is edit  # car_cfg EnterConfig: g / j / all, and j reads only on the web
    assert p["user_accounts_write"] is edit  # UserAcc EnterUserAcc: all / g


def test_cards_rights_follow_the_directories() -> None:
    for code in ("g", "ai", "n1", "tm", "all"):
        assert rights.permissions(code)["cards_write"]
    assert not rights.permissions("j")["cards_write"]


# ---------- INFO ----------


def test_main_settings_map_to_info_columns(db: Any) -> None:
    db({"SELECT ACCOUNT_TYPE": [("51 ",)], "SELECT 1 FROM ITEM": [(1,)]})
    out = settings_edit.parse_main(
        {
            "by_hours": True,
            "lock_seconds": "300",
            "act_text": " Акт ",
            "shops": {"agg": {"income_account": {"number": "5101-000"}, "segment": "AG", "item_id": 7}},
        }
    )
    assert out == {
        "IS_PEOPLETIME": 1,
        "RECLAM_SEC": 300,
        "AKT_TXT": "Акт",
        "AGGREG_INCACC": "5101-000",
        "AGGREG_SEGMENT": "AG",
        "ITEM_IDENT": 7,
    }


def test_income_account_must_be_type_51(db: Any) -> None:
    db({"SELECT ACCOUNT_TYPE": [("12",)]})
    with pytest.raises(settings_edit.SettingsError, match="51 төрлийн"):
        settings_edit.parse_main({"shops": {"body": {"income_account": "1201-000"}}})


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"lock_seconds": -1}, "Амрах хугацаа"),
        ({"act_text": "x" * 101}, "хэт урт"),
        ({}, "Өөрчлөх утга алга"),
        ({"shops": {"agg": {"segment": "x" * 9}}}, "Сегмент"),
    ],
)
def test_main_settings_refused(db: Any, body: dict[str, Any], message: str) -> None:
    db()
    with pytest.raises(settings_edit.SettingsError, match=message):
        settings_edit.parse_main(body)


def test_missing_account_and_item(db: Any) -> None:
    db()
    with pytest.raises(settings_edit.SettingsError, match="9999 данс олдсонгүй"):
        settings_edit.parse_main({"shops": {"agg": {"discount_account": "9999"}}})
    # «Бараа материалын данс» is a plain text box on the desktop (car_cfg.dfm STORE_ACC: TcxDBTextEdit)
    assert settings_edit.parse_main({"store_account": "9999"}) == {"STORE_ACC": "9999"}
    with pytest.raises(settings_edit.SettingsError, match="Ажил <-> Бараа"):
        settings_edit.parse_main({"shops": {"agg": {"item_id": 5}}})


def test_save_main_is_one_update(db: Any) -> None:
    c = db()
    settings_edit.save_main({"IS_PEOPLETIME": 0, "RECLAM_SEC": 60})
    assert c.sql == [("UPDATE INFO SET IS_PEOPLETIME = %s, RECLAM_SEC = %s", [0, 60])]


# ---------- pictures ----------

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 20


def test_picture_accepts_an_image_or_null() -> None:
    url = "data:image/png;base64," + base64.b64encode(PNG).decode()
    assert settings_edit.parse_picture({"data": url}) == PNG
    assert settings_edit.parse_picture({"data": None}) is None
    with pytest.raises(settings_edit.SettingsError, match="PNG, JPEG"):
        settings_edit.parse_picture({"data": base64.b64encode(b"hello").decode()})
    with pytest.raises(settings_edit.SettingsError, match="2 MB"):
        settings_edit.parse_picture({"data": base64.b64encode(PNG + b"\0" * (2 * 1024 * 1024)).decode()})


# ---------- Advanced ----------


def test_user_list_saved_only_while_its_switch_is_on(db: Any) -> None:
    c = db({"SELECT USER_NAME FROM SECURITY": [("SYSDBA",), ("cash",)]})
    data = settings_edit.parse_advanced(
        {"options": {"edit_price": True}, "price_users": ["sysdba", "CASH"], "discount_users": ["cash"]}
    )
    assert data["price_users"] == ["SYSDBA", "cash"]
    settings_edit.save_advanced(data)
    values = {p[1]: p[0] for sql, p in c.sql if sql.startswith("UPDATE MACS_OPTIONS")}
    assert values[3003] == "True" and values[3001] == "False"
    assert values[3004] == "SYSDBA,cash"
    assert 3007 not in values  # «хөнгөлөлтийн хувийг засах» is off: its list is left as it was


def test_unknown_user_refused(db: Any) -> None:
    db({"SELECT USER_NAME FROM SECURITY": [("sysdba",)]})
    with pytest.raises(settings_edit.SettingsError, match="«bob» хэрэглэгч олдсонгүй"):
        settings_edit.parse_advanced({"options": {}, "price_users": ["bob"]})


def test_user_accounts_columns(db: Any) -> None:
    db({"SELECT ACCOUNT_TYPE": [("31",)], "SELECT 1 FROM CUSTOMER": [(1,)]})
    assert settings_edit.parse_user_accounts({"agg_settlement": "1207-001", "pay_customer_id": 4}) == {
        "AGGREG_ACC": "1207-001",
        "AGR_CRCUST": 4,
    }


# ---------- discount cards ----------


def test_new_card_defaults_as_qryDiscardNewRecord(db: Any) -> None:
    c = db()
    data = cards_edit.parse_card(c, {"dcode": -1, "card_no": " 123 "}, None)
    assert data["CARDNO"] == "123"
    assert data["CUST_C1"] == data["CUST_C2"] == data["DISCOUNT_PERCENT"] == 0
    assert data["VALID_DAYS"] == 0 and data["VALID_SINCE"] is not None


@pytest.mark.parametrize(
    ("answers", "body", "message"),
    [
        ({}, {"dcode": -1}, "Картын дугаарыг оруулна уу"),
        ({"SELECT 1 FROM DIS_CARD WHERE TRIM": [(1,)]}, {"dcode": -1, "card_no": "1"}, "давхардаж"),
        ({}, {"dcode": -3, "card_no": "1"}, "Хүчинтэй хугацааг"),
        ({}, {"dcode": 77, "card_no": "1"}, "төрөл олдсонгүй"),
        ({}, {"dcode": -2, "card_no": "1", "percent": 120}, "Хөнгөлөлтийн хувь"),
    ],
)
def test_card_refused(db: Any, answers: dict[str, Any], body: dict[str, Any], message: str) -> None:
    c = db(answers)
    with pytest.raises(cards_edit.CardError, match=message):
        cards_edit.parse_card(c, body, None)


def test_limit_setting_only_on_a_money_card(db: Any) -> None:
    c = db({"SELECT 1 FROM DIS_CARD_CONFIG": [(1,)]})
    assert cards_edit.parse_card(c, {"dcode": -4, "card_no": "1", "config_id": 9}, None)["CONFIG_IDENT"] == 9
    assert cards_edit.parse_card(c, {"dcode": -1, "card_no": "1", "config_id": 9}, None)["CONFIG_IDENT"] is None
    assert cards_edit.parse_card(c, {"dcode": -4, "card_no": "1", "config_id": -1}, None)["CONFIG_IDENT"] is None


def test_bonus_only_for_a_bonus_card(db: Any) -> None:
    db({"SELECT DCODE FROM DIS_CARD": [(-2,)]})
    with pytest.raises(cards_edit.CardError, match="бонус цуглуулах"):
        cards_edit.add_bonus(5, {"amount": 100})
    c = db({"SELECT DCODE FROM DIS_CARD": [(-1,)]})
    cards_edit.add_bonus(5, {"amount": 100})
    insert = next(p for sql, p in c.sql if sql.startswith("INSERT INTO DISCOUNT_TRANS"))
    assert insert[1:3] == [5, 100.0]


def test_interval_bounds() -> None:
    assert cards_edit.parse_interval({"min": 0, "max": 1000, "percent": 5}) == [0, 1000, 5]
    with pytest.raises(cards_edit.CardError, match="доод дүнгээс бага"):
        cards_edit.parse_interval({"min": 500, "max": 100, "percent": 5})


def test_store_once_and_goods_only_for_type_1(db: Any) -> None:
    db({"SELECT 1 FROM DIS_CARD_CONFIG WHERE": [(1,)], "SELECT 1 FROM DIS_CARD_CONFIG_DETAIL": [(1,)]})
    with pytest.raises(cards_edit.CardError, match="Дэлгүүр жагсаалтад нэмэгдсэн"):
        cards_edit.add_store(3, {"store_id": 10, "type": 0})
    db({"SELECT DTYPE": [(0,)]})
    with pytest.raises(cards_edit.CardError, match="Зөвхөн сонгосон"):
        cards_edit.add_good(4, {"ref": 1})


def test_promotion_account_kept_when_not_sent() -> None:
    body = {"name": "Тос", "lines": []}
    assert promotions.parse(body)["account"] is None
    assert promotions.parse({**body, "account": "5103"})["account"] == "5103"
