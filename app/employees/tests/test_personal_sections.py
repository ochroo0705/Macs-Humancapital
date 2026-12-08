"""Per-section save of the employee's personal tab (employees.sections)."""

import html
import re

import pytest
from django.contrib.auth.models import Permission
from django.test import Client
from macs.models import Employee

from .test_views import login_as

pytestmark = pytest.mark.django_db


def _loaded(page: str) -> str:
    found = re.search(r'name="loaded" value="([^"]*)"', page)
    assert found is not None
    return html.unescape(found.group(1))


def _url(employee: Employee, section: str = "identity") -> str:
    return f"/employees/{employee.pk}/section/{section}/"


def test_section_unknown_404(client: Client, hired: Employee) -> None:
    login_as(client, "HR")
    assert client.get(_url(hired, "nope")).status_code == 404


def _viewer(client: Client) -> None:
    """A user who may read the personal tab but not edit it: sections show plain text."""
    user = login_as(client, "Accountant", name="reader")
    user.user_permissions.add(Permission.objects.get(codename="view_personal", content_type__app_label="macs"))


def _read(client: Client, employee: Employee, section: str) -> str:
    return client.get(_url(employee, section)).content.decode()
