"""Structured old and new values in the activity log for the personal list rows (audit-logs task 12)."""

import re
from datetime import date
from typing import Any

import pytest
from accounts.models import User
from django.db import connection
from django.template.loader import render_to_string
from django.test.utils import CaptureQueriesContext
from macs.models import FamilyRelation

from employees.models import ActivityEntry, Employee
from employees.services import personal_writes as pw
from employees.services import records

from .test_personal_views import lists

__all__ = ["lists"]  # the fixture, imported for these tests
pytestmark = pytest.mark.django_db
TODAY = date(2026, 10, 29)


def _latest(employee: Employee) -> ActivityEntry:
    return ActivityEntry.objects.filter(employee=employee).latest("id")


def _list_name(pk: int) -> str:
    """The stored name of a code-list row. MACS's trigger on Firebird writes list names in upper case, so the
    expected text is read back from the row rather than written as typed."""
    return str(FamilyRelation.objects.get(pk=pk).name)


def _mentions(sql: str, table: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(connection.ops.quote_name(table))}(?!\w)", sql) is not None


def _header(entry: ActivityEntry) -> str:
    return render_to_string("employees/_activity_latest.html", {"latest_activity": entry, "today": TODAY})


def test_header_keeps_the_first_change_for_field_and_salary_edits(hired: Employee, actor: User) -> None:
    records.update_employee(hired, {"clan_name": "Хонгор"}, actor)
    field_entry = _latest(hired)
    assert field_entry.header_change == field_entry.changes[0]
    assert f"{field_entry.changes[0]['field']}: " in _header(field_entry)

    records.update_salary_insurance(hired, {"social_insurance_no": "НД-1234"}, actor)
    salary_entry = _latest(hired)
    assert salary_entry.header_change == salary_entry.changes[0]
    assert f"{salary_entry.changes[0]['field']}: " in _header(salary_entry)


def test_changed_list_name_costs_one_query_per_list(hired: Employee, lists: dict[str, Any], actor: User) -> None:
    """Old and new names of a changed code-list value come from one IN query; an unchanged one costs none."""
    key = pw.add(
        "family",
        hired,
        {"relation_id": lists["relation"].pk, "given_name": "Болд", "surname": None, "birth_date": None},
        {},
        actor,
    )
    other = FamilyRelation.objects.create(name="Ээж", fm_type="mother").pk
    loaded = pw.load("family", hired, key)
    assert loaded is not None
    with CaptureQueriesContext(connection) as changed:
        pw.update("family", hired, key, loaded, {"relation_id": other}, {}, actor)
    assert _latest(hired).changes == [
        {"field": "Хамаарал", "old": _list_name(lists["relation"].pk), "new": _list_name(other)}
    ]
    loaded = pw.load("family", hired, key)
    assert loaded is not None
    with CaptureQueriesContext(connection) as unchanged:
        pw.update("family", hired, key, loaded, {"given_name": "Дорж"}, {}, actor)
    list_queries = [q for q in changed.captured_queries if _mentions(q["sql"], "family_members")]
    assert len(list_queries) == 1
    assert not [q for q in unchanged.captured_queries if _mentions(q["sql"], "family_members")]
    assert len(changed.captured_queries) - len(unchanged.captured_queries) <= 1
