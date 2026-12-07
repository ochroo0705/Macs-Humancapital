"""The workspace gate asks for the role permission «Туслах ашиглах» (assistant.use_assistant)."""

import pytest
from accounts import roles
from accounts.models import User
from django.contrib.auth.models import Group, Permission
from django.core.cache import cache

from assistant import sqlanswer, ws_gate, ws_views


@pytest.fixture(autouse=True)
def _real_check_and_open_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real permission check (undoing conftest's stand-in); every other part of the gate is open."""
    monkeypatch.setattr(ws_gate, "_may_use", lambda user: user.has_perm(ws_gate.USE_PERMISSION))
    monkeypatch.setattr(sqlanswer, "_setting_enabled", lambda: True)
    monkeypatch.setattr(sqlanswer, "_database_ready", lambda: True)
    monkeypatch.setattr(ws_gate, "catalogue_views", lambda user: (object(),))
    cache.clear()


def _user(name: str, group: str) -> User:
    user = User.objects.create_user(name, password="x-long-pass-123")  # noqa: S106
    user.groups.add(Group.objects.get(name=group))
    return user


def test_permission_is_named_in_mongolian(db: None) -> None:
    perm = Permission.objects.get(codename="use_assistant", content_type__app_label="assistant")
    assert perm.name == "Туслах ашиглах"


@pytest.mark.parametrize("group", [roles.ADMIN, roles.HR, roles.ACCOUNTANT])
def test_roles_that_had_the_workspace_keep_it(db: None, group: str) -> None:
    assert ws_views.can_use_workspace(_user(f"ws_{group}", group)) is True


@pytest.mark.parametrize("group", [roles.EMPLOYEE, roles.AUDITOR])
def test_employee_and_auditor_do_not_have_it_by_default(db: None, group: str) -> None:
    assert ws_views.can_use_workspace(_user(f"ws_{group}", group)) is False


def test_ticking_the_permission_on_the_role_opens_it(db: None) -> None:
    user = _user("ws_employee_ticked", roles.EMPLOYEE)
    assert ws_views.can_use_workspace(user) is False
    Group.objects.get(name=roles.EMPLOYEE).permissions.add(
        Permission.objects.get(codename="use_assistant", content_type__app_label="assistant")
    )
    cache.clear()  # the answer is kept for a minute per user
    assert ws_views.can_use_workspace(User.objects.get(pk=user.pk)) is True

