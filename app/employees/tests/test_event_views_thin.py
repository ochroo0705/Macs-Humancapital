"""Pins the rendered date box of the event form, which the Django view writes after the event service builds the form:
the htmx attributes come first and the text-box flag last, as the view always rendered them."""

import re

import pytest

from employees.models import Employee

pytestmark = pytest.mark.django_db


def url(emp: Employee, type: str) -> str:
    return f"/employees/{emp.pk}/event/{type}/"


def effective_tag(body: str) -> str:
    return re.search(r'<input[^>]*name="effective"[^>]*>', body).group(0)
