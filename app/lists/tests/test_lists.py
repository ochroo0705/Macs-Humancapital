import pytest
from employees.services import macs_writes, records
from employees.services.macs_writes import ListEntryInUse
from macs.models import FiredReason, MaritalStatus


@pytest.mark.django_db
def test_entry_in_use_by_former_employee_cannot_be_removed(hired, actor) -> None:  # type: ignore[no-untyped-def]
    married = MaritalStatus.objects.create(name="Гэрлэсэн")
    records.update_employee(hired, {"marital_status": married}, actor)
    # The employee has left: status inactive, emptype 3 (the same flags macs_writes uses for a leaver).
    macs_writes.update_employee_columns(hired, {"status": "inactive", "emptype": 3, "contract_flag": "no"})
    hired.refresh_from_db()
    assert hired.status == "inactive"
    with pytest.raises(ListEntryInUse, match="1"):
        macs_writes.delete_list_entry(married)  # Review Focus 4
    assert MaritalStatus.objects.filter(pk=married.pk).exists()


@pytest.mark.django_db
def test_entry_in_employee_history_cannot_be_removed(hired, job_values) -> None:  # type: ignore[no-untyped-def]
    department = hired.department
    macs_writes.snapshot_history(hired)  # the history row keeps the department after the employee moves on
    macs_writes.update_employee_columns(hired, {"department": None})
    with pytest.raises(ListEntryInUse):
        macs_writes.delete_department(department)
    assert department.__class__.objects.filter(pk=department.pk).exists()


@pytest.mark.django_db
def test_fired_reason_used_only_by_history_row_cannot_be_removed(hired) -> None:  # type: ignore[no-untyped-def]
    from macs.models import EmployeeHistory

    reason = FiredReason.objects.create(name="Туршилтын шалтгаан")
    macs_writes.snapshot_history(hired)
    n = EmployeeHistory.objects.filter(employee_id_value=hired.pk).update(fired_reason_id_value=reason.pk)
    assert hired.fired_reason_id != reason.pk
    with pytest.raises(ListEntryInUse, match=str(n)):
        macs_writes.delete_list_entry(reason)
    assert FiredReason.objects.filter(pk=reason.pk).exists()


@pytest.mark.django_db
def test_unused_department_is_removed() -> None:
    department = macs_writes.save_department("Туршилт")
    macs_writes.delete_department(department)
    assert not department.__class__.objects.filter(pk=department.pk).exists()
