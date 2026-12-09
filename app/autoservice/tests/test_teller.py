"""Teller module (teller.py, views_teller.py) against the desktop's Source_Teller. No database: what the routes read
or write is replaced."""

import contextlib
import json
from typing import Any

import pytest
from django.test import Client
from pytest import MonkeyPatch
from pytest_django.fixtures import SettingsWrapper

from autoservice import rights, teller, tokens, views_teller


@pytest.fixture(autouse=True)
def enforce(settings: SettingsWrapper, monkeypatch: MonkeyPatch) -> None:
    settings.AUTOSERVICE_ENFORCE_RIGHTS = True
    monkeypatch.setattr(views_teller.transaction, "atomic", contextlib.nullcontext)


def call(method: str, path: str, rights_serv: str, body: Any = None) -> Any:
    token, _ = tokens.issue("someone", "", rights_serv)
    auth = {"Authorization": f"Bearer {token}"}
    url = "/api/autoservice/" + path
    if method == "get":
        return Client().get(url, headers=auth)
    data = json.dumps(body) if body is not None else ""
    return getattr(Client(), method)(url, data=data, content_type="application/json", headers=auth)


# --- teller codes (Teller_cod.pas) -----------------------------------------------------------------------------------


def test_clean_code() -> None:
    assert teller.clean_code("  T01 ") == "T01"
    assert teller.clean_code("") is None
    assert teller.clean_code("   ") is None
    assert teller.clean_code(None) is None
    assert teller.clean_code("x" * 10) == "x" * 10
    with pytest.raises(teller.TellerError):
        teller.clean_code("x" * 11)
    with pytest.raises(teller.TellerError):
        teller.clean_code(5)


def test_code_rights_as_the_desktop() -> None:
    def codes(r: str) -> dict[str, bool]:
        return rights.permissions(r)["teller_codes"]  # type: ignore[no-any-return]

    assert codes("g") == {"view": True, "edit": False}
    assert codes("j") == {"view": True, "edit": False}
    assert codes("all") == {"view": True, "edit": False}
    assert codes("n1tm") == {"view": True, "edit": True}
    assert codes("tt") == {"view": False, "edit": False}  # a teller does not open the window
    assert codes("ai") == {"view": False, "edit": False}


def test_code_routes(monkeypatch: MonkeyPatch) -> None:
    written: list[tuple[str, str | None]] = []
    monkeypatch.setattr(teller, "codes", lambda: [{"user_name": "dash", "code": ""}])
    monkeypatch.setattr(teller, "set_code", lambda u, c: written.append((u, c)) or u == "dash")

    refused = call("get", "teller/codes", "tt")
    assert refused.status_code == 403
    assert refused.json()["error"]["message"] == "Та теллерийн мэдээллийг өөрчлөх эрхгүй"
    assert call("get", "teller/codes", "j").json() == {"results": [{"user_name": "dash", "code": ""}]}

    assert call("put", "teller/codes/dash", "g", {"code": "T1"}).status_code == 403
    assert call("put", "teller/codes/dash", "all", {"code": "T1"}).status_code == 403
    assert call("put", "teller/codes/dash", "tt", {"code": "T1"}).status_code == 403
    assert written == []

    assert call("put", "teller/codes/dash", "tm", {}).status_code == 400
    assert call("put", "teller/codes/dash", "tm", {"code": "x" * 11}).status_code == 400
    assert call("put", "teller/codes/dash", "tm", {"code": " T1 "}).json() == {"user_name": "dash", "code": "T1"}
    assert call("put", "teller/codes/dash", "tm", {"code": ""}).json() == {"user_name": "dash", "code": ""}
    assert call("put", "teller/codes/nobody", "tm", {"code": "T2"}).status_code == 404
    assert written == [("dash", "T1"), ("dash", None), ("nobody", "T2")]
