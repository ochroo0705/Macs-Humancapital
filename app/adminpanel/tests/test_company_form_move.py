"""The company settings form moved to employees/company_form.py. The Django admin imports the same names back, and its
fieldsets are built from the shared SECTIONS table, so the two cannot drift apart."""

import pytest
from accounts import modules
from employees import admin, company_form
from employees.company_form import ALL_FIELDS, SECTIONS, class_for_panel


def test_admin_reexports_the_moved_names():
    assert admin.CompanySettingsForm is company_form.CompanySettingsForm
    assert admin.MODULE_FIELDS is company_form.MODULE_FIELDS
    assert admin.approval_field_label is company_form.approval_field_label


def test_sections_match_admin_fieldsets():
    fieldsets = admin.CompanySettingsAdmin.fieldsets
    assert len(fieldsets) == len(SECTIONS)
    for section, (title, options) in zip(SECTIONS, fieldsets, strict=True):
        assert title == section.title
        expected = section.fields + ("letterhead_mock",) if section.key == "letterhead" else section.fields
        assert tuple(options["fields"]) == expected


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
