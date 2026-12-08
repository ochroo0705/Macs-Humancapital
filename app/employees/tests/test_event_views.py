from datetime import timedelta

import pytest
from accounts.models import User
from django.test import Client
from django.utils import timezone

from employees.forms import EventForm
from employees.models import Employee, Event, Position

from .helpers import record_signed
from .test_views import login_as

pytestmark = pytest.mark.django_db


def url(emp: Employee, type: str) -> str:
    return f"/employees/{emp.pk}/event/{type}/"


def tomorrow_plus() -> str:
    return (timezone.localdate() + timedelta(days=30)).isoformat()


def promote_data(emp: Employee, **extra: object) -> dict[str, object]:
    job = emp.job_records.get()
    new = Position.objects.create(name="Ахлах нягтлан")
    return {
        "effective": tomorrow_plus(),
        "position": new.pk,
        "department": job.department_id,
        "manager": "",
        "reason": "",
        "note": "",
        **extra,
    }


def schedule(emp: Employee, actor: User, **kw: object) -> Event:
    new = Position.objects.create(name="Ахлах")
    args: dict[str, object] = {"changes": {"position": new}, "salary": None, "reason": "", "note": "", "by": actor}
    args.update(kw)
    return record_signed(
        emp,
        type="promotion",
        effective=timezone.localdate() + timedelta(days=30),
        **args,
    )


def test_unknown_type_404(client: Client, hired: Employee) -> None:
    login_as(client, "HR")
    assert client.get(url(hired, "bogus")).status_code == 404


def test_hr_salary_param_ignored_and_error_page_has_no_salary(client: Client, hired: Employee) -> None:
    login_as(client, "HR")
    data = promote_data(hired, position=hired.job_records.get().position_id, salary="9000000")
    body = client.post(url(hired, "promotion"), data).content.decode()
    assert 'name="salary"' not in body and "9000000" not in body
    assert hired.salary_records.count() == 1


def test_emptype_hint_matches_what_an_empty_choice_does() -> None:
    """A contract keeps the stored type when left empty; a rehire takes its type from the contract type."""
    base = "Ажилтны төрөл: үндсэн, гэрээт (хугацаатай) эсвэл туршилтын."
    assert EventForm("contract").fields["emptype"].help_text == base + " Хоосон үлдээвэл одоогийн төрөл хэвээр үлдэнэ."
    rehire = EventForm("rehire").fields["emptype"].help_text
    assert rehire == base + " Хоосон үлдээвэл гэрээний төрлөөс хамаарч тогтоно."
