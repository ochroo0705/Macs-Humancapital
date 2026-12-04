"""The back link of the Django employee page: «← Ажилтнууд» for who may open the staff list, else My page."""

from accounts.models import User
from django.test import Client

from employees.tests.conftest import link_login


def test_employee_without_the_staff_list_gets_a_link_to_my_page(db: None, hired) -> None:  # type: ignore[no-untyped-def]
    viewer = User.objects.create_user("back_link_plain", password="x-long-pass-123")  # noqa: S106
    link_login(hired, viewer)
    client = Client()
    client.force_login(viewer)
    page = client.get(f"/employees/{hired.pk}/").content.decode()
    assert "← Миний хуудас" in page
    assert "← Ажилтнууд" not in page
