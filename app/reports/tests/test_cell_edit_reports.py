"""Inline edit from the data gaps and household income reports: the edit columns they offer (reports.cell_edit)."""


import pytest

from reports import household_income
from reports.types import Column

pytestmark = pytest.mark.django_db

PAGE = "/reports/data-gaps/"
HEADER_SUFFIX = " <span"  # a column header is drawn as «<label> <span …» (templates/reports/_table.html)


def _header(label: str) -> str:
    return f">{label}{HEADER_SUFFIX}"


def test_household_income_gender_column_is_editable() -> None:
    gender = next(c for c in household_income.REPORT.columns if c.key == "gender")
    assert isinstance(gender, Column)
    assert gender.edit == "gender"
    assert household_income.REPORT.person is not None
