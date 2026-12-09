"""Saved view rules: who sees a view, the one default view per report, and the bare address that opens it."""

from typing import Any

import pytest

from reports.forms import SavedViewForm
from reports.models import SavedView

pytestmark = pytest.mark.django_db

PAGE = "/reports/staff-list/"
NEW = "/reports/staff-list/views/new/"
COLS = "cols=code&cols=email"


def _defaults() -> list[str]:
    return list(SavedView.objects.filter(report="staff-list", is_default=True).values_list("name", flat=True))


def test_form_rejects_an_unknown_visibility() -> None:
    form = SavedViewForm({"name": "Жишээ", "visibility": "secret", "query": ""})
    assert not form.is_valid() and "visibility" in form.errors


def _option(page: Any, name: str) -> Any:
    return next(o for o in page.context["saved_options"] if o.name == name)


