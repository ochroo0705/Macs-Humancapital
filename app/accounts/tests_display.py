"""login_display_name and the Django admin user list show the linked employee's name, not the account's copy."""


import pytest

from accounts.display import linked_employee, login_display_name
from accounts.models import User

pytestmark = pytest.mark.django_db


def test_falls_back_to_account_name_without_employee() -> None:
    user = User.objects.create(username="plain", first_name="Сараа", last_name="Дорж")
    assert linked_employee(user) is None
    assert login_display_name(user) == "Дорж Сараа"
