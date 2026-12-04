"""Repair sheet request checks and the mapping of database refusals. No database: the vehicle lookup is replaced."""

from typing import Any

import pytest
from django.db import DatabaseError
from pytest import MonkeyPatch

from autoservice import repairs
from autoservice.quotes import QuoteError
from autoservice.registry import DIRECTORIES


@pytest.fixture
def car(monkeypatch: MonkeyPatch) -> dict[str, Any]:
    row = {
        "id": 4045,
        "car_id": 50,
        "plate": "5240УАЕ",
        "body_no": "",
        "engine_type": "2ZRFXE",
        "vin": "V",
        "color": "",
        "engine_no": "",
        "certificate": "",
        "driver_no": "",
        "maked": None,
        "spec": "",
        "year": 2012,
        "owner": "Бат",
        "phone": "99226269",
    }
    monkeypatch.setattr(repairs, "vehicle", lambda vehicle_id: row if vehicle_id == 4045 else None)
    return row


def _body(**kw: Any) -> dict[str, Any]:
    return {"vehicle_id": 4045, "works": [{"ref": 432, "mech_id": 4905, "qty": 1, "price": 85000}]} | kw


def test_parse_defaults_and_mechanic(car: dict[str, Any]) -> None:
    data = repairs.parse(_body())
    assert (data["customer"], data["phone"], data["vat_on"], data["internal"]) == ("Бат", "99226269", True, False)
    assert data["works"][0]["mech_id"] == 4905 and data["works"][0]["disc"] == 0
    assert data["garage"] == 0 and data["expense_acct"] == "" and data["card_no"] == ""


def test_parse_a_work_without_a_mechanic_is_allowed_until_it_is_finished(car: dict[str, Any]) -> None:
    data = repairs.parse(_body(works=[{"ref": 432, "qty": 1, "price": 1}]))
    assert data["works"][0]["mech_id"] is None


def test_parse_internal_expense_keeps_the_account_only_when_internal(car: dict[str, Any]) -> None:
    assert repairs.parse(_body(internal=True, expense_acct="7003-003"))["expense_acct"] == "7003-003"
    assert repairs.parse(_body(internal=False, expense_acct="7003-003"))["expense_acct"] == ""


def test_parse_garage_only_when_switched_on(car: dict[str, Any]) -> None:
    assert repairs.parse(_body(garage_on=True, garage=15000))["garage"] == 15000
    assert repairs.parse(_body(garage_on=False, garage=15000))["garage"] == 0


@pytest.mark.parametrize(
    "change, text",
    [
        ({"vehicle_id": 0}, "Автомашин сонгоно уу"),
        ({"vehicle_id": 7}, "Автомашин олдсонгүй"),
        ({"works": [], "parts": []}, "Ажил эсвэл сэлбэгийн мөр"),
        ({"works": [{"ref": 1, "qty": 1, "price": 1, "mech_id": "abc"}]}, "Засварчин"),
        ({"parts": [{"qty": 1, "price": 1}]}, "бүртгэлтэй бараа"),
        ({"garage_on": True, "garage": -5}, "Гарааж"),
        ({"date_in": "yesterday"}, "Огноо"),
        ({"customer_id": "x"}, "Харилцагч"),
    ],
)
def test_parse_refuses_bad_requests(car: dict[str, Any], change: dict[str, Any], text: str) -> None:
    with pytest.raises(QuoteError) as e:
        repairs.parse(_body(**change))
    assert text in str(e.value)


def test_database_exceptions_become_messages_and_locked_ones_are_conflicts() -> None:
    finish = repairs.db_error(DatabaseError("exception 12 EMPJOB_NOT_EQUAL at procedure FINISH_SERVCARDS"))
    assert isinstance(finish, repairs.RepairLocked) and "засварчин" in str(finish)
    assert "Төлбөр" in str(repairs.db_error(DatabaseError("exception PAYMENT_NOT_EQUAL")))
    assert "тохиргоо" in str(
        repairs.db_error(DatabaseError("exception 47 -SERVCARD_CONFIG_ISNULL At procedure SERVCARDS2JOURNAL"))
    )
    unknown = repairs.db_error(DatabaseError("something else broke"))
    assert not isinstance(unknown, repairs.RepairLocked)


def test_header_row_becomes_the_screens_fields() -> None:
    known = {
        "status": 2,
        "vat_percent": 10.0,
        "warranty": "yes",
        "settle_later": "no",
        "internal": "yes",
        "garage_day": 1,
        "garage_price": 5000.0,
        "doc_no": "225217  ",
        "id": 19315,
    }
    h = repairs._header(tuple(known.get(key) for key, _ in repairs.HEADER_COLUMNS))
    assert (h["finished"], h["started"], h["vat_on"], h["warranty"]) == (True, True, True, True)
    assert (h["settle_later"], h["internal"]) == (False, True)
    assert (h["garage_on"], h["garage"], h["no"], h["doc_no"]) == (True, 5000.0, 225217, "225217")


def test_body_sheets_take_mechanic_shares_and_the_appraisal(car: dict[str, Any]) -> None:
    data = repairs.parse(
        _body(
            shares=[{"mech_id": 4699, "pct": [100, 0, 0, 40]}, {"mech_id": 4905, "pct": [0, 0, 0, 60]}],
            appraiser="Байгалмаа",
            appraisal_date="2026-11-17",
        ),
        repairs.BODY,
    )
    assert data["kind"] == repairs.BODY and len(data["shares"]) == 2 and data["shares"][0]["pct"] == [100, 0, 0, 40]
    assert data["appraiser"] == "Байгалмаа" and data["appraisal_date"].day == 17


def test_aggregate_sheets_ignore_shares(car: dict[str, Any]) -> None:
    assert repairs.parse(_body(shares=[{"mech_id": 1, "pct": [1, 1, 1, 1]}]))["shares"] == []


@pytest.mark.parametrize(
    "shares, text",
    [
        ("x", "жагсаалт"),
        ([{"mech_id": 4699, "pct": [100, 0, 0]}], "4 төрлийн"),
        ([{"pct": [0, 0, 0, 100]}], "4 төрлийн"),
        ([{"mech_id": 4699, "pct": [101, 0, 0, 0]}], "0–100"),
        ([{"mech_id": 4699, "pct": ["a", 0, 0, 0]}], "тоо"),
        ([{"mech_id": 1, "pct": [60, 0, 0, 0]}, {"mech_id": 2, "pct": [50, 0, 0, 0]}], "100-аас хэтэрсэн"),
    ],
)
def test_body_shares_are_checked(car: dict[str, Any], shares: Any, text: str) -> None:
    with pytest.raises(QuoteError) as e:
        repairs.parse(_body(shares=shares), repairs.BODY)
    assert text in str(e.value)


def test_incomplete_shares_are_fine_for_a_draft(car: dict[str, Any]) -> None:
    """Only finishing demands 100 % per work type, and the database checks that."""
    assert (
        repairs.parse(_body(shares=[{"mech_id": 1, "pct": [50, 0, 0, 0]}]), repairs.BODY)["shares"][0]["pct"][0] == 50
    )


def test_ids_are_sent_to_the_database_in_chunks_that_fit_an_in_list() -> None:
    chunks = list(repairs._chunks(list(range(450))))
    assert [len(c) for c in chunks] == [200, 200, 50] and chunks[2][0] == 400
    assert repairs._marks([1, 2, 3]) == "%s, %s, %s"
    assert list(repairs._chunks([])) == []


def test_the_mechanic_directory_is_limited_to_customers_flagged_as_employees() -> None:
    d = DIRECTORIES["mechanics"]
    assert d.table == "CUSTOMER" and d.where == "EMPLOYEE = 'yes'"


def test_payment_lines_split_one_income_over_several_methods() -> None:
    assert repairs.payment_lines({"amount": 5, "bank_id": 1}) == [{"amount": 5, "bank_id": 1}]
    lines = repairs.payment_lines(
        {"lines": [{"amount": 60, "bank_id": 1}, {"amount": 0, "bank_id": 2}, {"amount": "40", "bank_id": 3}]}
    )
    assert lines == [{"amount": 60, "bank_id": 1}, {"amount": "40", "bank_id": 3}]


@pytest.mark.parametrize(
    ("body", "text"),
    [
        ({"lines": []}, "Төлөх дүнгээ"),
        ({"lines": [{"amount": 0, "bank_id": 1}]}, "Төлөх дүнгээ"),
        ({"lines": "x"}, "жагсаалт"),
        ({"lines": [5]}, "мөр буруу"),
        ({"lines": [{"amount": "abc", "bank_id": 1}]}, "тоо"),
    ],
)
def test_payment_lines_refuse_bad_requests(body: dict[str, Any], text: str) -> None:
    with pytest.raises(repairs.RepairError, match=text):
        repairs.payment_lines(body)


class _FakeCursor:
    """Records the SQL of repairs.listing; the database answers "no cards"."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, list[Any]]] = []

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, sql: str, params: list[Any]) -> None:
        self.calls.append((sql, list(params)))

    def fetchone(self) -> tuple[int]:
        return (0,)

    def fetchall(self) -> list[Any]:
        return []


@pytest.fixture
def cursor(monkeypatch: MonkeyPatch) -> _FakeCursor:
    fake = _FakeCursor()
    monkeypatch.setattr(repairs.connection, "cursor", lambda: fake)
    return fake


def test_listing_period_by_entry_date_includes_the_whole_last_day(cursor: _FakeCursor) -> None:
    from datetime import datetime

    repairs.listing({"from": "2026-11-01", "to": "2026-11-30"}, 200, 0)
    sql, params = cursor.calls[0]
    assert "s.ENTRY_DATE >= %s" in sql and "s.ENTRY_DATE < %s" in sql and "EXIT_DATE" not in sql
    assert params[-2:] == [datetime(2026, 11, 1), datetime(2026, 12, 1)]
    assert cursor.calls[1][1] == params  # the page query has the same conditions as the count


def test_listing_period_by_exit_date(cursor: _FakeCursor) -> None:
    repairs.listing({"to": "2026-12-02", "date_field": "out"}, 200, 0)
    sql, _ = cursor.calls[0]
    assert "s.EXIT_DATE < %s" in sql and "s.ENTRY_DATE" not in sql.split("WHERE", 1)[1]


def test_listing_refuses_a_date_that_is_not_iso(cursor: _FakeCursor) -> None:
    with pytest.raises(QuoteError):
        repairs.listing({"from": "12/01/2026"}, 200, 0)
