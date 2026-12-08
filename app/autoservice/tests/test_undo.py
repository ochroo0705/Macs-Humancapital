"""Reopening a finished card ("Буцаах"), as the desktop's btnUndoClick (order_aggreg.pas:4441). No database."""

import contextlib
from typing import Any

import pytest
from django.test import Client
from pytest import MonkeyPatch
from pytest_django.fixtures import SettingsWrapper

from autoservice import repairs, tokens, views_repairs
from autoservice.repairs import CHECKED_CARD, EBARIMT_ISSUED, FINISHED, NOT_FINISHED, STARTED, undo_refusal


def test_only_a_finished_unchecked_card_without_an_ebarimt() -> None:
    assert undo_refusal(FINISHED, None, None, None) is None
    assert undo_refusal(FINISHED, 0, "no", "  ") is None
    assert undo_refusal(STARTED, None, None, None) == NOT_FINISHED
    assert undo_refusal(FINISHED, 1, None, None) == CHECKED_CARD
    assert undo_refusal(FINISHED, None, "yes", None) == EBARIMT_ISSUED
    assert undo_refusal(FINISHED, None, "no", "0123456789") == EBARIMT_ISSUED


class _Cursor:
    def __init__(self, row: Any) -> None:
        self.row = row
        self.calls: list[tuple[str, list[Any]]] = []

    def __enter__(self) -> "_Cursor":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, sql: str, params: list[Any]) -> None:
        self.calls.append((sql, list(params)))

    def fetchone(self) -> Any:
        return self.row


def test_undo_runs_the_desktop_statement(monkeypatch: MonkeyPatch) -> None:
    c = _Cursor((2, None, "no", None))
    monkeypatch.setattr(repairs.connection, "cursor", lambda: c)
    assert repairs.undo(7, repairs.BODY)
    assert c.calls[0][1] == [7, repairs.BODY]
    assert c.calls[1] == ("UPDATE SERVCARDS SET SERV_STATUS = 1 WHERE SERVCARD_ID = %s", [7])


def test_undo_refusals_write_nothing(monkeypatch: MonkeyPatch) -> None:
    for row, err in [((1, None, None, None), repairs.RepairError), ((2, None, "yes", None), repairs.RepairLocked)]:
        c = _Cursor(row)
        monkeypatch.setattr(repairs.connection, "cursor", lambda c=c: c)
        with pytest.raises(err):
            repairs.undo(7)
        assert len(c.calls) == 1
    monkeypatch.setattr(repairs.connection, "cursor", lambda: _Cursor(None))
    assert repairs.undo(7) is False


def test_undo_route_needs_all(settings: SettingsWrapper, monkeypatch: MonkeyPatch) -> None:
    settings.AUTOSERVICE_ENFORCE_RIGHTS = True
    monkeypatch.setattr(views_repairs.transaction, "atomic", contextlib.nullcontext)
    monkeypatch.setattr(repairs, "undo", lambda pk, kind=1: False)

    def post(serv: str) -> int:
        token, _ = tokens.issue("u", "", serv)
        r = Client().post("/api/autoservice/body-repairs/7/undo", headers={"Authorization": f"Bearer {token}"})
        return int(r.status_code)

    assert post("n1n2") == 403
    assert post("all") == 404  # let through; the card is not there
