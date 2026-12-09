"""The MCP token issue under /api/v1/admin-mcp: GET /tokens/form (the user choices) and POST /tokens (issue one token).
The rules come from adminpanel.mcp and hr_mcp; these tests pin the rights (401, 403 "forbidden" for a non-staff user,
404 for a user who may not view the MCP screens), the raw token answered once with no-store, and that the token never
reaches the Django admin call log."""

import json
from typing import Any

import pytest
from accounts import roles
from accounts.models import User
from adminpanel.models import AdminAction
from django.contrib.auth.models import Group, Permission
from django.test import Client
from hr_mcp.models import McpToken

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
MCP = "/api/v1/admin-mcp"
NOT_LOGGED_IN = {"field_errors": {}, "form_errors": ["Нэвтрэх шаардлагатай."], "code": "not_authenticated"}
FORBIDDEN = {"field_errors": {}, "form_errors": ["Хандах эрх байхгүй."], "code": "forbidden"}
NOT_FOUND = {"field_errors": {}, "form_errors": ["Хуудас олдсонгүй"]}


def _user(name: str, group: str | None = None, staff: bool = True, superuser: bool = False) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_staff=staff, is_superuser=superuser)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _post(client: Client, path: str, body: dict[str, Any]) -> Any:
    return client.post(path, data=json.dumps(body), content_type="application/json")


@pytest.fixture(autouse=True)
def _plan_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """The plan check asks the AI proxy; these tests run with the plan on. The plan tests below set it themselves."""
    monkeypatch.setattr("api.admin_mcp.ai_connection_in_plan", lambda: True)


@pytest.fixture
def superuser() -> User:
    return _user("mcp_api_super", superuser=True)


def test_form_requires_login_401() -> None:
    response = Client().get(f"{MCP}/tokens/form")
    assert response.status_code == 401
    assert response.json() == NOT_LOGGED_IN


def test_non_staff_403_on_every_route() -> None:
    outsider = _user("mcp_api_outsider", superuser=True, staff=False)
    client = _client(outsider)
    assert client.get(f"{MCP}/tokens/form").json() == FORBIDDEN
    response = _post(client, f"{MCP}/tokens", {"user_id": outsider.pk, "name": "x"})
    assert response.status_code == 403
    assert response.json() == FORBIDDEN


def test_plain_staff_404_on_every_route() -> None:
    plain_staff = _user("mcp_api_plain")
    client = _client(plain_staff)
    assert client.get(f"{MCP}/tokens/form").json() == NOT_FOUND
    response = _post(client, f"{MCP}/tokens", {"user_id": plain_staff.pk, "name": "x"})
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_form_lists_active_users_for_superuser(superuser: User) -> None:
    response = _client(superuser).get(f"{MCP}/tokens/form")
    assert response.status_code == 200
    body = response.json()
    assert body["can_add"] is True
    assert str(superuser.pk) in {choice["value"] for choice in body["users"]}


def test_issue_token_response_is_no_store(superuser: User) -> None:
    owner = _user("mcp_api_owner", roles.HR)
    response = _post(_client(superuser), f"{MCP}/tokens", {"user_id": owner.pk, "name": "Тест токен"})
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    body = response.json()
    assert body["ok"] is True
    assert body["token"]
    assert body["prefix"] == body["token"][:8]
    row = McpToken.objects.get(pk=body["id"])
    assert row.user_id == owner.pk
    log = AdminAction.objects.filter(user_id=superuser.pk, object_id=str(row.pk)).get()
    assert body["token"] not in log.object_repr
    assert body["token"] not in log.change_message


def test_refused_issue_answers_ok_false_and_writes_nothing(superuser: User) -> None:
    response = _post(_client(superuser), f"{MCP}/tokens", {"user_id": 999999, "name": ""})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["token"] is None
    assert McpToken.objects.count() == 0


def test_non_superuser_with_mcp_perms_issue_404_and_no_token_written() -> None:
    """McpTokenAdmin's view and add rights are superuser-only (hr_mcp/admin.py), so the Django permissions alone do
    not open the MCP screens: the issue is hidden (404) and nothing is written. A view-only user gets the same 404."""
    holder = _user("mcp_api_holder")
    for codename in ("view_mcptoken", "add_mcptoken"):
        holder.user_permissions.add(Permission.objects.get(content_type__app_label="hr_mcp", codename=codename))
    holder = User.objects.get(pk=holder.pk)  # fresh permission cache
    response = _post(_client(holder), f"{MCP}/tokens", {"user_id": holder.pk, "name": "Тест токен"})
    assert response.status_code == 404
    assert response.json() == NOT_FOUND
    assert McpToken.objects.count() == 0


# ---- the AI plan: GET /plan, and the issue refused when the plan does not include the MCP connection -----------------

NOT_IN_PLAN = {
    "field_errors": {},
    "form_errors": ["Таны багцад AI холболт багтаагүй."],
    "code": "not_in_plan",
}
ROUTE_PLAN = "api.admin_mcp.ai_connection_in_plan"


def _in_plan(monkeypatch: pytest.MonkeyPatch, answer: bool) -> None:
    monkeypatch.setattr(ROUTE_PLAN, lambda: answer)


def test_plan_requires_login_401() -> None:
    response = Client().get(f"{MCP}/plan")
    assert response.status_code == 401
    assert response.json() == NOT_LOGGED_IN


def test_plan_non_staff_403_and_plain_staff_404(monkeypatch: pytest.MonkeyPatch) -> None:
    _in_plan(monkeypatch, True)
    outsider = _user("mcp_plan_outsider", superuser=True, staff=False)
    assert _client(outsider).get(f"{MCP}/plan").json() == FORBIDDEN
    plain_staff = _user("mcp_plan_plain")
    response = _client(plain_staff).get(f"{MCP}/plan")
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


@pytest.mark.parametrize("answer", [True, False])
def test_plan_answers_in_plan(monkeypatch: pytest.MonkeyPatch, superuser: User, answer: bool) -> None:
    _in_plan(monkeypatch, answer)
    response = _client(superuser).get(f"{MCP}/plan")
    assert response.status_code == 200
    assert response.json() == {"in_plan": answer}


def test_issue_refused_with_not_in_plan_when_off_and_nothing_written(
    monkeypatch: pytest.MonkeyPatch, superuser: User
) -> None:
    _in_plan(monkeypatch, False)
    owner = _user("mcp_plan_owner", roles.HR)
    response = _post(_client(superuser), f"{MCP}/tokens", {"user_id": owner.pk, "name": "Тест токен"})
    assert response.status_code == 403
    assert response.json() == NOT_IN_PLAN
    assert McpToken.objects.count() == 0


def test_issue_works_when_in_plan(monkeypatch: pytest.MonkeyPatch, superuser: User) -> None:
    _in_plan(monkeypatch, True)
    owner = _user("mcp_plan_owner_on", roles.HR)
    response = _post(_client(superuser), f"{MCP}/tokens", {"user_id": owner.pk, "name": "Тест токен"})
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert McpToken.objects.count() == 1


def test_unauthorized_users_are_refused_as_before_even_when_off(monkeypatch: pytest.MonkeyPatch) -> None:
    _in_plan(monkeypatch, False)
    outsider = _user("mcp_plan_outsider2", superuser=True, staff=False)
    response = _post(_client(outsider), f"{MCP}/tokens", {"user_id": outsider.pk, "name": "x"})
    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    plain_staff = _user("mcp_plan_plain2")
    response = _post(_client(plain_staff), f"{MCP}/tokens", {"user_id": plain_staff.pk, "name": "x"})
    assert response.status_code == 404
    assert response.json() == NOT_FOUND
    assert McpToken.objects.count() == 0


def test_list_and_revoke_still_work_when_off(monkeypatch: pytest.MonkeyPatch, superuser: User) -> None:
    from hr_mcp.tokens import issue_token

    _in_plan(monkeypatch, False)
    owner = _user("mcp_plan_holder", roles.HR)
    row, _raw = issue_token(owner, "Старый токен")
    client = _client(superuser)
    listed = client.get("/api/v1/admin-review/mcp-tokens")
    assert listed.status_code == 200
    response = client.post(
        "/api/v1/admin-review/mcp-tokens/actions",
        data=json.dumps({"action": "revoke", "ids": [row.pk]}),
        content_type="application/json",
    )
    assert response.status_code == 200
    row.refresh_from_db()
    assert row.revoked_at is not None
