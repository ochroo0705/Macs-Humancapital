"""The checklist action of the report selection: the form pop-up (POST without `confirm`) and the start of an
offboarding checklist for each picked person (POST with `confirm`). Refused fields come back as the pop-up with
status 200 and the error in it."""

from typing import Any

import pytest
from accounts.models import User
from checklists.models import Checklist, ChecklistKind, ChecklistTemplate, ChecklistTemplateTask
from employees.models import Employee
from employees.services import macs_writes
from employees.tests.conftest import named
from macs.models import Nationality

from reports.filters import Filters, to_query

from .conftest import legacy

pytestmark = pytest.mark.django_db

ALL = to_query(Filters(state="all"))
QUERY = f"{ALL}&cols=code&cols=name"  # the staff list, every person, code and name shown
URL = "/reports/staff-list/selected/checklist/"
ANCHOR = "2026-12-01"
DISMISSED = 3  # a MACS emptype the listing counts as not working (LEGACY_NOT_WORKING): such a person has left
OFFBOARDING = ChecklistKind.OFFBOARDING.value


def _template(kind: str, *, default: bool, reasons: tuple[str, ...] = (), active: bool = True) -> ChecklistTemplate:
    """A template of `kind` with one task. A default is made by replacing the seeded one (one default per kind)."""
    if default:
        ChecklistTemplate.objects.filter(kind=kind, is_default=True).delete()
    template = ChecklistTemplate.objects.create(
        kind=kind, name=f"{kind} {default} {reasons}", is_default=default, reasons=list(reasons), active=active
    )
    ChecklistTemplateTask.objects.create(template=template, title="Даалгавар", manager=True, due_offset_days=0)
    return template


@pytest.fixture
def offboarding_ready() -> ChecklistTemplate:
    """One active default offboarding template: starting offboarding works for everyone."""
    return _template(OFFBOARDING, default=True)


@pytest.fixture
def people(actor: User, job_values: dict[str, Any]) -> dict[str, Employee]:
    """A, B and C work in Санхүү, D in Маркетинг."""
    marketing = macs_writes.save_department("Маркетинг")
    mongol = named(Nationality, "Монгол")
    return {
        "A": legacy(actor, job_values, nationality=mongol),
        "B": legacy(actor, job_values, nationality=mongol),
        "C": legacy(actor, job_values, nationality=mongol),
        "D": legacy(actor, job_values, nationality=mongol, department=marketing),
    }


def _started(employee: Employee) -> int:
    return Checklist.objects.filter(employee=employee).count()


