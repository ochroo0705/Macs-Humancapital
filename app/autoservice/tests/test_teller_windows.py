"""Teller windows (teller_catalog.py, teller_docs.py, views_teller.py) against the desktop's Source_Teller. No database:
what the routes read or write is replaced."""

import contextlib
import json
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
from django.test import Client
from pytest import MonkeyPatch
from pytest_django.fixtures import SettingsWrapper

from autoservice import rights, teller_catalog, teller_docs, tokens, views_teller


@pytest.fixture(autouse=True)
def enforce(settings: SettingsWrapper, monkeypatch: MonkeyPatch) -> None:
    settings.AUTOSERVICE_ENFORCE_RIGHTS = True
    monkeypatch.setattr(views_teller.transaction, "atomic", contextlib.nullcontext)


def call(method: str, path: str, rights_serv: str, body: Any = None, user: str = "someone") -> Any:
    token, _ = tokens.issue(user, "", rights_serv)
    auth = {"Authorization": f"Bearer {token}"}
    url = "/api/autoservice/" + path
    if method == "get":
        return Client().get(url, headers=auth)
    data = json.dumps(body) if body is not None else ""
    return getattr(Client(), method)(url, data=data, content_type="application/json", headers=auth)


def msg(r: Any) -> str:
    return str(r.json()["error"]["message"])


# --- rights per window ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        # catalog, catalog_edit, sync, search, docs_edit, asked, manager
        ("g", (True, True, False, True, True, True, False)),
        ("j", (True, False, False, True, False, True, False)),  # the boss reads only
        ("all", (True, True, False, True, True, True, False)),
        ("tm", (True, True, True, True, True, True, True)),
        ("tt", (False, False, False, True, True, False, False)),  # a teller searches, makes talons and quests
        ("n1", (False, False, False, False, False, False, False)),
    ],
)
def test_window_rights_as_the_desktop(code: str, expected: tuple[bool, ...]) -> None:
    w = rights.permissions(code)["teller_windows"]
    keys = ("catalog", "catalog_edit", "sync", "search", "docs_edit", "asked", "manager")
    assert tuple(w[k] for k in keys) == expected


def test_windows_refuse_with_the_desktop_messages() -> None:
    assert msg(call("get", "teller/models", "tt")) == views_teller.NO_MODEL
    assert msg(call("get", "teller/items/1/catalog", "tt")) == views_teller.NO_CATALOG
    assert msg(call("get", "teller/search?mode=oem", "n1")) == views_teller.NO_SEARCH
    assert msg(call("get", "teller/quests/1", "n1")) == views_teller.NO_QUEST
    assert msg(call("get", "teller/asked", "tt")) == views_teller.NO_REPORT
    assert msg(call("get", "teller/report", "ai")) == views_teller.NO_REPORT
    r = call("post", "teller/models", "j", {"model_num": "A"})
    assert r.status_code == 403 and msg(r) == views_teller.NO_INSERT
    r = call("delete", "teller/models/3", "j")
    assert msg(r) == "Та модель сэлбэгийн мэдээлэл устгах эрхгүй!"
    assert call("post", "teller/sync", "g", {"source": 1, "dest": 2}).status_code == 403  # only tm


def test_talons_of_a_teller_are_their_own(monkeypatch: MonkeyPatch) -> None:
    seen: list[tuple[str, bool]] = []
    monkeypatch.setattr(teller_docs, "talons", lambda user, mgr: seen.append((user, mgr)) or [])
    monkeypatch.setattr(teller_docs, "quests", lambda user, mgr: seen.append((user, mgr)) or [])
    call("get", "teller/talons", "tt", user="bold")
    call("get", "teller/quests", "tm", user="sara")
    assert seen == [("bold", False), ("sara", True)]


def test_route_errors(monkeypatch: MonkeyPatch) -> None:
    def refuse(*_: Any) -> None:
        raise teller_catalog.TellerError("Дүйцүүлэх сэлбэгүүд адилхан байж болохгүй")

    monkeypatch.setattr(teller_catalog, "synchronize", refuse)
    r = call("post", "teller/sync", "tm", {"source": 1, "dest": 1})
    assert r.status_code == 400 and msg(r) == "Дүйцүүлэх сэлбэгүүд адилхан байж болохгүй"

    def missing(*_: Any) -> None:
        raise teller_catalog.NotFound

    monkeypatch.setattr(teller_catalog, "delete_oem", missing)
    assert call("delete", "teller/oem/9", "g").status_code == 404
    monkeypatch.setattr(teller_catalog, "delete_oem", lambda pk: None)
    assert call("delete", "teller/oem/9", "g").status_code == 204


def test_talon_creation_uses_the_users_teller_code(monkeypatch: MonkeyPatch) -> None:
    made: list[Any] = []
    monkeypatch.setattr(teller_docs, "teller_code", lambda user: "t01")
    monkeypatch.setattr(teller_docs, "create_talon", lambda values, user, code: made.append((values, user, code)) or 5)
    monkeypatch.setattr(teller_docs, "talon", lambda pk, user, mgr: {"id": pk})
    r = call("post", "teller/talons", "tt", {"cust_name": " Бат "}, user="bold")
    assert r.status_code == 201 and r.json() == {"id": 5}
    assert made == [({"CUST_NAME": "Бат", "CUST_IDENT": None}, "bold", "t01")]


# --- parsing ----------------------------------------------------------------------------------------------------------


def test_talon_needs_a_customer() -> None:
    with pytest.raises(teller_catalog.TellerError, match="Харилцагчийн мэдээллийг сонгоно уу"):
        teller_docs.parse_talon({"cust_name": "  "})
    assert teller_docs.parse_talon({"cust_id": 4})["CUST_IDENT"] == 4
    with pytest.raises(teller_catalog.TellerError):
        teller_docs.parse_talon({"cust_name": "x" * 31})
    v = teller_docs.parse_talon({"cust_name": "A", "reciept_no": "7", "rdate": "2026-01-02"})
    assert v["RECIEPTNO"] == 7 and v["RDATE"] == datetime(2026, 1, 2)


def test_quest_parse() -> None:
    q = teller_docs.parse_quest(
        {
            "custname": "Бат",
            "phone": "99",
            "drum": "left",
            "order_cancelled": True,
            "lines": [{"part_name": "шүүр", "quantity": "2", "price": "5000", "discount": 10}],
        }
    )
    head, lines = q["head"], q["lines"]
    assert head["CUSTNAME"] == "Бат" and head["DRUM"] == "LEFT" and head["ORDER_CANCELLED"] == "yes"
    assert head["ADDRESS"] is None and head["ADVANCE_SUM"] == Decimal("0.00")
    assert lines[0]["TOTAL"] == Decimal("10000.00") and lines[0]["PROC_N"] is None
    with pytest.raises(teller_catalog.TellerError):
        teller_docs.parse_quest({"motorsize": 99999})
    with pytest.raises(teller_catalog.TellerError):
        teller_docs.parse_quest({"lines": [{"quantity": "abc"}]})


def test_quest_totals_as_parts_order() -> None:
    # TOTAL 10000, VAT 10% = 1000, discount 10% of 11000 = 1100, advance 500 -> 10000 + 1000 - 1100 - 500
    t = teller_docs.quest_totals([{"total": 10000, "proc_n": 10, "discount": 10}], 500)
    assert t == {"total": 10000.0, "vat_total": 1000.0, "discount_total": 1100.0, "grand_total": 9400.0}


def test_day_range_end_is_exclusive() -> None:
    ops, params = teller_docs.day_range({"from": "2026-01-01", "to": "2026-02-01"})
    assert ops == [">=", "<"] and params == [datetime(2026, 1, 1), datetime(2026, 2, 1)]
    with pytest.raises(teller_catalog.TellerError):
        teller_docs.day_range({"from": "x"})


def test_text_and_ids() -> None:
    assert teller_catalog.text({"a": " sg5 "}, "a", "A", 30, upper=True) == "SG5"
    with pytest.raises(teller_catalog.TellerError, match="Model № оруулна уу"):
        teller_catalog.text({}, "a", "Model №", 30, required=True)
    assert teller_catalog.ref_id("", "x") is None
    with pytest.raises(teller_catalog.TellerError, match="Машины маркийг сонгоогүй байна"):
        teller_catalog.ref_id(None, "Машины маркийг сонгоогүй байна", required=True)


def test_catalog_add_checks_in_the_desktop_order() -> None:
    with pytest.raises(teller_catalog.TellerError, match="Та сэлбэгийн нэрээ сонгоно уу"):
        teller_catalog.add_to_catalog(None, {})
    with pytest.raises(teller_catalog.TellerError, match="Үйлдвэрлэгчийг сонгоогүй байна"):
        teller_catalog.add_to_catalog(1, {})
    with pytest.raises(teller_catalog.TellerError, match="Машины маркийг сонгоогүй байна"):
        teller_catalog.add_to_catalog(1, {"manuf_id": 2})
    with pytest.raises(teller_catalog.TellerError, match="Моделийг сонгоогүй байна"):
        teller_catalog.add_to_catalog(1, {"manuf_id": 2, "car_id": 3})


def test_sync_refuses_the_same_part() -> None:
    with pytest.raises(teller_catalog.TellerError, match="Сэлбэгүүдийн нэрийг сонгоно уу"):
        teller_catalog.synchronize(None, 2)
    with pytest.raises(teller_catalog.TellerError, match="адилхан"):
        teller_catalog.synchronize(2, 2)


def test_model_search_needs_a_manufacturer() -> None:
    with pytest.raises(teller_catalog.TellerError, match="Үйлдвэрлэгчийг сонгоно уу"):
        teller_catalog.search({"mode": "model"})
