from datetime import date

import pytest
from accounts import roles
from accounts.models import User
from django.contrib.auth.models import Group
from django.db import connection
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext
from employees.models import Employee
from macs.models import LeaveTypeRow

from leave.models import LeaveRequest, LeaveSettings
from leave.services import requests as request_service
from leave.services import requests_nav as nav

pytestmark = pytest.mark.django_db
TODAY = date(2026, 10, 30)
PASSWORD = "x-long-pass-123"  # noqa: S105
TOO_LONG = "а" * 201


def _user(name: str, *groups: Group) -> User:
    user = User.objects.create_user(name, password=PASSWORD)
    user.groups.add(*groups)
    return user


def _settings(**values: object) -> None:
    LeaveSettings.objects.update_or_create(pk=1, defaults=values)


@pytest.fixture
def approval(db: None) -> None:
    """Approval on, step 1 = the requester's line manager."""
    _settings(approval1_manager=True)


def _waiting(employee: Employee, leave_type: LeaveTypeRow, actor: User) -> LeaveRequest:
    return request_service.submit(employee, leave_type, date(2026, 11, 2), date(2026, 11, 3), "", actor, TODAY)


def test_plain_user_nav_adds_no_queue_work(
    actor: User, employee: Employee, sick: LeaveTypeRow, approval: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    plain = _user("plain", Group.objects.get_or_create(name=roles.EMPLOYEE)[0])

    def queue_must_not_run(*args: object, **kwargs: object) -> None:
        raise AssertionError("the queue was worked out for a user who can decide nothing")

    monkeypatch.setattr(nav, "waiting_for_cached", queue_must_not_run)
    _waiting(employee, sick, actor)  # waiting requests exist, but none is this user's

    def nav_queries(approval_on: bool) -> int:
        _settings(approval1_manager=approval_on)
        request = RequestFactory().get("/")
        request.user = plain
        with CaptureQueriesContext(connection) as ctx:
            nav.requests_nav({"request": request})
        return len(ctx.captured_queries)

    off = nav_queries(False)
    on = nav_queries(True)
    assert on - off <= 6


# --- Staff side (Task 6): the request form, check, withdraw. The employee is always the logged-in user's own record.


# No wrapping transaction (ensure_grants must open its own); serialized_rollback keeps the seeded roles.


