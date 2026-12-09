"""The selection helper: which people a bulk action may act on (selection.pick and selection.subset)."""

from dataclasses import replace
from typing import Any

import pytest
from accounts.models import AccessScope, User
from django.http import QueryDict
from employees.models import Employee
from employees.services import macs_writes
from employees.tests.conftest import named
from macs.models import Nationality

from reports.filters import Filters, parse_filters, to_query
from reports.selection import subset
from reports.staff_list import REPORT
from reports.table import build_table

from .conftest import _make_user, legacy

pytestmark = pytest.mark.django_db

ALL = to_query(Filters(state="all"))  # every person, no other filter


def _person_of(row: Any) -> int:
    assert REPORT.person is not None
    return REPORT.person(row)


def _report_order(user: User, query: str = ALL) -> list[int]:
    """The people the staff list shows this user for this query, in report order."""
    table = build_table(REPORT, user, parse_filters(QueryDict(query)))
    return [_person_of(row) for row in table.rows]


@pytest.fixture
def people(actor: User, job_values: dict[str, Any]) -> dict[str, Employee]:
    """A, B and D have Монгол nationality, C has another one. A, B and C work in Санхүү, D in Маркетинг."""
    marketing = macs_writes.save_department("Маркетинг")
    mongol = named(Nationality, "Монгол")
    other = named(Nationality, "Бусад")
    return {
        "A": legacy(actor, job_values, nationality=mongol),
        "B": legacy(actor, job_values, nationality=mongol),
        "C": legacy(actor, job_values, nationality=other),
        "D": legacy(actor, job_values, nationality=mongol, department=marketing),
    }


@pytest.fixture
def scoped(people: dict[str, Employee]) -> User:
    """An HR user who may only see Санхүү: D (Маркетинг) is outside the scope."""
    user = _make_user("HR", "scoped-hr")
    AccessScope.objects.create(user=user, limited=True, department_ids=[people["A"].department_id])
    return user


def test_subset_keeps_only_chosen_people_and_drops_footer(hr_user: User, people: dict[str, Employee]) -> None:
    table = build_table(REPORT, hr_user, parse_filters(QueryDict(ALL)))
    table = replace(table, footer=[])  # a footer that a subset must not keep
    chosen = {people["A"].pk, people["C"].pk}
    part = subset(table, REPORT, chosen)
    assert [row[0].person for _, group in part.groups for row in group] == [
        p for p in _report_order(hr_user) if p in chosen
    ]
    assert part.count == 2
    assert part.rows and {_person_of(r) for r in part.rows} == chosen
    assert part.footer is None


def test_subset_of_grouped_table_keeps_group_order_and_drops_empty_groups(
    hr_user: User, people: dict[str, Employee]
) -> None:
    table = build_table(REPORT, hr_user, parse_filters(QueryDict(f"{ALL}&group=department")))
    assert len(table.groups) == 2
    part = subset(replace(table, footer=[]), REPORT, {people["D"].pk})
    assert len(part.groups) == 1
    label, group = part.groups[0]
    assert [row[0].person for row in group] == [people["D"].pk]
    assert part.count == 1
    assert part.footer is None


