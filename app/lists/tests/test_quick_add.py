import pytest
from employees.forms import EmployeeForm, HireJobForm


@pytest.mark.django_db
def test_addable_selects_carry_add_url_and_fixed_choices_do_not() -> None:
    form = HireJobForm()
    assert form["department"].field.widget.attrs["data-add-url"] == "/api/v1/lists/department/quick"
    assert form["position"].field.widget.attrs["data-add-url"] == "/api/v1/lists/position/quick"
    employee = EmployeeForm()
    assert employee["marital_status"].field.widget.attrs["data-add-url"] == "/api/v1/lists/marital_status/quick"
    assert "data-add-modal" in employee["clothing_size"].field.widget.attrs
    assert "data-add-url" not in employee["gender"].field.widget.attrs
    assert "data-add-url" not in employee["work_conditions"].field.widget.attrs
