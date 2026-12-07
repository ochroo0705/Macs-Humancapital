"""The company settings form lives in employees/company_form.py: the section table and the form's fields agree."""

import pytest
from accounts import modules
from employees.company_form import ALL_FIELDS, SECTIONS, class_for_panel


def test_section_titles_and_keys_in_order():
    assert [section.key for section in SECTIONS] == [
        "main",
        "letterhead",
        "orders",
        "slots",
        "contracts",
        "sql",
        "reports",
        "own_info",
        "modules",
        "selfform",
    ]
    assert SECTIONS[0].title is None


@pytest.mark.django_db
def test_all_fields_cover_every_form_field():
    module_names = {f"module_{module.key}" for module in modules.MODULES}
    assert set(ALL_FIELDS) | module_names == set(class_for_panel()().fields)
