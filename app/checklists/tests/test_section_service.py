"""`section_context` lives in `checklists.services.section`; the views module re-exports it."""

from datetime import date

import pytest
from accounts.models import User
from employees.models import Employee

from checklists import views as checklist_views
from checklists.models import ChecklistKind
from checklists.services import lifecycle
from checklists.services.section import section_context

pytestmark = pytest.mark.django_db

LAST_DAY = date(2026, 11, 30)


def test_views_module_imports_the_same_function(actor: User) -> None:
    assert checklist_views.section_context is section_context


def test_same_input_gives_the_same_dict_through_both_import_paths(actor: User, hired: Employee) -> None:
    lifecycle.start(hired, ChecklistKind.OFFBOARDING, reason=None, anchor_day=LAST_DAY, by=actor)
    via_service = section_context(actor, hired, LAST_DAY)
    via_views = checklist_views.section_context(actor, hired, LAST_DAY)
    assert via_service == via_views
    assert set(via_service) == {"checklist_visible", "checklist_panels"}
