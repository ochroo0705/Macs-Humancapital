"""The workspace gate lives in assistant.ws_gate, outside the view module (the API must not import views)."""

import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from sqlcore.catalogue import Column, View

from assistant import sqlanswer, ws_gate, ws_views
from assistant.ws_limits import EXPORT_MAX_ROWS as LIMIT_EXPORT_MAX_ROWS

EMPLOYEES = View(
    name="GOV_EMPLOYEES",
    description="Employees you may see",
    columns=(Column("ID", "employee id"), Column("NAME", "full name")),
)


@pytest.fixture(autouse=True)
def _clear_gate_cache():
    cache.clear()
    yield
    cache.clear()


def test_anonymous_user_is_refused_without_a_database_query(db: None, django_assert_num_queries: object) -> None:
    with django_assert_num_queries(0):  # type: ignore[operator]
        assert ws_gate.can_use_workspace(AnonymousUser()) is False


def test_constants_keep_their_old_values() -> None:
    assert ws_gate.GATE_CACHE_SECONDS == 60
    assert ws_gate.EXPORT_MAX_ROWS == 20000
    assert ws_gate.EXPORT_MAX_ROWS == LIMIT_EXPORT_MAX_ROWS
    assert ws_gate.XLSX_TYPE == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def test_ws_views_reexports_the_gate_objects() -> None:
    assert ws_views.can_use_workspace is ws_gate.can_use_workspace
    assert ws_views.GATE_CACHE_SECONDS == ws_gate.GATE_CACHE_SECONDS
    assert ws_views.XLSX_TYPE == ws_gate.XLSX_TYPE
    assert ws_views._catalogue_views is ws_gate.catalogue_views


def test_gate_opens_for_a_user_with_the_permission_and_a_view(
    db: None, role_user, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = role_user("staff")
    monkeypatch.setattr(ws_gate, "_may_use", lambda viewer: True)
    monkeypatch.setattr(sqlanswer, "_setting_enabled", lambda: True)
    monkeypatch.setattr(sqlanswer, "_database_ready", lambda: True)
    monkeypatch.setattr(ws_gate, "catalogue_views", lambda viewer: (EMPLOYEES,))

    assert ws_gate.can_use_workspace(user) is True


def test_gate_stays_closed_when_the_switch_is_off(
    db: None, role_user, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = role_user("staff")
    monkeypatch.setattr(ws_gate, "_may_use", lambda viewer: True)
    monkeypatch.setattr(sqlanswer, "_setting_enabled", lambda: False)
    monkeypatch.setattr(sqlanswer, "_database_ready", lambda: True)
    monkeypatch.setattr(ws_gate, "catalogue_views", lambda viewer: (EMPLOYEES,))

    assert ws_gate.can_use_workspace(user) is False
