"""Session flash helpers moved out of employees/views.py (services/session_flash.py)."""

from datetime import date

import pytest
from django.test import RequestFactory
from macs.models import Command

from employees.models import Employee, HrOrder
from employees.services import session_flash
from employees.services.session_flash import ONE_TIME_LOGIN_KEY, ORDER_WARNING_KEY, remember_warning

pytestmark = pytest.mark.django_db

DAY = date(2026, 3, 2)


def test_session_keys_have_fixed_values() -> None:
    assert ORDER_WARNING_KEY == "order_warning"
    assert ONE_TIME_LOGIN_KEY == "one_time_login"


def test_remember_warning_none_leaves_session_unchanged() -> None:
    request = RequestFactory().get("/")
    request.session = {}

    remember_warning(request, None)

    assert request.session == {}


def test_remember_warning_sets_key_on_macs_clash(hired: Employee) -> None:
    Command.objects.create(employee_id=hired.pk, number="А/99", date=DAY, order_type=1)
    request = RequestFactory().get("/")
    request.session = {}

    remember_warning(request, HrOrder(number="А/99", date=DAY))

    assert request.session[ORDER_WARNING_KEY] == "MACS-д 2026 онд ийм дугаартай тушаал байна."


def test_views_module_still_exposes_the_names() -> None:
    from employees import views

    assert views.ORDER_WARNING_KEY is session_flash.ORDER_WARNING_KEY
    assert views.ONE_TIME_LOGIN_KEY is session_flash.ONE_TIME_LOGIN_KEY
    assert views._remember_warning is session_flash.remember_warning
