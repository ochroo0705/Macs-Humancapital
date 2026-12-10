"""The API refusing what a user's desktop rights (RGHT_SERV, rights.py) do not allow. No database: what the routes
read is replaced, and a route that gets past its guard is stopped by a bad request body (400) instead.

403 = refused by the rights; 400 (or another answer) = let through.
"""

import contextlib
import json
from typing import Any

import pytest
from django.test import Client
from pytest import MonkeyPatch
from pytest_django.fixtures import SettingsWrapper

from autoservice import (
    bookings,
    diagnosis,
    quotes,
    repairs,
    rights,
    tokens,
    views,
    views_bookings,
    views_diagnosis,
    views_repairs,
)

NOT_JSON = "not json"


@pytest.fixture(autouse=True)
def enforce(settings: SettingsWrapper, monkeypatch: MonkeyPatch) -> None:
    settings.AUTOSERVICE_ENFORCE_RIGHTS = True
    for module in (views_repairs, views_bookings, views_diagnosis):
        monkeypatch.setattr(module.transaction, "atomic", contextlib.nullcontext)
    monkeypatch.setattr(repairs, "listing", lambda *a: ([], 0))
    monkeypatch.setattr(quotes, "listing", lambda *a: ([], 0))


def call(method: str, path: str, user: str, rights_serv: str | None, body: Any = NOT_JSON) -> Any:
    token, _ = tokens.issue(user, "", rights_serv)
    auth = {"Authorization": f"Bearer {token}"}
    if method == "get":
        return Client().get("/api/autoservice/" + path, headers=auth)
    data = body if isinstance(body, str) else json.dumps(body)
    return getattr(Client(), method)(
        "/api/autoservice/" + path, data=data, content_type="application/json", headers=auth
    )


def card_of(monkeypatch: MonkeyPatch, owner: str | None) -> None:
    monkeypatch.setattr(repairs, "registered_by", lambda pk, kind=1: (True, owner))


# --- the program itself ----------------------------------------------------------------------------------------------


def test_login_refused_without_any_program_right(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(views, "_find_login", lambda name: ("kasa", "1", "c", None, "", "c"))
    r = Client().post(
        "/api/autoservice/login", data={"username": "kasa", "password": "1"}, content_type="application/json"
    )
    assert r.status_code == 403 and r.json()["error"]["message"] == views.NO_APP


def test_a_token_without_program_rights_opens_only_me_and_logout(monkeypatch: MonkeyPatch) -> None:
    assert call("get", "repairs", "kasa", "c").status_code == 403
    monkeypatch.setattr(views, "_line_rights", lambda u: None)
    assert call("get", "me", "kasa", "c").status_code == 200
    assert call("post", "logout", "kasa", "c", {}).status_code == 204


def test_an_old_token_reads_the_rights_once(monkeypatch: MonkeyPatch) -> None:
    seen: list[str] = []

    def find(name: str) -> Any:
        seen.append(name)
        return ("dash", "1", "", None, "", "j")

    monkeypatch.setattr(views, "_find_login", find)
    assert call("get", "repairs", "dash", None).status_code == 200
    assert call("post", "repairs", "dash", None).status_code == 403  # j reads, never writes
    assert seen == ["dash", "dash"]  # once per request


def test_off_lets_everything_through(settings: SettingsWrapper) -> None:
    settings.AUTOSERVICE_ENFORCE_RIGHTS = False
    assert call("post", "repairs", "boss", "j").status_code == 400


# --- repair cards ----------------------------------------------------------------------------------------------------


def test_each_shop_is_shown_to_its_own_people() -> None:
    assert call("get", "repairs", "dash", "ai").status_code == 200
    assert call("get", "body-repairs", "dash", "ai").status_code == 403
    assert call("get", "body-repairs", "bat", "ki").status_code == 200
    assert call("get", "repairs/journal", "bat", "ki").status_code == 403
    assert call("get", "repairs", "boss", "j").status_code == 200


def test_an_engineer_edits_only_their_own_card(monkeypatch: MonkeyPatch) -> None:
    assert call("post", "repairs", "dash", "ai").status_code == 400  # a new card is theirs
    card_of(monkeypatch, "DASH")
    assert call("put", "repairs/5", "dash", "ai").status_code == 400
    card_of(monkeypatch, "bat")
    for method, path in [
        ("put", "repairs/5"),
        ("post", "repairs/5/start"),
        ("post", "repairs/5/finish"),
        ("delete", "repairs/5"),
        ("put", "repairs/5/act"),
        ("post", "repairs/5/act/accept"),
        ("post", "repairs/5/discount-card"),
        ("delete", "repairs/5/discount-card"),
        ("get", "repairs/5/discount-card?card_no=1"),
    ]:
        assert call(method, path, "dash", "ai").status_code == 403, (method, path)
    card_of(monkeypatch, "DASH")
    assert call("post", "repairs/5/discount-card", "dash", "ai").status_code == 400  # their own card: not JSON
    assert call("put", "repairs/5", "acc", "n1").status_code == 400  # the accountant edits any card


def test_the_boss_only_reads(monkeypatch: MonkeyPatch) -> None:
    card_of(monkeypatch, "boss")
    assert call("post", "repairs", "boss", "j").status_code == 403
    assert call("put", "repairs/5", "boss", "j").status_code == 403


def test_body_cards_take_either_pair(monkeypatch: MonkeyPatch) -> None:
    card_of(monkeypatch, "bat")
    assert call("put", "body-repairs/5", "bat", "ki").status_code == 400
    assert call("put", "body-repairs/5", "acc", "n2").status_code == 400
    assert call("put", "body-repairs/5", "dash", "ki").status_code == 403  # not their card


def test_a_missing_card_is_left_to_the_route(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(repairs, "registered_by", lambda pk, kind=1: (False, None))
    assert call("put", "repairs/5", "dash", "ai").status_code == 400


def test_paying_needs_the_payment_window_too(monkeypatch: MonkeyPatch) -> None:
    card_of(monkeypatch, "dash")
    assert call("post", "repairs/5/payments", "dash", "ai").status_code == 403  # ai alone cannot take money
    assert call("post", "repairs/5/payments", "dash", "ain1").status_code == 400
    assert call("post", "repairs/5/payments", "acc", "n1").status_code == 400


def test_someone_elses_payment_needs_all(monkeypatch: MonkeyPatch) -> None:
    card_of(monkeypatch, "dash")
    monkeypatch.setattr(repairs, "payment_user", lambda pk, jid: (True, "DASH"))
    monkeypatch.setattr(repairs, "remove_payment", lambda pk, jid, kind=1: False)
    assert call("delete", "repairs/5/payments/9", "acc", "n1").status_code == 403
    assert call("delete", "repairs/5/payments/9", "dash", "n1").status_code == 404  # their own: let through
    assert call("delete", "repairs/5/payments/9", "chief", "n1all").status_code == 404


# --- quotes ----------------------------------------------------------------------------------------------------------


def test_quotes_follow_the_quote_window(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(quotes, "registered_by", lambda pk: (True, "dash"))
    assert call("get", "quotes", "boss", "j").status_code == 200
    assert call("get", "quotes", "teller", "tt").status_code == 403
    assert call("post", "quotes", "dash", "ai").status_code == 400
    assert call("put", "quotes/3", "dash", "ai").status_code == 400
    assert call("put", "quotes/3", "bat", "ai").status_code == 403
    assert call("put", "quotes/3", "acc", "n1").status_code == 400
    assert call("put", "quotes/3", "bat", "kin2").status_code == 403  # the desktop's quote window knows n1 / ai only
    assert call("delete", "quotes/3", "bat", "ai").status_code == 403


# --- directories and the rest ----------------------------------------------------------------------------------------


def test_directories() -> None:
    assert call("post", "dirs/car-types", "teller", "tm").status_code == 400
    assert call("post", "dirs/car-types", "teller", "tt").status_code == 403
    # WS_works: works and work types are changed with `all` only
    assert call("post", "dirs/works", "teller", "tm").status_code == 403
    assert call("post", "dirs/work-types", "dash", "g").status_code == 403
    assert call("post", "dirs/works", "admin", "all").status_code == 400
    assert call("put", "dirs/works/1", "boss", "j").status_code == 403
    assert call("post", "car-templates", "teller", "tt").status_code == 403
    assert call("post", "car-templates", "teller", "tm").status_code == 400
    assert call("get", "mechanics", "teller", "tt").status_code == 403
    assert call("post", "mechanics", "boss", "j").status_code == 403
    assert call("post", "mechanics", "acc", "n1").status_code == 400
    assert call("post", "dirs/customers", "cashier", "ttc").status_code == 400  # MACS's cash code
    assert call("post", "dirs/customers", "dash", "tt").status_code == 403


def test_vehicles_promotions_discounts() -> None:
    assert call("post", "vehicles", "dash", "ai").status_code == 400
    assert call("put", "vehicles/1", "dash", "ai").status_code == 403
    assert call("put", "vehicles/1", "acc", "n2").status_code == 400
    assert call("post", "promotions", "dash", "ki").status_code == 400
    assert call("post", "promotions", "teller", "tm").status_code == 403
    assert call("post", "discounts", "dash", "ai").status_code == 400  # "i" occurs in "ai", as on the desktop
    assert call("post", "discounts", "acc", "n1").status_code == 403


def test_advanced_settings_need_the_configuration_window() -> None:
    assert call("post", "settings/advanced/unlock", "dash", "ain1", {}).status_code == 403
    assert call("post", "settings/advanced/unlock", "acc", "g", {}).status_code == 400  # empty password
    assert call("get", "settings/advanced", "dash", "ai").status_code == 403


def test_bookings_and_diagnosis_refuse_only_the_read_only_boss(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(bookings, "save_settings", lambda *a: False)
    monkeypatch.setattr(diagnosis, "create_template", lambda *a: (_ for _ in ()).throw(diagnosis.DiagError("x")))
    assert call("put", "bookings/settings/1", "boss", "j", {}).status_code == 403
    assert call("put", "bookings/settings/1", "teller", "tt", {}).status_code == 404
    assert call("post", "diag/templates", "boss", "j", {}).status_code == 403
    assert call("post", "diag/templates", "dash", "ai", {}).status_code == 400


# --- the rules themselves --------------------------------------------------------------------------------------------


def test_quote_rule() -> None:
    assert rights.can_edit_quote("ai", None, "dash")
    assert rights.can_edit_quote("ai", "Dash", "DASH")
    assert not rights.can_edit_quote("ai", "bat", "dash")
    assert rights.can_edit_quote("n1", "bat", "dash")
    assert not rights.can_edit_quote("j", None, "boss")


def test_write_codes_leave_out_only_the_boss() -> None:
    assert rights.BOSS not in rights.WRITE_CODES and set(rights.WRITE_CODES) == set(rights.APP_CODES) - {"j"}
    p = rights.permissions("j")
    assert p["use_app"] and not p["write"] and p["quotes"]["view"] and p["settings_advanced"]
