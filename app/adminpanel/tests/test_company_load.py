"""The load half of the company settings service: load_company. Rights come from the CompanySettings ModelAdmin; the
form and its sections come from employees.company_form."""

from typing import Any

import pytest
from accounts import modules
from accounts.models import User
from django.contrib.auth.models import Permission
from django.http import Http404
from employees.company_form import ELIGIBLE, SECTIONS, approval_field_label
from employees.models import CompanySettings

from adminpanel.company import NEW_TITLE, load_company
from adminpanel.rights import NOT_FOUND_MESSAGE

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _fresh_modules_cache() -> Any:
    """The modules state is cached per process; a switch made here must not leak into later tests."""
    modules.clear_cache()
    yield
    modules.clear_cache()


PASSWORD = "x-long-pass-123"  # noqa: S105


def _user(name: str, perms: tuple[str, ...] = (), superuser: bool = False, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=staff)
    for codename in perms:
        user.user_permissions.add(Permission.objects.get(content_type__app_label="employees", codename=codename))
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _fields(out: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {field["name"]: field for section in out["sections"] for field in section["fields"]}


def _walk_keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        keys = set(value)
        for item in value.values():
            keys |= _walk_keys(item)
        return keys
    if isinstance(value, list):
        keys: set[str] = set()
        for item in value:
            keys |= _walk_keys(item)
        return keys
    return set()


def test_sections_follow_company_form_sections() -> None:
    superuser = _user("company_load_super", superuser=True)
    out = load_company(superuser)
    assert [section["key"] for section in out["sections"]] == [section.key for section in SECTIONS]
    assert [section["title"] for section in out["sections"]] == [section.title or "" for section in SECTIONS]


def test_no_row_returns_defaults_and_creates_nothing() -> None:
    superuser = _user("company_load_new", superuser=True)
    assert CompanySettings.objects.count() == 0
    out = load_company(superuser)
    assert CompanySettings.objects.count() == 0
    assert out["is_new"] is True
    assert out["title"] == NEW_TITLE
    fields = _fields(out)
    for flag in (
        "order_hired",
        "order_department",
        "order_position",
        "order_fired",
        "order_pension",
        "order_type_changed",
    ):
        assert fields[flag]["value"] is True
    assert fields["soon_days"]["value"] == "30"
    assert fields["selfform_retention_days"]["value"] == "30"
    assert fields["selfform_default_hours"]["value"] == "72"


def test_number_fields_carry_min_max() -> None:
    superuser = _user("company_load_range", superuser=True)
    fields = _fields(load_company(superuser))
    assert (fields["soon_days"]["min"], fields["soon_days"]["max"]) == (1, 365)
    assert (fields["selfform_retention_days"]["min"], fields["selfform_retention_days"]["max"]) == (1, 3650)
    assert (fields["selfform_default_hours"]["min"], fields["selfform_default_hours"]["max"]) == (1, 8760)
    assert fields["soon_days"]["kind"] == "number"
    assert fields["name"]["min"] is None and fields["name"]["max"] is None


def test_modules_list_matches_state() -> None:
    superuser = _user("company_load_modules", superuser=True)
    modules.set_state({"recruitment": False})
    out = load_company(superuser)
    by_key = {module["key"]: module for module in out["modules"]}
    assert by_key["recruitment"]["on"] is False
    assert by_key["slots"]["on"] is True
    for declared in modules.MODULES:
        assert by_key[declared.key]["effects"] == list(declared.effects)
        assert by_key[declared.key]["label"] == declared.label
    modules_section = next(section for section in out["sections"] if section["key"] == "modules")
    assert modules_section["fields"] == []


def test_approval_choices_are_eligible_names_with_labels() -> None:
    superuser = _user("company_load_choices", superuser=True)
    field = _fields(load_company(superuser))["self_edit_approval_fields"]
    assert field["kind"] == "multichoice"
    assert [value for value, _label in field["choices"]] == sorted(ELIGIBLE)
    assert dict(field["choices"]) == {name: approval_field_label(name) for name in ELIGIBLE}


def test_view_only_user_gets_can_change_false() -> None:
    viewer = _user("company_load_viewer", perms=("view_companysettings",))
    out = load_company(viewer)
    assert out["can_change"] is False
    assert out["is_new"] is True
    editor = _user("company_load_editor", perms=("view_companysettings", "change_companysettings"))
    assert load_company(editor)["can_change"] is True


def test_user_without_view_right_404() -> None:
    stranger = _user("company_load_none")
    with pytest.raises(Http404) as raised:
        load_company(stranger)
    assert str(raised.value) == NOT_FOUND_MESSAGE


def test_has_logo_and_name_never_url() -> None:
    superuser = _user("company_load_logo", superuser=True)
    CompanySettings.objects.create(pk=1, name="Тест ХХК", letterhead_logo="letterhead/folder/logo_test.png")
    out = load_company(superuser)
    assert out["has_logo"] is True
    assert out["logo_name"] == "logo_test.png"
    assert "/" not in out["logo_name"]
    assert "url" not in _walk_keys(out)
    assert out["is_new"] is False
    assert out["title"] == "Тест ХХК"


def test_load_query_count_fixed(django_assert_max_num_queries: Any) -> None:
    superuser = _user("company_load_queries", superuser=True)
    CompanySettings.objects.create(pk=1, name="Тест ХХК")
    with django_assert_max_num_queries(6):
        load_company(superuser)
