import html
import re
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from accounts.models import User
from django.contrib.auth.models import Group
from django.test import Client
from macs.models import (
    ClothesSize,
    Country,
    ElectedPosition,
    EmployeePhoto,
    HousingCondition,
    Shift,
    SocialOrigin,
)

from employees.forms import EmployeeForm
from employees.models import Department, Employee
from employees.services import history, macs_writes, records
from employees.tests.helpers import next_order_number

from .conftest import hire_values, named, set_ext

pytestmark = pytest.mark.django_db


def login_as(client: Client, role: str, name: str = "viewer") -> User:
    user = User.objects.create_user(name, password="x-long-pass-123")  # noqa: S106
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)
    return user


def _open_section(client: Client, employee: Employee, section: str) -> str:
    """The hidden `loaded` a section form posts when opened for editing."""
    page = client.get(f"/employees/{employee.pk}/section/{section}/").content.decode()
    found = re.search(r'name="loaded" value="([^"]*)"', page)
    assert found is not None
    return html.unescape(found.group(1))


def _hr_edits_personal(hired: Employee, actor: User) -> None:
    from employees.services.records import update_employee

    update_employee(hired, {"register_no": "УБ11223344", "prior_service_months": 3}, by=actor)


def test_add_note_rejects_blank(hired: Employee, actor: User) -> None:
    from employees.services.records import add_note

    with pytest.raises(ValueError):
        add_note(hired, text="   ", by=actor)


def save_payload(employee: Employee, **extra: str) -> dict[str, str]:
    """What the page's form posts: every field of the employee as it is now, then the overrides."""
    form = EmployeeForm(employee=employee)
    data = {name: form[name].value() for name in form.fields if name != "photo" and form[name].value() is not None}
    data = {k: (v.isoformat() if isinstance(v, date) else str(v)) for k, v in data.items()}
    data.update(extra)
    return {k: v for k, v in data.items() if v != "False"}


def _other_employee(actor: User, job_values: dict[str, Any]) -> Employee:
    return history.hire(
        hire_values("УБ00000002"),
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=Decimal("1"),
        by=actor,
        order_number=next_order_number(),
    )


def test_salary_correction_rejects_other_employees_record(
    client: Client, hired: Employee, actor: User, job_values: dict[str, Any]
) -> None:
    other = _other_employee(actor, job_values)
    record = other.salary_records.get()
    login_as(client, "Accountant")
    url = f"/employees/{hired.pk}/salary/{record.pk}/correct/"
    assert client.post(url, {"amount": "9", "reason": "x"}).status_code == 404
    record.refresh_from_db()
    assert record.base_salary == Decimal("1.00")


def add_payload(job_values: dict[str, Any], **extra: str) -> dict[str, str]:
    data = {
        "family_name": "Доржийн", "given_name": "Болд", "register_no": "ук 88010122", "birth_date": "1988-01-01",
        "gender": "M", "work_phone": "99001122", "first_hire_date": "2026-02-01",
        "citizenship": str(named(Country, "Монгол").pk),
        "prior_service_years": "3", "prior_service_months": "0", "work_conditions": "1",
        "start": "2026-02-01", "position": str(job_values["position"].pk),
        "department": str(job_values["department"].pk),
        "employee_type": "full_time", "status": "active", "contract_type": "open_ended",
        "order-number": next_order_number(),
    }  # fmt: skip
    data.update(extra)
    return data


def _png() -> bytes:
    from io import BytesIO

    from PIL import Image

    buffer = BytesIO()
    Image.new("RGB", (4, 4), "red").save(buffer, "PNG")
    return buffer.getvalue()


PNG = _png()


def test_clearing_photo_stores_empty_not_false(hired: Employee, actor: User, settings: Any, tmp_path: Any) -> None:
    settings.MEDIA_ROOT = tmp_path
    macs_writes.save_photo(hired, PNG)
    records.set_photo(hired, None, by=actor)
    assert not EmployeePhoto.objects.filter(employee=hired).exists()
    entry = hired.activity.filter(kind="changed").latest("pk")
    assert entry.message == "Зураг устгасан"


def test_other_fields_activity_split(hired: Employee, actor: User) -> None:
    from employees.models import ActivityEntry

    records.update_employee(
        hired,
        {"blood_type": "A", "shoe_size": named(ClothesSize, "42"), "work_schedule": named(Shift, "8-17")},
        by=actor,
    )
    personal = ActivityEntry.objects.get(employee=hired, personal=True, message="Хувийн мэдээлэл өөрчилсөн")
    work = ActivityEntry.objects.get(employee=hired, personal=False, message="Мэдээлэл өөрчилсөн")
    assert [c["field"] for c in personal.changes] == ["Цусны бүлэг", "Гутлын хэмжээ"]
    assert [c["field"] for c in work.changes] == ["Ажлын цагийн хуваарь"]


def _set_other_fields(hired: Employee, actor: User) -> None:
    from macs.models import PresentType, TalentKind

    from employees.services import personal_writes

    hired.blood_type = "A"
    set_ext(hired, blood_rh="+")
    hired.social_origin = named(SocialOrigin, "Ядуу")
    hired.housing_condition = named(HousingCondition, "Хашаатай байшин")
    hired.shoe_size = named(ClothesSize, "42")
    hired.elected_position = named(ElectedPosition, "Хорооны гишүүн")
    hired.save()
    talent = {"talent_ident": named(TalentKind, "Хөгжим").pk, "trained_year": 2010, "description": None}
    personal_writes.add("talent", hired, talent, {}, by=actor)
    gift = {
        "present_type_id": named(PresentType, "Шинэ жил").pk,
        "pdate": date(2026, 1, 1),
        "given_year": 2026,
        "childqty": 1,
        "child_age": 3,
        "price": 100000,
        "given": 1,
    }
    personal_writes.add("gift", hired, gift, {}, by=actor)


def _second_department_employee(hired: Employee, actor: User) -> Employee:
    fields = ("position", "employee_type", "contract_type")
    job = {
        **{f: getattr(hired.job_records.get(), f) for f in fields},
        "department": Department.objects.create(name="Борлуулалт"),
        "status": "active",
    }
    return history.hire(
        hire_values("УБ00000003"),
        {},
        start=date(2025, 1, 1),
        job=job,
        salary=None,
        by=actor,
        order_number=next_order_number(),
    )


def test_contract_form_rejects_a_contract_number_over_ten_characters() -> None:
    from employees.forms import EventForm

    form = EventForm("contract", data={"effective": "2026-11-01", "contract_no": "DEMO-2029-01", "reason": ""})
    assert not form.is_valid()
    assert "contract_no" in form.errors
