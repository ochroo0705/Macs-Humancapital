"""The owner's own personal-list rows (page_writes.add_row, edit_row, delete_row; spec own-info-edit, Task 5).

The owner may add, change and delete rows of a direct kind (employees.self_edit.DIRECT_KINDS) on their own record.
Any other kind (gift, award, ...) and any other employee's record stay HR's. HR's own rights are unchanged.
"""

from datetime import date

import pytest
from accounts.models import User
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from macs.models import CertificateRow, FamilyRelation, FamilyRow, PresentRow, PresentType, SpecEduType

from employees.models import ActivityEntry, Employee
from employees.services import history, page_writes
from employees.services import personal_writes as pw

from .conftest import hire_values, link_login

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner(hired: Employee) -> User:
    user = User.objects.create_user("own_rows_owner", password="x-long-pass-123")  # noqa: S106
    link_login(hired, user)
    return user


@pytest.fixture
def hr() -> User:
    user = User.objects.create_user("own_rows_hr", password="x-long-pass-123")  # noqa: S106
    user.groups.add(Group.objects.get(name="HR"))
    return user


@pytest.fixture
def cert_type(db: None) -> int:
    return SpecEduType.objects.create(name="Инженер").pk


@pytest.fixture
def relation(db: None) -> int:
    return FamilyRelation.objects.create(name="Хүү", fm_type="son").pk


@pytest.fixture
def present_type(db: None) -> int:
    return PresentType.objects.create(name="Мөнгө").pk


@pytest.fixture
def other(actor: User, job_values: dict) -> Employee:
    """A second employee, not linked to the owner's login."""
    return history.hire(
        hire_values("УБ99112299"),
        {},
        start=date(2026, 1, 5),
        job=dict(job_values),
        salary=None,
        by=actor,
        order_number="2",
        order_date=date(2026, 1, 5),
    )


def _certificate(cert_type: int) -> dict[str, str]:
    return {"cert_type": str(cert_type), "org_edu": "ШУТИС", "certify_year": "2020", "certify_number": "C-1"}


def _family(relation: int) -> dict[str, str]:
    return {"relation": str(relation), "given_name": "Болд", "surname": "Бат", "job": "Багш"}


def _gift(present_type: int) -> dict[str, str]:
    return {
        "present_type": str(present_type),
        "pdate": "2025-03-08",
        "given_year": "2025",
        "childqty": "1",
        "child_age": "3",
        "price": "50000",
        "given": "on",
    }


def _post_for(kind: str, employee: Employee, key: int, **changes: str) -> dict[str, str]:
    """The values a pop-up posts back: every field and loaded_* value the edit form of this row showed, with changes."""
    form = page_writes.row_form(kind, employee, key, {})
    values = {name: "" if value is None else str(value) for name, value in form.initial.items()}
    values.update(changes)
    return values


def _cert_key(employee: Employee) -> int:
    return CertificateRow.objects.get(employee=employee).pk


def test_owner_adds_a_certificate_row_on_their_own_record(hired: Employee, owner: User, cert_type: int) -> None:
    result = page_writes.add_row(owner, hired, "certificate", _certificate(cert_type))
    assert result.ok is True
    row = CertificateRow.objects.get(employee=hired)
    assert row.org_edu == "ШУТИС"
    assert ActivityEntry.objects.filter(employee=hired, by=owner).exists()


def test_owner_edits_own_certificate_row(hired: Employee, owner: User, cert_type: int) -> None:
    page_writes.add_row(owner, hired, "certificate", _certificate(cert_type))
    key = _cert_key(hired)
    values = _post_for("certificate", hired, key, org_edu="МУИС")
    result = page_writes.edit_row(owner, hired, "certificate", key, values)
    assert result.ok is True
    assert CertificateRow.objects.get(pk=key).org_edu == "МУИС"
    assert ActivityEntry.objects.filter(
        employee=hired, by=owner, message__startswith=f"{pw.TITLES['certificate']}: засварласан"
    ).exists()


def test_owner_deletes_own_certificate_row(hired: Employee, owner: User, cert_type: int) -> None:
    page_writes.add_row(owner, hired, "certificate", _certificate(cert_type))
    key = _cert_key(hired)
    result = page_writes.delete_row(owner, hired, "certificate", key, _post_for("certificate", hired, key))
    assert result.ok is True
    assert not CertificateRow.objects.filter(pk=key).exists()
    assert ActivityEntry.objects.filter(
        employee=hired, by=owner, message__startswith=f"{pw.TITLES['certificate']}: устгасан"
    ).exists()


def test_owner_edits_own_family_row(hired: Employee, owner: User, relation: int) -> None:
    page_writes.add_row(owner, hired, "family", _family(relation))
    key = FamilyRow.objects.get(employee=hired).pk
    values = _post_for("family", hired, key, given_name="Ганаа")
    result = page_writes.edit_row(owner, hired, "family", key, values)
    assert result.ok is True
    assert FamilyRow.objects.get(pk=key).given_name == "Ганаа"
    assert ActivityEntry.objects.filter(employee=hired, by=owner).exists()


def test_owner_deletes_own_family_row(hired: Employee, owner: User, relation: int) -> None:
    page_writes.add_row(owner, hired, "family", _family(relation))
    key = FamilyRow.objects.get(employee=hired).pk
    result = page_writes.delete_row(owner, hired, "family", key, _post_for("family", hired, key))
    assert result.ok is True
    assert not FamilyRow.objects.filter(pk=key).exists()
    assert ActivityEntry.objects.filter(employee=hired, by=owner).exists()


def test_owner_adding_a_gift_is_permission_denied(hired: Employee, owner: User, present_type: int) -> None:
    with pytest.raises(PermissionDenied):
        page_writes.add_row(owner, hired, "gift", _gift(present_type))


def test_owner_editing_a_row_of_another_employee_is_permission_denied(other: Employee, owner: User) -> None:
    with pytest.raises(PermissionDenied):
        page_writes.edit_row(owner, other, "certificate", 1, {})


def test_owner_deleting_a_row_of_another_employee_is_permission_denied(other: Employee, owner: User) -> None:
    with pytest.raises(PermissionDenied):
        page_writes.delete_row(owner, other, "certificate", 1, {})


def test_owner_adding_a_row_to_another_employee_is_permission_denied(
    other: Employee, owner: User, cert_type: int
) -> None:
    with pytest.raises(PermissionDenied):
        page_writes.add_row(owner, other, "certificate", _certificate(cert_type))


def test_owner_edit_with_another_employees_row_key_is_refused(
    hired: Employee, other: Employee, owner: User, hr: User, cert_type: int
) -> None:
    page_writes.add_row(hr, other, "certificate", _certificate(cert_type))
    other_key = _cert_key(other)
    values = _post_for("certificate", other, other_key, org_edu="ХАКЕР")
    result = page_writes.edit_row(owner, hired, "certificate", other_key, values)
    assert result.ok is False
    assert result.form_errors == [pw.STALE]
    row = CertificateRow.objects.get(pk=other_key)
    assert row.employee_id == other.pk
    assert row.org_edu == "ШУТИС"


def test_owner_delete_with_another_employees_row_key_is_refused(
    hired: Employee, other: Employee, owner: User, hr: User, cert_type: int
) -> None:
    page_writes.add_row(hr, other, "certificate", _certificate(cert_type))
    other_key = _cert_key(other)
    values = _post_for("certificate", other, other_key)
    result = page_writes.delete_row(owner, hired, "certificate", other_key, values)
    assert result.ok is False
    assert result.form_errors == [pw.STALE]
    assert CertificateRow.objects.filter(pk=other_key, employee=other).exists()


def test_hr_adds_a_gift_row(hired: Employee, hr: User, present_type: int) -> None:
    result = page_writes.add_row(hr, hired, "gift", _gift(present_type))
    assert result.ok is True
    assert PresentRow.objects.filter(employee=hired).count() == 1


def test_hr_edits_a_certificate_row(hired: Employee, hr: User, cert_type: int) -> None:
    page_writes.add_row(hr, hired, "certificate", _certificate(cert_type))
    key = _cert_key(hired)
    result = page_writes.edit_row(hr, hired, "certificate", key, _post_for("certificate", hired, key, org_edu="МУИС"))
    assert result.ok is True
    assert CertificateRow.objects.get(pk=key).org_edu == "МУИС"


def test_hr_deletes_a_certificate_row(hired: Employee, hr: User, cert_type: int) -> None:
    page_writes.add_row(hr, hired, "certificate", _certificate(cert_type))
    key = _cert_key(hired)
    result = page_writes.delete_row(hr, hired, "certificate", key, _post_for("certificate", hired, key))
    assert result.ok is True
    assert not CertificateRow.objects.filter(pk=key).exists()


def test_user_with_no_employee_link_is_refused(hired: Employee, cert_type: int) -> None:
    stranger = User.objects.create_user("own_rows_stranger", password="x-long-pass-123")  # noqa: S106
    with pytest.raises(PermissionDenied):
        page_writes.add_row(stranger, hired, "certificate", _certificate(cert_type))
