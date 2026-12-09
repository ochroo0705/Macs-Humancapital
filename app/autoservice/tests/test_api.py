"""Token, password and route tests that need no database: the two functions that read MACS are replaced."""

import json
import time
from typing import Any

import pytest
from django.db import DatabaseError
from django.test import Client
from pytest import MonkeyPatch

from autoservice import line_checks, passwords, rights, throttle, tokens, views
from autoservice.registry import DIRECTORIES

LOGIN = "/api/autoservice/login"


def test_password_matches_trimmed_and_exact() -> None:
    assert passwords.matches("123  ", "123")
    assert not passwords.matches("123", "124")
    assert not passwords.matches("", "")
    assert not passwords.matches(None, "1")
    assert not passwords.matches("123", "")


def test_token_roundtrip_and_tamper() -> None:
    token, expires_at = tokens.issue("dashnyam", "gic")
    user = tokens.read(token)
    assert user is not None
    assert (user.username, user.rights, user.expires_at) == ("dashnyam", "gic", expires_at)
    assert tokens.read(token[:-2] + "xx") is None
    assert tokens.read("") is None


def test_token_expires(monkeypatch: MonkeyPatch) -> None:
    token, _ = tokens.issue("u", "")
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + tokens.ttl() + 5)
    assert tokens.read(token) is None


@pytest.fixture
def fake_login(monkeypatch: MonkeyPatch) -> None:
    rows = {"DASHNYAM": ("dashnyam", "123", "gicrpasall", 7, "", "ain1")}
    monkeypatch.setattr(views, "_find_login", lambda name: rows.get(name.upper()))
    opts = line_checks.Options(register_sales=True, edit_price=True, price_users=("DashNyam",))
    monkeypatch.setattr(line_checks, "load_options", lambda: opts)


def _post(c: Client, body: dict[str, Any]) -> Any:
    return c.post(LOGIN, data=json.dumps(body), content_type="application/json")


def test_login_ok_returns_token_and_user(fake_login: None) -> None:
    r = _post(Client(), {"username": "DashNyam", "password": "123"})
    assert r.status_code == 200
    data = r.json()
    assert data["tokenType"] == "Bearer" and data["user"] == {
        "username": "dashnyam",
        "rights": "gicrpasall",
        "email": "",
        "branch_id": 7,
        "rights_serv": "ain1",
        "permissions": rights.permissions("ain1"),
    }
    user = tokens.read(data["accessToken"])
    assert user is not None and user.rights_serv == "ain1"


def test_me_reports_the_service_rights_of_the_token(fake_login: None) -> None:
    token = _post(Client(), {"username": "dashnyam", "password": "123"}).json()["accessToken"]
    data = Client().get("/api/autoservice/me", HTTP_AUTHORIZATION=f"Bearer {token}").json()
    assert data["rights_serv"] == "ain1"
    assert data["permissions"]["aggregate"] == {"view": True, "edit_any": True, "edit_own": True, "garage": True}
    assert data["permissions"]["undo"] is False
    assert data["lines"] == {"parts": True, "price": True, "discount": False}


def test_me_still_answers_when_the_options_cannot_be_read(fake_login: None, monkeypatch: MonkeyPatch) -> None:
    def broken() -> line_checks.Options:
        raise DatabaseError("unavailable")

    monkeypatch.setattr(line_checks, "load_options", broken)
    token = tokens.issue("dashnyam", "", "ain1")[0]
    r = Client().get("/api/autoservice/me", HTTP_AUTHORIZATION=f"Bearer {token}")
    assert r.status_code == 200 and r.json()["lines"] is None


def test_me_reads_the_row_for_a_token_without_service_rights(fake_login: None) -> None:
    old = tokens.issue("dashnyam", "gicrpasall")[0]  # issued the way tokens were before RGHT_SERV was carried
    assert tokens.read(old).rights_serv is None  # type: ignore[union-attr]
    data = Client().get("/api/autoservice/me", HTTP_AUTHORIZATION=f"Bearer {old}").json()
    assert data["rights_serv"] == "ain1"
    gone = tokens.issue("nobody", "")[0]
    assert Client().get("/api/autoservice/me", HTTP_AUTHORIZATION=f"Bearer {gone}").json()["rights_serv"] == ""


def test_login_wrong_and_unknown_look_the_same(fake_login: None) -> None:
    wrong = _post(Client(), {"username": "dashnyam", "password": "999"})
    unknown = _post(Client(), {"username": "nobody", "password": "123"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_needs_both_fields_and_post(fake_login: None) -> None:
    assert _post(Client(), {"username": "dashnyam"}).status_code == 400
    assert Client().get(LOGIN).status_code == 405
    assert Client().post(LOGIN, data="not json", content_type="application/json").status_code == 400


def test_login_locks_after_repeated_failures(fake_login: None) -> None:
    c = Client()
    codes = [_post(c, {"username": "dashnyam", "password": f"bad{i}"}).status_code for i in range(7)]
    assert codes == [401] * 5 + [429] * 2
    assert _post(c, {"username": "dashnyam", "password": "123"}).status_code == 429  # even the right one


def _via(c: Client, ip: str, password: str, secret: str = "s3cret") -> int:  # noqa: S107 - test value
    """A sign-in sent the way the web app's server sends it: the visitor's IP and the shared secret in headers."""
    return c.post(
        LOGIN,
        data=json.dumps({"username": "dashnyam", "password": password}),
        content_type="application/json",
        headers={throttle.CLIENT_IP_HEADER: ip, throttle.SECRET_HEADER: secret},
    ).status_code


def test_login_counts_the_forwarded_visitor_with_the_right_secret(fake_login: None, settings: Any) -> None:
    settings.AUTOSERVICE_PROXY_SECRET = "s3cret"  # noqa: S105 - test value
    c = Client()
    assert [_via(c, "10.0.0.1", f"bad{i}") for i in range(6)] == [401] * 5 + [429]
    assert _via(c, "10.0.0.2", "123") == 200  # another visitor behind the same web server is not locked out


def test_login_ignores_the_forwarded_ip_without_the_right_secret(fake_login: None, settings: Any) -> None:
    settings.AUTOSERVICE_PROXY_SECRET = "s3cret"  # noqa: S105 - test value
    c = Client()
    assert [_via(c, "10.0.0.1", f"bad{i}", secret="guess") for i in range(5)] == [401] * 5  # noqa: S106
    assert _via(c, "10.0.0.2", "123", secret="guess") == 429  # noqa: S106 - counted by the socket address: one shared counter
    settings.AUTOSERVICE_PROXY_SECRET = ""
    assert _via(c, "10.0.0.3", "123", secret="") == 429  # secret not configured: the header is never trusted


def test_login_account_limit_holds_over_many_ips(fake_login: None, settings: Any) -> None:
    settings.AUTOSERVICE_PROXY_SECRET = "s3cret"  # noqa: S105 - test value
    c = Client()
    codes = [_via(c, f"10.0.1.{i}", "bad") for i in range(throttle.ACCOUNT_LIMIT)]
    assert codes == [401] * throttle.ACCOUNT_LIMIT  # one try per IP never reaches the per-IP limits
    assert _via(c, "10.0.2.1", "123") == 429  # but the account as a whole is locked for the window


def test_directories_need_a_token() -> None:
    r = Client().get("/api/autoservice/dirs/works")
    assert r.status_code == 401 and r["WWW-Authenticate"] == "Bearer"
    assert Client().get("/api/autoservice/me", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_directory_listing_paging_and_search(monkeypatch: MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_select(d: Any, where: str, params: list[Any], limit: int, offset: int) -> tuple[list[dict[str, Any]], int]:
        seen.update(table=d.table, where=where, params=params, limit=limit, offset=offset)
        return [{"id": 1, "name": "a"}], 1

    monkeypatch.setattr(views, "_select", fake_select)
    token, _ = tokens.issue("u", "")
    auth = {"Authorization": f"Bearer {token}"}
    r = Client().get("/api/autoservice/dirs/works?q=нас&limit=9999&offset=-4", headers=auth)
    assert r.status_code == 200 and r.json()["results"] == [{"id": 1, "name": "a"}]
    assert (seen["table"], seen["limit"], seen["offset"]) == ("WORKS", 500, 0)  # limit capped, offset floored
    assert seen["where"].count("LIKE") == 3 and seen["params"] == ["%нас%"] * 3
    # Cast, or Firebird sizes the parameter to the column (CHAR(8) code + "%…%" -> string right truncation).
    assert seen["where"].count("LIKE UPPER(CAST(%s AS VARCHAR(255)))") == 3
    assert Client().get("/api/autoservice/dirs/nope", headers=auth).status_code == 404
    assert Client().get("/api/autoservice/dirs", headers=auth).json()["directories"] == sorted(DIRECTORIES)


def test_users_directory_never_exposes_passwords() -> None:
    cols = set(DIRECTORIES["users"].columns.values())
    assert cols.isdisjoint({"PASSW", "FPASS"})


def test_clean_values() -> None:
    from datetime import date, datetime
    from decimal import Decimal

    assert views.clean("abc   ") == "abc"
    assert views.clean(Decimal("1.5")) == 1.5
    assert views.clean(datetime(2026, 1, 2, 3, 4, 5)) == "2026-01-02T03:04:05"
    assert views.clean(date(2026, 1, 2)) == "2026-01-02"
    assert views.clean(b"\x00") is None
    assert views.clean(None) is None
