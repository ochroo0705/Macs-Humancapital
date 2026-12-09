"""GET /api/v1/me/saved: the viewer's own saved tables and saved views in one list, narrowed by `kind`, `visibility` and
`q` (the name only), newest change first.

No Firebird: the workspace gate's switch, database and catalogue seams are monkeypatched as in
api/tests/test_assistant_workspace_api.py. The views need a report the viewer can open: the HR role opens staff-list.
"""

from datetime import UTC, datetime

import pytest
from accounts.models import User
from assistant import sqlanswer, ws_gate
from assistant.models import SavedTable
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import Client
from reports.models import SavedView
from sqlcore.catalogue import Column, View

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
EMPLOYEES = View(
    name="GOV_EMPLOYEES",
    description="Employees you may see",
    columns=(Column("ID", "employee id"), Column("NAME", "full name")),
)
BASE_SQL = "SELECT ID, NAME FROM GOV_EMPLOYEES"
MY_SAVED = "/api/v1/me/saved"
REPORT_KEY = "staff-list"
COLS = "cols=code&cols=email"
NO_STORE = "no-store"


@pytest.fixture(autouse=True)
def _clear_gate_cache() -> None:
    """The gate answer is cached per user for a minute: every test starts with an empty cache."""
    cache.clear()


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """The gate is closed (no views) until a test sets state["views"]; the switch and database are on."""
    state: dict[str, object] = {"views": ()}
    monkeypatch.setattr(sqlanswer, "_setting_enabled", lambda: True)
    monkeypatch.setattr(sqlanswer, "_database_ready", lambda: True)
    monkeypatch.setattr(ws_gate, "catalogue_views", lambda user: state["views"])
    return state


def open_gate(state: dict[str, object]) -> None:
    """Open the gate for every user. Clears the cached answers, since the gate changed within the test."""
    state["views"] = (EMPLOYEES,)
    cache.clear()


def _user(name: str, role: str | None = "HR") -> User:
    user = User.objects.create_user(name, password=PASSWORD)
    if role:
        user.groups.add(Group.objects.get(name=role))
    return user


def _table(author: User, name: str = "Жагсаалт", visibility: str = "shared", at: datetime | None = None) -> SavedTable:
    table = SavedTable.objects.create(
        name=name, sql=BASE_SQL, labels="", settings="", author=author, visibility=visibility
    )
    if at is not None:
        SavedTable.objects.filter(pk=table.pk).update(updated_at=at)
    return table


def _view(author: User, name: str = "Харагдац", visibility: str = "shared", at: datetime | None = None) -> SavedView:
    view = SavedView.objects.create(report=REPORT_KEY, name=name, query=COLS, author=author, visibility=visibility)
    if at is not None:
        SavedView.objects.filter(pk=view.pk).update(updated_at=at)
    return view


def _no_store(response: object) -> bool:
    return response.headers.get("Cache-Control") == NO_STORE  # type: ignore[attr-defined]


def test_anonymous_is_401(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    response = client.get(MY_SAVED)
    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"


def test_lists_own_tables_and_views_newest_first_with_kind(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    me = _user("my_saved_order")
    older_table = _table(me, "Хуучин хүснэгт", "shared", datetime(2026, 11, 1, 10, 0, tzinfo=UTC))
    newer_view = _view(me, "Шинэ харагдац", "private", datetime(2026, 11, 20, 10, 0, tzinfo=UTC))
    client.force_login(me)

    body = client.get(MY_SAVED).json()

    assert body["q"] == "" and body["kind"] == "" and body["visibility"] == ""
    rows = body["rows"]
    assert [(r["kind"], r["id"]) for r in rows] == [("view", newer_view.pk), ("table", older_table.pk)]

    view_row, table_row = rows
    assert view_row["name"] == "Шинэ харагдац"
    assert view_row["report_key"] == REPORT_KEY
    assert view_row["report_title"] != ""
    assert view_row["visibility"] == "private"
    assert view_row["visibility_label"] == "Хувийн"
    assert view_row["open_url"].startswith("/reports/staff-list")
    assert view_row["can_delete"] is True
    assert view_row["updated_on"] == "2026-11-20"

    assert table_row["report_key"] == "" and table_row["report_title"] == ""
    assert table_row["visibility"] == "shared"
    assert table_row["visibility_label"] == "Хамтын"
    assert table_row["open_url"] == f"/assistant/saved/{older_table.pk}/"
    assert table_row["can_delete"] is True
    assert table_row["updated_on"] == "2026-11-01"


def test_other_users_items_never_appear(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    me = _user("my_saved_me")
    other = _user("my_saved_other")
    mine_table = _table(me, "Миний хүснэгт")
    mine_view = _view(me, "Миний харагдац")
    _table(other, "Бусдын хамтын", "shared")
    _table(other, "Бусдын хувийн", "private")
    _view(other, "Бусдын хамтын харагдац", "shared")
    _view(other, "Бусдын хувийн харагдац", "private")
    client.force_login(me)

    ids = {(r["kind"], r["id"]) for r in client.get(MY_SAVED).json()["rows"]}
    assert ids == {("table", mine_table.pk), ("view", mine_view.pk)}


def test_kind_filter_table_and_view(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    me = _user("my_saved_kind")
    table = _table(me)
    view = _view(me)
    client.force_login(me)

    tables = client.get(MY_SAVED, {"kind": "table"}).json()
    assert tables["kind"] == "table"
    assert [(r["kind"], r["id"]) for r in tables["rows"]] == [("table", table.pk)]

    views = client.get(MY_SAVED, {"kind": "view"}).json()
    assert views["kind"] == "view"
    assert [(r["kind"], r["id"]) for r in views["rows"]] == [("view", view.pk)]


def test_visibility_filter(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    me = _user("my_saved_vis")
    shared_table = _table(me, "Хамтын хүснэгт", "shared")
    private_view = _view(me, "Хувийн харагдац", "private")
    client.force_login(me)

    shared = client.get(MY_SAVED, {"visibility": "shared"}).json()
    assert shared["visibility"] == "shared"
    assert {(r["kind"], r["id"]) for r in shared["rows"]} == {("table", shared_table.pk)}

    private = client.get(MY_SAVED, {"visibility": "private"}).json()
    assert private["visibility"] == "private"
    assert {(r["kind"], r["id"]) for r in private["rows"]} == {("view", private_view.pk)}


def test_q_matches_name_only_case_insensitive(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    me = _user("zzqqmatch")  # the username matches "zzqq", but q is the name only
    named = _table(me, "Тайлан Жагсаалт")
    _table(me, "Өөр нэр")
    client.force_login(me)

    found = client.get(MY_SAVED, {"q": "ТАЙЛАН"}).json()
    assert found["q"] == "ТАЙЛАН"
    assert {(r["kind"], r["id"]) for r in found["rows"]} == {("table", named.pk)}

    by_username = client.get(MY_SAVED, {"q": "zzqq"}).json()
    assert by_username["rows"] == []


def test_gate_closed_hides_tables_but_keeps_views(db: None, client: Client, gate: dict[str, object]) -> None:
    # The gate is closed: no views in the catalogue. The tables go; the saved views still list.
    me = _user("my_saved_gate")
    _table(me)
    view = _view(me)
    client.force_login(me)

    rows = client.get(MY_SAVED).json()["rows"]
    assert [(r["kind"], r["id"]) for r in rows] == [("view", view.pk)]


def test_no_reports_permission_hides_views_but_keeps_tables(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    # No role: no reports.view_reports, so the staff-list views are not openable and are not listed.
    me = _user("my_saved_norole", role=None)
    table = _table(me)
    _view(me)
    client.force_login(me)

    rows = client.get(MY_SAVED).json()["rows"]
    assert [(r["kind"], r["id"]) for r in rows] == [("table", table.pk)]


def test_hostile_params_never_500(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    me = _user("my_saved_hostile")
    _table(me)
    client.force_login(me)

    for params in (
        {"q": "a\x00b"},
        {"q": "x" * 10_000},
        {"kind": "zzz"},
        {"visibility": "zzz"},
        {"kind": "zzz", "visibility": "zzz", "q": "\x00"},
    ):
        response = client.get(MY_SAVED, params)
        assert response.status_code == 200, params

    body = client.get(MY_SAVED, {"kind": "zzz", "visibility": "zzz"}).json()
    assert body["kind"] == "" and body["visibility"] == ""
    assert "\x00" not in client.get(MY_SAVED, {"q": "a\x00b"}).json()["q"]
    assert len(client.get(MY_SAVED, {"q": "x" * 10_000}).json()["q"]) == 10_000


def test_answer_is_no_store(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    me = _user("my_saved_nostore")
    client.force_login(me)
    response = client.get(MY_SAVED)
    assert response.status_code == 200
    assert _no_store(response)


SAVED_NAV_LABEL = "Миний хадгалсан"
SAVED_NAV_PATH = "/me/saved/"
NAV = "/api/v1/nav"


def _nav_group(body: list[dict[str, object]], key: str) -> dict[str, object] | None:
    return next((g for g in body if g["key"] == key), None)  # type: ignore[return-value]


def _nav_item(body: list[dict[str, object]], label: str) -> dict[str, object] | None:
    for group in body:
        for item in group["items"]:  # type: ignore[attr-defined]
            if item["label"] == label:  # type: ignore[index]
                return item  # type: ignore[return-value]
    return None


def test_nav_has_my_saved_item_and_it_is_active_on_its_page(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    me = _user("my_saved_nav_on")
    client.force_login(me)

    body = client.get(NAV, {"path": SAVED_NAV_PATH}).json()

    group = _nav_group(body, "saved")
    assert group is not None
    item = _nav_item(body, SAVED_NAV_LABEL)
    assert item is not None
    assert item["url"] == SAVED_NAV_PATH
    assert item["active"] is True
    assert group["active"] is True


def test_nav_item_is_inactive_on_another_path(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    me = _user("my_saved_nav_off")
    client.force_login(me)

    body = client.get(NAV, {"path": "/assistant/saved/"}).json()

    item = _nav_item(body, SAVED_NAV_LABEL)
    assert item is not None
    assert item["active"] is False
    saved_table = _nav_item(body, "Хадгалсан хүснэгт")
    assert saved_table is not None
    assert saved_table["active"] is True


def test_nav_item_absent_without_workspace_and_reports_permission(
    db: None, client: Client, gate: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    open_gate(gate)
    # conftest stubs the workspace right to True; put the real role check back for this test.
    monkeypatch.setattr(ws_gate, "_may_use", lambda user: user.has_perm(ws_gate.USE_PERMISSION))
    # No role: no workspace right and no reports.view_reports, so the group is left out.
    me = _user("my_saved_nav_none", role=None)
    client.force_login(me)

    body = client.get(NAV, {"path": SAVED_NAV_PATH}).json()

    assert _nav_group(body, "saved") is None
    assert _nav_item(body, SAVED_NAV_LABEL) is None


def test_nav_malformed_path_is_200_and_nothing_active(db: None, client: Client, gate: dict[str, object]) -> None:
    open_gate(gate)
    me = _user("my_saved_nav_bad")
    client.force_login(me)

    response = client.get(NAV, {"path": "//["})

    assert response.status_code == 200
    body = response.json()
    item = _nav_item(body, SAVED_NAV_LABEL)
    assert item is not None
    assert item["active"] is False
    assert all(g["active"] is False for g in body)
