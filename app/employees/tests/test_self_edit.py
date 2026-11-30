from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from accounts.models import User
from django.test import Client

from employees import access
from employees.admin import approval_field_label
from employees.models import CompanySettings, Employee
from employees.self_edit import APPROVAL_DEFAULT, ELIGIBLE, approval_fields, field_tier, kind_tier
from employees.services import history

from .conftest import hire_values, link_login


@pytest.mark.django_db
def test_approval_fields_default_is_approval_default() -> None:
    assert CompanySettings.get().self_edit_approval_fields == sorted(APPROVAL_DEFAULT)
    assert approval_fields() == APPROVAL_DEFAULT


def test_every_eligible_field_has_a_mongolian_label() -> None:
    # a raw field name as the label would show the admin "private_phone" instead of words
    for name in sorted(ELIGIBLE):
        assert approval_field_label(name) != name, name


def _settings_post(**extra: object) -> dict[str, object]:
    """The company settings admin form data: the fields it needs to be valid, plus the given approval choices."""
    data: dict[str, object] = {
        "soon_days": 30,
        "selfform_retention_days": 30,
        "selfform_default_hours": 72,
        "selfform_base_url": "",
        "selfform_notice": "",
        "letterhead_logo_place": "left",
        "letterhead_text_align": "left",
        "letterhead_logo_size": "medium",
    }
    data.update(extra)
    return data


@pytest.mark.django_db
def test_admin_saves_the_checked_fields_as_a_sorted_list(client: Client) -> None:
    client.force_login(User.objects.create_superuser("self_edit_admin", password="x-long-pass-123"))  # noqa: S106
    row = CompanySettings.get()
    response = client.post(
        f"/admin/employees/companysettings/{row.pk}/change/",
        _settings_post(self_edit_approval_fields=["register_no", "private_phone"]),
    )
    assert response.status_code == 302
    assert CompanySettings.objects.get(pk=1).self_edit_approval_fields == ["private_phone", "register_no"]


@pytest.mark.django_db
def test_admin_refuses_a_field_outside_eligible(client: Client) -> None:
    client.force_login(User.objects.create_superuser("self_edit_admin2", password="x-long-pass-123"))  # noqa: S106
    row = CompanySettings.get()
    before = list(row.self_edit_approval_fields)
    response = client.post(
        f"/admin/employees/companysettings/{row.pk}/change/",
        _settings_post(self_edit_approval_fields=["salary_amount"]),
    )
    assert response.status_code == 200
    assert CompanySettings.objects.get(pk=1).self_edit_approval_fields == before


@pytest.mark.django_db
def test_setting_is_intersected_with_eligible() -> None:
    row = CompanySettings.get()
    row.self_edit_approval_fields = ["private_phone", "salary_amount"]
    row.save()
    assert approval_fields() == {"private_phone"}


def test_field_tier_default() -> None:
    assert field_tier("private_phone", APPROVAL_DEFAULT) == "direct"
    assert field_tier("register_no", APPROVAL_DEFAULT) == "approval"
    assert field_tier("prior_service_years", APPROVAL_DEFAULT) == "never"
    assert field_tier("work_conditions", APPROVAL_DEFAULT) == "never"


def test_setting_moves_a_field() -> None:
    approval = APPROVAL_DEFAULT | {"private_phone"}
    assert field_tier("private_phone", approval) == "approval"
    # a name outside ELIGIBLE can never be moved into approval
    assert "award" not in ELIGIBLE
    assert field_tier("award", APPROVAL_DEFAULT | {"award"}) == "never"


def test_kind_tier() -> None:
    assert kind_tier("address") == "direct"
    assert kind_tier("gift") == "never"
    assert kind_tier("nonsense") == "never"


@pytest.fixture
def own_user(hired: Employee) -> User:
    user = User.objects.create_user("self_edit_own", password="x-long-pass-123")  # noqa: S106
    link_login(hired, user)
    return User.objects.get(pk=user.pk)


@pytest.fixture
def other_employee(actor: User, job_values: dict[str, Any]) -> Employee:
    return history.hire(
        hire_values("УБ99112234"),
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=Decimal("2500000"),
        by=actor,
        order_number="2",
        order_date=date(2026, 1, 5),
    )


@pytest.mark.django_db
def test_can_edit_own(hired: Employee, other_employee: Employee, own_user: User) -> None:
    assert access.can_edit_own(own_user, hired)
    assert not access.can_edit_own(own_user, other_employee)
    assert access.can_edit_own_kind(own_user, hired, "address")
    assert not access.can_edit_own_kind(own_user, hired, "award")

    own_user.is_active = False
    own_user.save(update_fields=["is_active"])
    inactive = User.objects.get(pk=own_user.pk)
    assert not access.can_edit_own(inactive, hired)
