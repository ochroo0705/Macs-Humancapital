import pytest
from accounts.models import User
from django.urls import reverse

from employees.models import ActivityEntry, Employee, SetupItem
from employees.services import setup

from .conftest import set_account


def url(e: Employee, key: str) -> str:
    return reverse("employees:setup_toggle", args=[e.pk, key])


def test_hire_sets_setup_required(hired: Employee) -> None:
    assert hired.ext.setup_required is True


def test_toggle_creates_deletes_and_logs(hired: Employee, actor: User) -> None:
    setup.toggle(hired, "contract", actor)
    assert SetupItem.objects.filter(employee=hired, key="contract").exists()
    setup.toggle(hired, "contract", actor)
    assert not SetupItem.objects.filter(employee=hired).exists()
    messages = list(ActivityEntry.objects.filter(employee=hired).values_list("message", flat=True))
    assert "Бүрдүүлэлт: Гэрээ байгуулсан — хийсэн" in messages
    assert "Бүрдүүлэлт: Гэрээ байгуулсан — болиулсан" in messages


def test_auto_items_reflect_data_and_cannot_toggle(hired: Employee, actor: User) -> None:
    admin = User.objects.create_superuser("root", password="x-long-pass-123")  # noqa: S106
    done = {i.key: i.done for i in setup.status(hired, admin)}
    assert "login" not in done and not done["bank"]  # login is no longer a checklist item
    set_account(hired, "123")  # the account number alone ticks the bank item
    done = {i.key: i.done for i in setup.status(hired, admin)}
    assert done["bank"]
    for key in ("login", "bank", "nope"):
        with pytest.raises(ValueError):
            setup.toggle(hired, key, actor)


def test_bank_hidden_without_view_salary(hired: Employee) -> None:
    hr = User.objects.create_user("hr1", password="x-long-pass-123")  # noqa: S106
    from django.contrib.auth.models import Group

    hr.groups.add(Group.objects.get(name="HR"))
    assert "bank" not in [i.key for i in setup.status(hired, hr)]


def _done_except_bank(hired: Employee, actor: User) -> None:
    for key in ("contract", "id_copy", "equipment"):
        setup.toggle(hired, key, actor)


