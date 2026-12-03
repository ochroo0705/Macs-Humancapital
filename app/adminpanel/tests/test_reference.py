"""The reference list service for departments and positions: list_reference, save_reference and delete_reference. Rights
come from the models' ReferenceAdmin (ordinary model permissions). A delete of a row still in use is refused as an ok
False answer with ListEntryInUse's own message, and the row stays."""

from typing import Any

import pytest
from accounts.models import User
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.http import Http404
from django.test.utils import CaptureQueriesContext
from employees.models import Department, DepartmentExt, Position, PositionExt
from employees.services import macs_writes
from employees.services.macs_writes import ListEntryInUse
from macs.models import Employee

from adminpanel.reference import delete_reference, list_reference, save_reference

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
MODEL = {"departments": Department, "positions": Position}
EXT = {"departments": DepartmentExt, "positions": PositionExt}
LINK = {"departments": "department", "positions": "position"}
MAX_LENGTH = {"departments": 25, "positions": 100}


def _user(name: str, codenames: list[str]) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_staff=True)
    for codename in codenames:
        user.user_permissions.add(Permission.objects.get(content_type__app_label="macs", codename=codename))
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _all_rights(kind: str) -> list[str]:
    model_name = MODEL[kind]._meta.model_name
    return [f"{verb}_{model_name}" for verb in ("view", "add", "change", "delete")]


def _entry(kind: str, name: str, active: bool = True) -> Any:
    row = macs_writes.save_department(name) if kind == "departments" else macs_writes.save_position(name)
    EXT[kind].objects.filter(pk=row.pk).update(active=active)
    return row


def _used(kind: str, row: Any) -> None:
    """A real referencing row: an employee whose department (or position) is this entry."""
    Employee.objects.create(given_name="Холбоос", **{LINK[kind]: row})


def _logs(user: User, kind: str, flag: int, pk: int) -> int:
    content_type = ContentType.objects.get_for_model(MODEL[kind])
    return LogEntry.objects.filter(
        user_id=user.pk, content_type=content_type, object_id=str(pk), action_flag=flag
    ).count()


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_list_sorted_with_used_flag(kind: str) -> None:
    manager = _user("reference_list_manager", _all_rights(kind))
    beta = _entry(kind, "Бета")
    alpha = _entry(kind, "Альфа", active=False)
    _used(kind, beta)

    result = list_reference(manager, kind)

    assert [row["name"] for row in result["rows"]] == ["Альфа", "Бета"]
    assert [row["used"] for row in result["rows"]] == [False, True]
    assert [row["active"] for row in result["rows"]] == [False, True]
    assert result["rows"][0]["id"] == alpha.pk
    assert result["can_add"] is True
    assert result["can_change"] is True
    assert result["can_delete"] is True


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_list_search_and_active_filter(kind: str) -> None:
    manager = _user("reference_search_manager", _all_rights(kind))
    _entry(kind, "Санхүү")
    _entry(kind, "Худалдаа", active=False)
    _entry(kind, "Санхүүгийн бүртгэл", active=False)

    found = list_reference(manager, kind, q=" санхүү ")
    assert [row["name"] for row in found["rows"]] == ["Санхүү", "Санхүүгийн бүртгэл"]

    inactive = list_reference(manager, kind, active="0")
    assert [row["name"] for row in inactive["rows"]] == ["Санхүүгийн бүртгэл", "Худалдаа"]

    active = list_reference(manager, kind, active="1")
    assert [row["name"] for row in active["rows"]] == ["Санхүү"]


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_add_creates_row_and_ext_active(kind: str) -> None:
    manager = _user("reference_add_manager", _all_rights(kind))

    result = save_reference(manager, kind, None, "Шинэ нэр", True)

    assert result["ok"] is True
    assert result["id"] is not None
    assert MODEL[kind].objects.get(pk=result["id"]).name == "Шинэ нэр"
    assert EXT[kind].objects.get(pk=result["id"]).active is True
    assert _logs(manager, kind, ADDITION, result["id"]) == 1


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_rename_keeps_ext_active_change(kind: str) -> None:
    manager = _user("reference_rename_manager", _all_rights(kind))
    row = _entry(kind, "Хуучин нэр", active=True)

    result = save_reference(manager, kind, row.pk, "Шинэ нэр", False)

    assert result["ok"] is True
    row.refresh_from_db()
    assert row.name == "Шинэ нэр"
    assert EXT[kind].objects.get(pk=row.pk).active is False
    assert _logs(manager, kind, CHANGE, row.pk) == 1


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_blank_name_refused(kind: str) -> None:
    manager = _user("reference_blank_manager", _all_rights(kind))
    before = MODEL[kind].objects.count()

    result = save_reference(manager, kind, None, "   ", True)

    assert result["ok"] is False
    assert "name" in result["field_errors"]
    assert MODEL[kind].objects.count() == before


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_department_name_over_25_refused_as_text(kind: str) -> None:
    manager = _user("reference_length_manager", _all_rights(kind))
    too_long = "а" * (MAX_LENGTH[kind] + 1)
    before = MODEL[kind].objects.count()

    result = save_reference(manager, kind, None, too_long, True)

    assert result["ok"] is False
    assert "name" in result["field_errors"]
    assert MODEL[kind].objects.count() == before


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_delete_unused_removes_row_and_ext(kind: str) -> None:
    manager = _user("reference_delete_manager", _all_rights(kind))
    row = _entry(kind, "Устах")

    result = delete_reference(manager, kind, row.pk)

    assert result == {"ok": True, "form_errors": []}
    assert not MODEL[kind].objects.filter(pk=row.pk).exists()
    assert not EXT[kind].objects.filter(pk=row.pk).exists()
    assert _logs(manager, kind, DELETION, row.pk) == 1


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_delete_used_refused_row_kept(kind: str) -> None:
    manager = _user("reference_used_manager", _all_rights(kind))
    row = _entry(kind, "Ашиглагдсан")
    _used(kind, row)

    result = delete_reference(manager, kind, row.pk)

    assert result["ok"] is False
    assert result["form_errors"] == [str(ListEntryInUse(1))]
    assert MODEL[kind].objects.filter(pk=row.pk).exists()
    assert EXT[kind].objects.filter(pk=row.pk).exists()
    assert _logs(manager, kind, DELETION, row.pk) == 0


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_view_only_user_cannot_write(kind: str) -> None:
    viewer = _user("reference_viewer", [f"view_{MODEL[kind]._meta.model_name}"])
    row = _entry(kind, "Харах зөвхөн")

    listed = list_reference(viewer, kind)
    assert listed["can_add"] is False
    assert listed["can_change"] is False
    assert listed["can_delete"] is False

    with pytest.raises(PermissionDenied):
        save_reference(viewer, kind, None, "Нэмэх оролдлого", True)
    with pytest.raises(PermissionDenied):
        save_reference(viewer, kind, row.pk, "Засах оролдлого", True)
    with pytest.raises(PermissionDenied):
        delete_reference(viewer, kind, row.pk)
    assert MODEL[kind].objects.filter(pk=row.pk).exists()


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_user_without_view_404(kind: str) -> None:
    nobody = _user("reference_nobody", [])

    with pytest.raises(Http404):
        list_reference(nobody, kind)
    with pytest.raises(Http404):
        save_reference(nobody, kind, None, "Нэр", True)
    with pytest.raises(Http404):
        delete_reference(nobody, kind, 1)


@pytest.mark.parametrize("kind", ["departments", "positions"])
def test_list_query_count_bounded(kind: str) -> None:
    manager = _user("reference_count_manager", _all_rights(kind))
    rows = [_entry(kind, f"Нэр {number:02d}") for number in range(30)]
    _used(kind, rows[0])

    with CaptureQueriesContext(connection) as context:
        result = list_reference(manager, kind)

    assert len(result["rows"]) == 30
    assert sum(row["used"] for row in result["rows"]) == 1
    assert len(context.captured_queries) <= 6
