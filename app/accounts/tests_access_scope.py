"""AccessScope: per-user data scope row. Default is not limited; changes are written to the system log.

Design: docs/superpowers/specs/2026-10-29-data-scope-and-team-design.md §4.
"""

import re
from collections.abc import Iterator

import pytest

from accounts import audit_context
from accounts.models import AccessScope, SystemLogEntry, User

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clean_context() -> Iterator[None]:
    audit_context.clear_context()
    yield
    audit_context.clear_context()


@pytest.fixture
def actor() -> User:
    return User.objects.create_user("scope_actor", password="x-long-pass-123")  # noqa: S106


def test_defaults() -> None:
    user = User.objects.create_user("scope_defaults", password="x-long-pass-123")  # noqa: S106

    scope = AccessScope.objects.create(user=user)
    scope.refresh_from_db()

    assert scope.limited is False
    assert scope.branch_ids == []
    assert scope.department_ids == []
    assert scope.include_sub_departments is True
    assert scope.own_team is False


def test_user_without_row_has_no_access_scope() -> None:
    user = User.objects.create_user("scope_none", password="x-long-pass-123")  # noqa: S106

    assert hasattr(user, "access_scope") is False


def test_change_is_logged(actor: User) -> None:
    user = User.objects.create_user("scope_changed", password="x-long-pass-123")  # noqa: S106
    scope = AccessScope.objects.create(user=user)
    audit_context.set_context(actor, None)

    scope.limited = True
    scope.save()

    entries = list(SystemLogEntry.objects.filter(action="setting_changed").order_by("id"))
    assert len(entries) == 1
    assert entries[0].category == "settings"
    assert entries[0].actor == actor


def _checked_values(html: str, name: str) -> set[str]:
    """Values of the checkbox inputs called `name` that carry the checked attribute."""
    checked: set[str] = set()
    for tag in re.findall(r"<input\b[^>]*>", html):
        if f'name="{name}"' not in tag or not re.search(r"\bchecked\b", tag):
            continue
        value = re.search(r'value="([^"]*)"', tag)
        if value:
            checked.add(value.group(1))
    return checked


def _user_post(user: User, **scope: object) -> dict[str, object]:
    """User change form as a browser sends it: the basic fields plus the «Үзэх хүрээ» block.
    include_sub_departments is sent as «on» because the form shows it ticked by default."""
    data: dict[str, object] = {
        "username": user.username,
        "is_active": "on",
        "date_joined_0": "2026-01-01",
        "date_joined_1": "00:00:00",
        "access_scope-TOTAL_FORMS": "1",
        "access_scope-INITIAL_FORMS": "0",
        "access_scope-MIN_NUM_FORMS": "0",
        "access_scope-MAX_NUM_FORMS": "1",
        "access_scope-0-include_sub_departments": "on",
    }
    data.update({f"access_scope-0-{key}": value for key, value in scope.items()})
    return data
