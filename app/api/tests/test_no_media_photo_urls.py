"""No API payload carries a /media/ URL for an employee photo: the employee page, the reports cards batch and the
assistant's answer card. Photos are served by GET /api/v1/employees/{pk}/photo (see test_employee_photo.py).
"""

import json
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from accounts import roles
from accounts.models import User
from assistant import answer_card
from django.contrib.auth.models import Group
from django.test import Client
from employees.models import Employee
from employees.palette import PersonHit
from employees.services import history, macs_writes
from employees.tests.conftest import hire_values
from PIL import Image
from reports.registry import REPORTS
from reports.types import Column, Report

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
KEY = "no-media-photo-test"
NAME = Column(key="name", label="Нэр", value=lambda r: r.name, kind="text")


@pytest.fixture
def hr_user(db: None) -> User:
    user = User.objects.create_user("no_media_hr", password=PASSWORD)
    user.groups.add(Group.objects.get_or_create(name=roles.HR)[0])
    return user


@pytest.fixture
def hired_with_photo(hr_user: User, settings: Any, tmp_path: Any) -> Employee:
    settings.MEDIA_ROOT = str(tmp_path)
    job = {
        "position": macs_writes.save_position("Нягтлан"),
        "department": macs_writes.save_department("Санхүү"),
        "employee_type": "full_time",
        "status": "active",
        "contract_type": "open_ended",
    }
    employee = history.hire(
        hire_values(),
        {},
        start=date(2026, 1, 5),
        job=job,
        salary=Decimal("2500000"),
        by=hr_user,
        order_number="1",
        order_date=date(2026, 1, 5),
    )
    buffer = BytesIO()
    Image.new("RGB", (800, 600), "red").save(buffer, "JPEG")
    macs_writes.save_photo(employee, buffer.getvalue())
    return employee


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def test_employee_page_payload_has_no_media_url(hr_user: User, hired_with_photo: Employee) -> None:
    response = _client(hr_user).get(f"/api/v1/employees/{hired_with_photo.pk}")
    assert response.status_code == 200
    body = response.content.decode()
    assert "photo_url" in body and "/api/v1/employees/" in body
    assert "/media/" not in body


def test_reports_cards_payload_has_no_media_url(
    monkeypatch: pytest.MonkeyPatch, hr_user: User, hired_with_photo: Employee
) -> None:
    rows = [SimpleNamespace(name="Бат", employee=hired_with_photo)]
    report = Report(
        key=KEY,
        title="Тестийн найрлага",
        filters=(),
        columns=(NAME,),
        default_columns=("name",),
        rows=lambda user, filters: rows,
        saved_views=True,
        layouts=("cards",),
        group_options=(),
        photo=lambda row: row.employee,
    )
    monkeypatch.setitem(REPORTS, KEY, report)
    response = _client(hr_user).get(f"/api/v1/reports/{KEY}/cards", {"layout": "cards"})
    assert response.status_code == 200
    body = response.content.decode()
    assert "photo_url" in body and f"/api/v1/employees/{hired_with_photo.pk}/photo" in body
    assert "/media/" not in body


def test_assistant_answer_card_has_no_photo_field_and_no_media_url(hired_with_photo: Employee) -> None:
    """A structural guard: the card has no photo field today, so it cannot carry a photo URL. When a photo field is
    added, this fails and the new field must be checked for a /api/v1/employees/{pk}/photo URL, never /media."""
    hit = PersonHit(employee=hired_with_photo, left=False, position="Нягтлан", department="Санхүү")
    card = answer_card._card_person(hit, None)
    fields = asdict(card)
    assert not [name for name in fields if "photo" in name.lower()]
    assert "/media/" not in json.dumps(fields, ensure_ascii=False)


def test_no_module_builds_a_media_url_for_a_photo_or_logo() -> None:
    """The plan's grep test, as a source scan: no non-test module of the API-producing packages builds a /media URL,
    a MEDIA_URL path or a storage URL. Photos and the logo are served by /api, so such a line is a regression."""
    app_root = Path(__file__).resolve().parents[2]
    banned = ("/media/", "MEDIA_URL", "default_storage.url(")
    offenders: list[str] = []
    for folder in ("api", "employees", "reports", "assistant", "adminpanel", "welcome"):
        for path in (app_root / folder).rglob("*.py"):
            if "tests" in path.parts or path.name.startswith(("test_", "tests_")):
                continue
            text = path.read_text(encoding="utf-8")
            offenders.extend(f"{path.relative_to(app_root)}: {word}" for word in banned if word in text)
    assert offenders == []
