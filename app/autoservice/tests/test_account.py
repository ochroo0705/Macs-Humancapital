"""The Файл tab (account.py, views_account.py) against the desktop: ChngPass.pas, dm.pas CheckPassword, the program lock
and ChngRght.pas. No database: what the routes read or write is replaced."""

import contextlib
import json
from typing import Any

import pytest
from django.test import Client
from pytest import MonkeyPatch
from pytest_django.fixtures import SettingsWrapper

from autoservice import account, rights, tokens, views_account


@pytest.fixture(autouse=True)
def enforce(settings: SettingsWrapper, monkeypatch: MonkeyPatch) -> None:
    settings.AUTOSERVICE_ENFORCE_RIGHTS = True
    monkeypatch.setattr(views_account.transaction, "atomic", contextlib.nullcontext)


def call(method: str, path: str, rights_serv: str, body: Any = None, user: str = "bat") -> Any:
    token, _ = tokens.issue(user, "", rights_serv)
    auth = {"Authorization": f"Bearer {token}"}
    url = "/api/autoservice/" + path
    if method == "get":
        return Client().get(url, headers=auth)
    data = json.dumps(body) if body is not None else ""
    return getattr(Client(), method)(url, data=data, content_type="application/json", headers=auth)


# --- Нууц үг солих ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("old", "new", "confirm", "message"),
    [
        ("", "1234", "1234", account.OLD_EMPTY),
        ("1", " ", "1234", account.NEW_EMPTY),
        ("1", "123456789", "123456789", account.NEW_LONG),
        ("1", "1234", "", account.CONFIRM_EMPTY),
        ("1", "1234", "1235", account.CONFIRM_WRONG),
    ],
)
def test_password_checks_in_the_desktop_order(old: str, new: str, confirm: str, message: str) -> None:
    with pytest.raises(account.AccountError, match=message):
        account.check_new_password(old, new, confirm)


def test_new_password_is_trimmed_and_may_be_eight_long() -> None:
    assert account.check_new_password(" 1 ", " 12345678 ", "12345678") == "12345678"


def test_change_password_route(monkeypatch: MonkeyPatch) -> None:
    stored = {"bat": "1111"}
    monkeypatch.setattr(account, "stored_password", lambda u: stored.get(u))
    monkeypatch.setattr(account, "set_password", lambda u, p: stored.__setitem__(u, p) or True)

    r = call("post", "me/password", "tt", {"old": "9999", "new": "2222", "confirm": "2222"})
    assert r.status_code == 400 and r.json()["error"]["message"] == account.OLD_WRONG
    assert stored["bat"] == "1111"

    r = call("post", "me/password", "tt", {"old": "1111", "new": "2222", "confirm": "2223"})
    assert r.status_code == 400 and r.json()["error"]["message"] == account.CONFIRM_WRONG

    # any signed-in user changes their own password, even one without the program's rights
    r = call("post", "me/password", "", {"old": "1111", "new": "2222", "confirm": "2222"})
    assert r.status_code == 200 and r.json()["message"] == account.CHANGED
    assert stored["bat"] == "2222"


def test_unlock_route(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(account, "stored_password", lambda u: "1111" if u == "bat" else None)
    assert call("post", "me/unlock", "tt", {"password": "1111"}).status_code == 204
    r = call("post", "me/unlock", "tt", {"password": "2222"})
    assert r.status_code == 400 and r.json()["error"]["message"] == account.LOCK_WRONG


def test_lock_seconds_default_when_info_has_none(monkeypatch: MonkeyPatch) -> None:
    class Cursor:
        def __init__(self, value: Any) -> None:
            self.value = value

        def __enter__(self) -> "Cursor":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        def execute(self, sql: str, params: Any = None) -> None:
            assert "RECLAM_SEC" in sql

        def fetchone(self) -> Any:
            return (self.value,)

    for value, seconds in ((None, 300), (0, 300), (120, 120)):
        monkeypatch.setattr(account.connection, "cursor", lambda v=value: Cursor(v))
        assert account.lock_seconds() == seconds


# --- Хэрэглэгчийн эрх (ChngRght.pas) ---------------------------------------------------------------------------------


def test_build_rights_as_change_user_rght() -> None:
    assert account.build({"role": "all"}) == "allain1kin2tmtt"
    assert account.build({"role": "boss", "aggregate": "accountant"}) == "j"
    custom = {"role": "custom", "aggregate": "accountant", "body": "engineer", "teller": "teller"}
    assert account.build(custom) == "n1kitt"
    assert account.build({"role": "custom"}) == ""
    with pytest.raises(account.AccountError, match="Агрегат"):
        account.build({"role": "custom", "aggregate": "boss"})


def test_describe_reads_back_what_build_writes() -> None:
    for choice in (
        {"role": "all", "aggregate": "accountant", "body": "accountant", "teller": "manager"},
        {"role": "boss", "aggregate": "", "body": "", "teller": ""},
        {"role": "custom", "aggregate": "engineer", "body": "", "teller": "teller"},
    ):
        assert account.describe(account.build(choice)) == choice


def test_users_rights_as_the_desktop() -> None:
    def users(r: str) -> dict[str, bool]:
        return rights.permissions(r)["users"]  # type: ignore[no-any-return]

    assert users("g") == {"view": True, "edit": True}
    assert users("all") == {"view": True, "edit": True}
    assert users("j") == {"view": True, "edit": False}
    assert users("n1") == {"view": False, "edit": False}


def test_user_routes(monkeypatch: MonkeyPatch) -> None:
    saved: dict[str, str] = {}
    monkeypatch.setattr(account, "users", lambda: [{"user_name": "dulam"}])
    monkeypatch.setattr(account, "set_rights", lambda u, s: saved.__setitem__(u, s) or u != "nobody")

    assert call("get", "users", "n1").status_code == 403
    assert call("get", "users", "j").json() == {"results": [{"user_name": "dulam"}]}
    assert call("put", "users/dulam", "j", {"role": "boss"}).status_code == 403

    r = call("put", "users/dulam", "g", {"role": "custom", "aggregate": "engineer"})
    assert r.status_code == 200 and r.json()["rights_serv"] == "ai" and saved["dulam"] == "ai"
    assert call("put", "users/nobody", "g", {"role": "boss"}).status_code == 404
    assert call("put", "users/dulam", "g", {"role": "custom", "teller": "x"}).status_code == 400


def test_sysdba_rights_are_fixed() -> None:
    with pytest.raises(account.AccountError):
        account.set_rights("sysdba", "j")
