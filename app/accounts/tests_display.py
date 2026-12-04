"""login_display_name and the Django admin user list show the linked employee's name, not the account's copy."""

import datetime

import pytest
from django.test import Client
from django.urls import reverse
from employees.models import ensure_ext
from leave.tests.conftest import make_employee

from accounts.display import linked_employee, login_display_name
from accounts.models import User

pytestmark = pytest.mark.django_db


def test_falls_back_to_account_name_without_employee() -> None:
    user = User.objects.create(username="plain", first_name="Сараа", last_name="Дорж")
    assert linked_employee(user) is None
    assert login_display_name(user) == "Дорж Сараа"


def test_admin_list_shows_employee_name() -> None:
    boss = User.objects.create_superuser("disp_admin", password="x-long-pass-123")  # noqa: S106
    login = User.objects.create(username="disp_login", first_name="Old", last_name="Name")
    employee = make_employee(boss, hired=datetime.date(2024, 3, 1))
    employee.given_name, employee.family_name = "Отгонбаяр", "Бямбын"
    employee.save(update_fields=["given_name", "family_name"])
    ext = ensure_ext(employee)
    ext.user = login
    ext.save(update_fields=["user"])
    assert login_display_name(User.objects.get(pk=login.pk)) == "Бямбын Отгонбаяр"

    client = Client()
    client.force_login(boss)
    response = client.get(reverse("admin:accounts_user_changelist"))
    assert response.status_code == 200
    page = response.content.decode()
    assert "Бямбын Отгонбаяр" in page
    assert "Old Name" not in page
