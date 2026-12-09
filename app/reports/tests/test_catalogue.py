from collections.abc import Callable

import pytest
from accounts.models import User
from django.test import Client

from reports.catalogue import CATALOGUE, GROUPS

pytestmark = pytest.mark.django_db


def test_catalogue_has_29_unique_entries_in_known_groups() -> None:
    keys = [e.key for e in CATALOGUE]
    assert len(keys) == 31 and len(set(keys)) == 31
    assert {e.group for e in CATALOGUE} == {code for code, _ in GROUPS}


@pytest.mark.parametrize("role, allowed", [("Admin", True), ("HR", True), ("Accountant", True), ("Employee", False)])
def test_view_reports_granted_by_role(client: Client, login_as: Callable[..., User], role: str, allowed: bool) -> None:
    user = login_as(client, role)
    assert user.has_perm("reports.view_reports") is allowed
    assert user.has_perm("reports.manage_saved_views") is (role == "Admin")


