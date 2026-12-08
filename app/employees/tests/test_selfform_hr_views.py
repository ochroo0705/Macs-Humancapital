"""The HR screens of the employee self-form: the list, the create form, the link page, revoke and extend."""

from typing import Any

import pytest
from accounts.models import AccessScope, User
from accounts.nav import top_nav
from django.contrib.auth.models import Group
from django.test import Client, RequestFactory
from macs.models import Branch

from employees.models import SelfFormInvitation, SelfFormStatus
from employees.selfform.service import create_invitation, submit, visible_invitations

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
LIST_URL = "/employees/self-forms/"
NEW_URL = "/employees/self-forms/new/"
NO_REQUESTS: dict[str, Any] = {"show": False, "count": 0}


def _login(client: Client, role: str, name: str) -> User:
    user = User.objects.create_user(name, password=PASSWORD)  # noqa: S106
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)
    return user


def _user_in(role: str, name: str, *, limit: list[int] | None = None) -> User:
    user = User.objects.create_user(name, password=PASSWORD)  # noqa: S106
    user.groups.add(Group.objects.get(name=role))
    if limit is not None:
        AccessScope.objects.create(user=user, limited=True, branch_ids=limit)
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _invitation_for_user(user: User, label: str = "Бат Бат", branch: Branch | None = None) -> SelfFormInvitation:
    return create_invitation(label=label, branch=branch, hours=24, by=user)


def _employees_nav(user: User) -> dict[str, int]:
    """The items of the staff menu with their badge counts, as the top bar shows them."""
    request = RequestFactory().get(LIST_URL)
    request.user = user
    groups = {g.key: g for g in top_nav(request, False, NO_REQUESTS)}
    return {item.label: item.badge for item in groups["employees"].items}


def test_waiting_count_in_nav_for_hr_only() -> None:
    hr = _user_in("HR", "hr_nav")
    submitted = _invitation_for_user(hr)
    submitted.status = SelfFormStatus.SUBMITTED
    submitted.save(update_fields=["status"])
    assert _employees_nav(hr)["Өөрөө бөглөх анкет"] == 1
    accountant = _user_in("Accountant", "acc_nav")
    assert "Өөрөө бөглөх анкет" not in _employees_nav(accountant)


def test_list_query_leaves_answers_and_photo_out() -> None:
    hr = _user_in("HR", "hr_defer")
    _invitation_for_user(hr)
    row = visible_invitations(hr).first()
    assert row is not None
    assert {"answers", "photo_b64"} <= row.get_deferred_fields()


def _submitted_form(user: User, label: str = "Сараа") -> SelfFormInvitation:
    inv = _invitation_for_user(user, label=label)
    answers = {
        "person": {
            "family_name": "Батын",
            "given_name": "Сараа",
            "register_no": "УБ99112233",
            "birth_date": "1999-11-22",
            "gender": "F",
            "work_phone": "99112233",
        },
        "education": [],
        "family": [],
        "contact": {},
    }
    submit(inv, answers, photo_b64="", agreed_correct=True, consent=True)
    return inv


