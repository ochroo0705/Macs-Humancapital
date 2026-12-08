"""Who may open the signed scan of an order (OQ-080): a hire or rehire order shows the salary, so it needs
macs.view_salary; other orders keep the visible-employee rule. The data scope still applies first (404)."""

from datetime import date

import pytest
from accounts.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from employees.models import Employee, HrOrder
from employees.services import orders
from employees.tests.test_views import login_as

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n%test\n"
NEUTRAL = "Зөвхөн цалингийн эрхтэй хэрэглэгч харна"  # shown instead of the scan field without the salary right


def scan_url(emp: Employee, order: HrOrder) -> str:
    return f"/employees/{emp.pk}/order/{order.pk}/file/"


def detail_url(emp: Employee, order: HrOrder) -> str:
    return f"/employees/{emp.pk}/order/{order.pk}/detail/"


def as_user(role: str, name: str) -> Client:
    client = Client()
    login_as(client, role, name)
    return client


def signed_hire(emp: Employee, actor: User) -> HrOrder:
    order = HrOrder.objects.get(employee=emp, is_hire=True)
    orders.register(order, number="15", date=date(2026, 1, 5), summary="", issued_by="", by=actor)
    order.refresh_from_db()
    orders.attach_signed_file(order, SimpleUploadedFile("scan.pdf", PDF, content_type="application/pdf"), by=actor)
    order.refresh_from_db()
    return order
