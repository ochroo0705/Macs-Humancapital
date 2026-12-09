"""`section_context` lives in `checklists.services.section`: the employee page's checklist panels."""

from datetime import date

import pytest
from accounts.models import User
from employees.models import Employee

from checklists.models import ChecklistKind
from checklists.services import lifecycle
from checklists.services.section import section_context

pytestmark = pytest.mark.django_db

LAST_DAY = date(2026, 11, 30)


def test_section_context_has_the_panel_keys(actor: User, hired: Employee) -> None:
    lifecycle.start(hired, ChecklistKind.OFFBOARDING, reason=None, anchor_day=LAST_DAY, by=actor)
    assert set(section_context(actor, hired, LAST_DAY)) == {"checklist_visible", "checklist_panels"}
