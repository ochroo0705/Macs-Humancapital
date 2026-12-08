"""The Work tab's one list: each change row carries its order (number, state), a click opens the order pop-up, a
cancelled change stays as a struck-through row, and the pop-up cancels the change with its order."""

import pytest
from django.test import Client

from employees.models import Employee, HrOrder

from .test_order_cancel import hr, promoted  # noqa: F401  (hr is a fixture)

pytestmark = pytest.mark.django_db


def page(hr: Client, emp: Employee) -> str:  # noqa: F811
    return hr.get(f"/employees/{emp.pk}/").content.decode()


def detail(emp: Employee, order: HrOrder) -> str:
    return f"/employees/{emp.pk}/order/{order.pk}/detail/"
