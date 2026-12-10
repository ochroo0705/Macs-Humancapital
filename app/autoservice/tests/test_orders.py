"""Захиалгын модуль (orders.py, views_orders.py) against the desktop's Source_Zahialga. No database: what the routes
read or write is replaced."""

import contextlib
import json
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
from django.test import Client
from pytest import MonkeyPatch
from pytest_django.fixtures import SettingsWrapper

from autoservice import orders, rights, tokens, views_orders


@pytest.fixture(autouse=True)
def enforce(settings: SettingsWrapper, monkeypatch: MonkeyPatch) -> None:
    settings.AUTOSERVICE_ENFORCE_RIGHTS = True
    monkeypatch.setattr(views_orders.transaction, "atomic", contextlib.nullcontext)


def call(method: str, path: str, rights_serv: str, body: Any = None) -> Any:
    token, _ = tokens.issue("someone", "", rights_serv)
    auth = {"Authorization": f"Bearer {token}"}
    url = "/api/autoservice/" + path
    if method == "get":
        return Client().get(url, headers=auth)
    data = json.dumps(body) if body is not None else ""
    return getattr(Client(), method)(url, data=data, content_type="application/json", headers=auth)


def test_window_rights() -> None:
    assert rights.permissions("g")["orders"] == {"view": True, "edit": True}
    assert rights.permissions("j")["orders"] == {"view": True, "edit": False}
    assert rights.permissions("all")["orders"] == {"view": True, "edit": True}
    assert rights.permissions("n1ai")["orders"] == {"view": False, "edit": False}


def test_windows_refuse_with_the_desktop_messages() -> None:
    r = call("get", "orders", "n1")
    assert r.status_code == 403 and r.json()["error"]["message"] == views_orders.NO_WINDOW
    r = call("get", "shipments", "tt")
    assert r.json()["error"]["message"] == views_orders.NO_SHIPMENTS
    r = call("post", "orders?type=1", "j", {"qnumber": "1"})
    assert r.status_code == 403 and r.json()["error"]["message"] == orders.NO_EDIT


def test_boss_of_the_program_reads_only(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(orders, "access", lambda user: orders.Access(orders.GENERAL, None))
    r = call("get", "orders/access", "j")
    assert r.json() == {"utype": 3, "general": False, "boss": True, "branch_id": None}
    r = call("get", "orders/access", "g")
    assert r.json()["general"] is True


def test_access_flags() -> None:
    assert orders.Access(1, None).general and not orders.Access(1, None).boss
    assert orders.Access(3, None).boss
    assert not orders.Access(None, None).general  # g without a module type: edits, but does not approve


def test_parse_purchase_and_sale() -> None:
    p = orders.parse(
        {
            "qnumber": " P1 ",
            "cust_id": "5",
            "qdate": "2026-03-01",
            "contract_num": "C-1",
            "links": [7, "7", None],
            "lines": [{"item_id": 3, "quantity": "2", "price": "10.5", "status": "1"}],
        },
        orders.PURCHASE,
    )
    assert p["head"]["QNUMBER"] == "P1" and p["head"]["CUST_IDENT"] == 5 and p["head"]["QDATE"] == datetime(2026, 3, 1)
    assert "CUST_NAME" not in p["head"] and p["links"] == [7, 7]
    assert p["lines"][0]["QUANTITY"] == Decimal("2") and p["lines"][0]["ENQ_STATUS"] == 1
    s = orders.parse({"qnumber": "S", "cust_name": "Бат", "cust_phone": "99"}, orders.SALE)
    assert s["head"]["CUST_NAME"] == "Бат" and "CUST_IDENT" not in s["head"]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({}, "Захиалга № оруулна уу."),
        ({"qnumber": "x" * 13}, "Захиалга № 12 тэмдэгтээс урт байж болохгүй."),
        ({"qnumber": "1", "lines": [{"quantity": 1}]}, "1-р мөр: барааг сонгоно уу."),
        ({"qnumber": "1", "lines": [{"item_id": 1, "quantity": -1}]}, "1-р мөр: Тоо ширхэг: тоо буруу байна."),
        ({"qnumber": "1", "lines": [{"item_id": 1, "status": 5}]}, "1-р мөр: статус буруу байна."),
    ],
)
def test_parse_refuses(body: dict[str, Any], message: str) -> None:
    with pytest.raises(orders.OrderError, match=message.replace(".", r"\.")):
        orders.parse(body, orders.PURCHASE)


def test_status_filter_and_range() -> None:
    assert orders.status_filter("3", "e.S") == "e.S IS NULL"
    assert orders.status_filter("1", "e.S") == "e.S = 1"
    assert orders.status_filter("0", "e.S") is None
    with pytest.raises(orders.OrderError):
        orders.status_filter("9", "e.S")
    where, params = orders.day_range({"from": "2026-01-01", "to": "2026-01-31"}, "e.QDATE")
    assert where == ["e.QDATE >= %s", "e.QDATE < %s"] and params[1] == datetime(2026, 1, 31)


def test_boss_type_cannot_write() -> None:
    with pytest.raises(orders.OrderError, match="Мэдээлэл оруулах/засах эрхгүй"):
        orders.create({"head": {}, "lines": [], "links": []}, 1, orders.Access(3, None), "x")
    with pytest.raises(orders.OrderError, match="Мэдээлэл устгах эрхгүй"):
        orders.delete(1, orders.Access(3, None))
    with pytest.raises(orders.OrderError, match="Мэдээлэл устгах эрхгүй"):
        orders.ship_delete(1, orders.Access(3, None))


def test_order_routes(monkeypatch: MonkeyPatch) -> None:
    made: list[Any] = []
    monkeypatch.setattr(orders, "access", lambda user: orders.Access(orders.SPECIALIST, 4))
    monkeypatch.setattr(orders, "create", lambda data, qtype, acc, user: made.append((qtype, acc, user)) or 9)
    monkeypatch.setattr(orders, "load", lambda pk: {"id": pk})
    r = call("post", "orders?type=2", "g", {"qnumber": "S1"})
    assert r.status_code == 201 and r.json() == {"id": 9}
    assert made == [(2, orders.Access(2, 4), "someone")]
    assert call("post", "orders?type=5", "g", {"qnumber": "S1"}).status_code == 400

    def refuse(pk: int, new: int, acc: orders.Access) -> None:
        raise orders.OrderError(orders.NO_ACTION)

    monkeypatch.setattr(orders, "set_status", refuse)
    r = call("post", "orders/9/approve", "g")
    assert r.status_code == 400 and r.json()["error"]["message"] == orders.NO_ACTION
    assert call("post", "orders/9/finish", "g").status_code == 404


def test_reports_route(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(orders, "top_report", lambda f: [{"item_id": 1, "quantity": 3}])
    assert call("get", "orders/reports/top", "g").json() == {"results": [{"item_id": 1, "quantity": 3}]}
    assert call("get", "orders/reports/other", "g").status_code == 404


def test_member_types() -> None:
    with pytest.raises(orders.OrderError):
        orders.set_member("x", 4)
