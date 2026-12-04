"""The vehicle handover act (acts.py): request checks, the SQL it sends, and its routes. No database: a fake cursor."""

import base64
import contextlib
from datetime import datetime
from typing import Any

import pytest
from django.test import Client
from pytest import MonkeyPatch

from autoservice import acts, repairs, tokens, views_repairs
from autoservice.quotes import QuoteError

# A card row as _card reads it: (SERV_STATUS, TMPLT_ACCEPTED, CARTYPE_IDENT, CAR_TYPE.DESCRIPTION)
OPEN = (0, 0, 2, "Суудлын")


class _Cursor:
    """Answers the card query with `card` (None = no such card) and SELECT COUNT(*) with `count`; records the SQL."""

    def __init__(self, card: tuple[Any, ...] | None = OPEN, count: int = 0, rows: list[Any] | None = None) -> None:
        self.card, self.count, self.rows = card, count, rows or []
        self.other: tuple[Any, ...] | None = None  # the SERVCARD_OTHERINFO row
        self.calls: list[tuple[str, list[Any]]] = []
        self._last = ""

    def __enter__(self) -> "_Cursor":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, sql: str, params: list[Any]) -> None:
        self.calls.append((sql, list(params)))
        self._last = sql

    def fetchone(self) -> Any:
        if "COUNT(*)" in self._last:
            return (self.count,)
        if "FROM SERVCARD_OTHERINFO" in self._last:
            return self.other
        return self.card

    def fetchall(self) -> list[Any]:
        return self.rows

    def sql(self, start: str) -> list[tuple[str, list[Any]]]:
        return [(s, p) for s, p in self.calls if s.lstrip().startswith(start)]


@pytest.fixture
def db(monkeypatch: MonkeyPatch) -> _Cursor:
    fake = _Cursor()
    monkeypatch.setattr(acts.connection, "cursor", lambda: fake)
    return fake


# ---- parse ----


def test_parse_cleans_items_and_defaults_the_count_to_one() -> None:
    items = acts.parse(
        {"items": [{"name": "  Дугуй   нөөц ", "note": " зүүн ", "checked": 1}, {"name": "Түлхүүр", "qty": ""}]}
    )
    assert items[0] == {"name": "Дугуй нөөц", "qty": 1.0, "note": "зүүн", "note2": "", "checked": True}
    assert items[1]["qty"] == 0.0 and items[1]["checked"] is False


@pytest.mark.parametrize(
    "body, text",
    [
        ({"items": "A"}, "items"),
        ({"items": [{"name": ""}]}, "нэрийг оруулна"),
        ({"items": [{"name": "x" * 51}]}, "50 тэмдэгт"),
        ({"items": [{"name": "Домкрат"}, {"name": "домкрат "}]}, "давхардсан"),
        ({"items": [{"name": "A", "qty": "abc"}]}, "тоо оруулна"),
        ({"items": [{"name": "A", "qty": -1}]}, "хооронд"),
        ({"items": [{"name": "A", "note": "x" * 201}]}, "тайлбар #1"),
        ({"items": [{"name": "A", "note2": "x" * 201}]}, "тайлбар #2"),
        ({"items": ["A"]}, "мөр буруу"),
    ],
)
def test_parse_refuses_bad_requests(body: dict[str, Any], text: str) -> None:
    with pytest.raises(QuoteError, match=text):
        acts.parse(body)


def test_parse_without_items_keeps_them() -> None:
    assert acts.parse({"other": {"note": "x"}}) is None


# ---- "Бусад мэдээлэл" ----

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 20
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def _url(data: bytes, mime: str = "image/jpeg") -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def test_parse_other_sends_only_the_fields_given() -> None:
    assert acts.parse_other({}) == {}
    other = acts.parse_other(
        {"other": {"date": "2026-12-03", "note": " зураастай ", "front": _url(JPEG), "side": None}}
    )
    assert other == {"ACT_DATE": datetime(2026, 12, 3), "NOTE": "зураастай", "PIC1": JPEG, "PIC2": None}
    assert acts.parse_other({"other": {"date": ""}}) == {"ACT_DATE": None}


@pytest.mark.parametrize(
    "other, text",
    [
        ("x", "other"),
        ({"date": "03/12/2026"}, "YYYY-MM-DD"),
        ({"note": "x" * 201}, "Бусад"),
        ({"front": "http://example.com/a.jpg"}, "Урдаас"),
        ({"side": _url(b"not an image")}, "Хажуугаас"),
        ({"front": _url(PNG + b"0" * acts.IMAGE_MAX)}, "KB"),
    ],
)
def test_parse_other_refuses_bad_requests(other: Any, text: str) -> None:
    with pytest.raises(QuoteError, match=text):
        acts.parse_other({"other": other})


def test_load_shows_the_other_info_and_its_pictures(db: _Cursor) -> None:
    db.other = (datetime(2026, 12, 3), "зураастай ", PNG, b"unknown")
    other = acts.load(7)["other"]  # type: ignore[index]
    assert other == {"date": "2026-12-03", "note": "зураастай", "front": _url(PNG, "image/png"), "side": None}


def test_load_without_other_info(db: _Cursor) -> None:
    assert acts.load(7)["other"] == {"date": "", "note": "", "front": None, "side": None}  # type: ignore[index]


def test_save_writes_only_the_other_info_sent(db: _Cursor) -> None:
    db.card = (0, 0, None, None)  # no car type: fine while the items are left alone
    assert acts.save(7, None, {"NOTE": "x", "PIC1": JPEG}) is True
    ((sql, params),) = db.sql("UPDATE OR INSERT INTO SERVCARD_OTHERINFO")
    assert "(SERVCARD_IDENT, NOTE, PIC1)" in sql and "MATCHING (SERVCARD_IDENT)" in sql
    assert params == [7, "x", JPEG]
    assert not db.sql("DELETE FROM SERVCARD_ACT")


# ---- load / template ----


def test_load_reads_the_items_and_the_state(db: _Cursor) -> None:
    db.card = (1, 1, 2, "Суудлын   ")
    db.rows = [("Домкрат   ", 1.0, "", None, 1)]
    act = acts.load(7, repairs.BODY)
    assert act == {
        "card_id": 7,
        "car_type_id": 2,
        "car_type": "Суудлын",
        "accepted": True,
        "locked": True,
        "items": [{"name": "Домкрат", "qty": 1.0, "note": "", "note2": "", "checked": True}],
        "other": {"date": "", "note": "", "front": None, "side": None},
    }
    assert db.calls[0][1] == [7, repairs.BODY]  # the card is looked up in its own shop


def test_load_of_a_missing_card_is_none(db: _Cursor) -> None:
    db.card = None
    assert acts.load(7) is None


def test_template_is_the_car_types_items(db: _Cursor) -> None:
    db.rows = [("Домкрат ",), ("",), ("Түлхүүр",)]
    assert acts.template(7) == ["Домкрат", "Түлхүүр"]
    sql, params = db.calls[-1]
    assert "FROM CAR_TEMPLATE" in sql and params == [2]


def test_template_without_a_car_type_is_empty(db: _Cursor) -> None:
    db.card = (0, 0, None, None)
    assert acts.template(7) == []


# ---- save / accept ----


def test_save_rewrites_the_items_with_the_cards_car_type(db: _Cursor) -> None:
    items = acts.parse({"items": [{"name": "Домкрат", "qty": 1, "note": "a", "note2": "b", "checked": True}]})
    assert acts.save(7, items) is True
    assert not db.sql("UPDATE OR INSERT")  # no other info sent: none written
    assert db.sql("DELETE FROM SERVCARD_ACT")[0][1] == [7]
    ((_, params),) = db.sql("INSERT INTO SERVCARD_ACT")
    assert params == [7, 2, "Домкрат", 1.0, "a", "b", 1]


@pytest.mark.parametrize(
    "card, error, text",
    [
        ((repairs.FINISHED, 0, 2, ""), repairs.RepairLocked, "Дууссан"),
        ((0, 1, 2, ""), repairs.RepairLocked, "батлагдсан"),
        ((0, 0, None, None), QuoteError, "ангилал"),
    ],
)
def test_save_is_refused_and_writes_nothing(db: _Cursor, card: tuple[Any, ...], error: type, text: str) -> None:
    db.card = card
    with pytest.raises(error, match=text):
        acts.save(7, [], {} if card[2] is None else {"NOTE": "x"})
    assert not db.sql("DELETE") and not db.sql("INSERT") and not db.sql("UPDATE")


def test_save_of_a_missing_card_is_false(db: _Cursor) -> None:
    db.card = None
    assert acts.save(7, []) is False


def test_accept_needs_saved_items(db: _Cursor) -> None:
    with pytest.raises(QuoteError, match="хадгална уу"):
        acts.accept(7)
    assert not db.sql("UPDATE")


def test_accept_marks_the_card(db: _Cursor) -> None:
    db.count = 3
    assert acts.accept(7) is True
    ((sql, params),) = db.sql("UPDATE")
    assert "TMPLT_ACCEPTED = 1" in sql and params == [7]


# ---- routes ----


@pytest.fixture
def client(monkeypatch: MonkeyPatch) -> Client:
    # _run wraps writes in a transaction; there is no database here, so it is a plain block.
    monkeypatch.setattr(views_repairs.transaction, "atomic", contextlib.nullcontext)
    token, _ = tokens.issue("u", "")
    return Client(headers={"Authorization": f"Bearer {token}"})


def test_routes_need_a_token() -> None:
    assert Client().get("/api/autoservice/repairs/7/act").status_code == 401


def test_routes_of_both_shops(client: Client, db: _Cursor) -> None:
    assert client.get("/api/autoservice/repairs/7/act").json()["car_type"] == "Суудлын"
    client.get("/api/autoservice/body-repairs/7/act")
    card_lookups = [params for sql, params in db.calls if "FROM SERVCARDS s" in sql]
    assert card_lookups[-1] == [7, repairs.BODY]  # each shop looks the card up in its own kind
    db.rows = [("Домкрат",)]
    assert client.get("/api/autoservice/body-repairs/7/act/template").json() == {"items": ["Домкрат"]}


def test_put_saves_and_answers_the_act(client: Client, db: _Cursor) -> None:
    r = client.put("/api/autoservice/repairs/7/act", {"items": [{"name": "Домкрат"}]}, content_type="application/json")
    assert r.status_code == 200 and db.sql("INSERT INTO SERVCARD_ACT")


def test_put_answers_400_for_a_bad_request_and_409_once_approved(client: Client, db: _Cursor) -> None:
    put = lambda body: client.put("/api/autoservice/repairs/7/act", body, content_type="application/json")  # noqa: E731
    assert put({"items": [{"name": ""}]}).status_code == 400
    assert client.put("/api/autoservice/repairs/7/act", "nope", content_type="application/json").status_code == 400
    db.card = (0, 1, 2, "")
    r = put({"items": [{"name": "Домкрат"}]})
    assert r.status_code == 409 and "батлагдсан" in r.json()["error"]["message"]


def test_missing_card_is_404(client: Client, db: _Cursor) -> None:
    db.card = None
    assert client.get("/api/autoservice/repairs/7/act").status_code == 404
    assert client.get("/api/autoservice/repairs/7/act/template").status_code == 404
    assert client.post("/api/autoservice/repairs/7/act/accept").status_code == 404


def test_accept_route(client: Client, db: _Cursor) -> None:
    db.count = 1
    assert client.post("/api/autoservice/repairs/7/act/accept").status_code == 200
    assert db.sql("UPDATE SERVCARDS SET TMPLT_ACCEPTED")
