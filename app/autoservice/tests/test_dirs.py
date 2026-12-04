"""Directory edits (dir_edit.py, views_dirs.py): what the screen may send, and the routes, without a database."""

import json
from decimal import Decimal
from typing import Any

import pytest
from django.test import Client

from autoservice import dir_edit, tokens
from autoservice.registry import DIRECTORIES

AUTH = {"HTTP_AUTHORIZATION": f"Bearer {tokens.issue('dashnyam', 'gic')[0]}"}
BASE = "/api/autoservice/dirs"


def test_every_editable_directory_is_served_with_int_ids() -> None:
    for slug, e in dir_edit.EDITABLE.items():
        d = DIRECTORIES[slug]
        assert d.columns["id"] == d.pk
        for key, f in e.fields.items():
            assert d.columns.get(key) == f.column, (slug, key)  # the same names as GET lists them
            if f.ref:
                assert f.ref in DIRECTORIES


def test_parse_a_work() -> None:
    body = {"id": 9, "code": " 12 ", "name": "Тос солих", "price": "15 000", "kind": "2"}
    body |= {"car_type_id": 3, "norm_days": ""}
    data = dir_edit.parse("works", body, partial=False)
    assert data["CODE"] == "12" and data["DESCRIPTION"] == "Тос солих"
    assert data["PRICE"] == Decimal("15000") and data["WORK_TYPE"] == 2 and data["CARTYPE_IDENT"] == 3
    assert data["NORM_DAYS"] is None and data["WORKSTYPE_IDENT"] is None  # empty and not sent: NULL on create
    assert "WORK_ID" not in data  # the id is never taken from the body


def test_partial_parse_keeps_only_what_was_sent() -> None:
    assert dir_edit.parse("customers", {"phone": "99112233"}, partial=True) == {"PHONE": "99112233"}
    with pytest.raises(dir_edit.DirError):
        dir_edit.parse("customers", {"unknown": 1}, partial=True)


@pytest.mark.parametrize(
    ("slug", "body"),
    [
        ("car-types", {"name": " "}),
        ("car-types", {"name": "x" * 21}),
        ("car-makes", {"name": "Prius", "car_type_id": 1}),  # no manufacturer
        ("car-makes", {"name": "Prius", "manufacturer_id": "abc", "car_type_id": 1}),
        ("works", {"name": "Тос", "price": -1}),
        ("works", {"name": "Тос", "price": "x"}),
        ("works", {"name": "Тос", "price": "NaN"}),
        ("works", {"name": "Тос", "price": 1, "kind": 7}),
        ("works", {"name": "Тос", "price": 1, "norm_days": -2}),
        ("customers", {"name": "ХХК", "register": "1" * 21}),
    ],
)
def test_parse_refuses_bad_input(slug: str, body: dict[str, Any]) -> None:
    with pytest.raises(dir_edit.DirError):
        dir_edit.parse(slug, body, partial=False)


@pytest.mark.parametrize(
    ("method", "url"),
    [("post", f"{BASE}/car-types"), ("put", f"{BASE}/car-types/1"), ("delete", f"{BASE}/car-types/1")],
)
def test_writes_need_a_token(method: str, url: str) -> None:
    r = getattr(Client(), method)(url, data="{}", content_type="application/json")
    assert r.status_code == 401


@pytest.mark.parametrize(
    ("method", "url"),
    [("post", f"{BASE}/items"), ("put", f"{BASE}/items/1"), ("delete", f"{BASE}/users/1"), ("get", f"{BASE}/items/1")],
)
def test_read_only_directories_refuse_writes(method: str, url: str) -> None:
    c = Client()
    r = c.get(url, **AUTH) if method == "get" else getattr(c, method)(url, "{}", "application/json", **AUTH)
    assert r.status_code == 405
    assert r.json()["error"]["message"] == "Энэ лавлахыг засах боломжгүй."


def test_unknown_directory_is_404() -> None:
    assert Client().put(f"{BASE}/nope/1", data="{}", content_type="application/json", **AUTH).status_code == 404


def test_bad_input_is_400_before_the_database() -> None:
    c = Client()
    r = c.post(f"{BASE}/works", data=json.dumps({"name": "", "price": 1}), content_type="application/json", **AUTH)
    assert r.status_code == 400 and "Ажлын нэр" in r.json()["error"]["message"]
    r = c.post(f"{BASE}/works", data="[1]", content_type="application/json", **AUTH)
    assert r.status_code == 400
