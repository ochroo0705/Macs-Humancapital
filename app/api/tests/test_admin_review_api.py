"""The review lists of the admin panel under /api/v1/admin-review: GET /{slug} (one page, with the q and f.<name>
filters), POST /{slug}/actions (explicit ids, at most 200) and POST /{slug}/export (a JSON file). The rules come from
adminpanel.review; these tests pin the shapes, the rights (401, 403 "forbidden" for a non-staff user, 404 for a list the
user may not view, 403 for a row action the user has no right to), the 422 for an id list out of range, the export's
Content-Disposition and no-store, and that the MCP token list shows the prefix only."""

import json
from typing import Any

import pytest
from accounts import roles
from accounts.models import User
from assistant.models import HelpExample, VerifiedQuery, VerifiedStatus
from django.contrib.auth.models import Group, Permission
from django.test import Client
from hr_mcp.tokens import issue_token

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
REVIEW = "/api/v1/admin-review"
NOT_LOGGED_IN = {"field_errors": {}, "form_errors": ["Нэвтрэх шаардлагатай."], "code": "not_authenticated"}
FORBIDDEN = {"field_errors": {}, "form_errors": ["Хандах эрх байхгүй."], "code": "forbidden"}
NOT_FOUND = {"field_errors": {}, "form_errors": ["Хуудас олдсонгүй"]}
TOO_MANY = "Нэг удаад дээд тал нь 200 мөр сонгоно уу."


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


@pytest.fixture
def superuser() -> User:
    return _user("review_api_super", superuser=True)


@pytest.fixture
def proposed() -> VerifiedQuery:
    proposer = _user("review_api_proposer", roles.HR)
    return VerifiedQuery.objects.create(
        question="Сарын цалингийн нийлбэр", sql="SELECT 1", status=VerifiedStatus.PROPOSED, proposed_by=proposer
    )


def test_get_requires_login_401() -> None:
    response = Client().get(f"{REVIEW}/verified-queries")
    assert response.status_code == 401
    assert response.json() == NOT_LOGGED_IN


def test_non_staff_403_on_every_route() -> None:
    outsider = _user("review_api_outsider", superuser=True, staff=False)
    client = _client(outsider)
    assert client.get(f"{REVIEW}/verified-queries").json() == FORBIDDEN
    response = _post(client, f"{REVIEW}/verified-queries/actions", {"action": "approve", "ids": [1]})
    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    response = _post(client, f"{REVIEW}/help-examples/export", {"ids": [1]})
    assert response.status_code == 403
    assert response.json() == FORBIDDEN


def test_list_the_user_may_not_view_is_404() -> None:
    plain_staff = _user("review_api_plain")
    response = _client(plain_staff).get(f"{REVIEW}/verified-queries")
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_unknown_slug_is_404(superuser: User) -> None:
    response = _client(superuser).get(f"{REVIEW}/no-such-list")
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_list_shape_and_unknown_filter_value_gives_empty_page(superuser: User, proposed: VerifiedQuery) -> None:
    client = _client(superuser)
    response = client.get(f"{REVIEW}/verified-queries")
    assert response.status_code == 200
    body = response.json()
    assert body["slug"] == "verified-queries"
    assert body["total"] == 1
    assert body["rows"][0]["id"] == proposed.pk
    assert {"columns", "filters", "actions", "page", "pages", "q", "filter_values", "can_add"} <= set(body)
    assert {action["name"] for action in body["actions"]} == {"approve", "reject"}
    response = client.get(f"{REVIEW}/verified-queries", {"f.status": "no-such-status"})
    assert response.status_code == 200
    assert response.json()["rows"] == []


def test_view_only_user_sees_no_actions_and_approve_is_403(proposed: VerifiedQuery) -> None:
    viewer = _user("review_api_viewer")
    viewer.user_permissions.add(
        Permission.objects.get(content_type__app_label="assistant", codename="view_verifiedquery")
    )
    viewer = User.objects.get(pk=viewer.pk)  # fresh permission cache
    client = _client(viewer)
    body = client.get(f"{REVIEW}/verified-queries").json()
    assert body["actions"] == []
    response = _post(client, f"{REVIEW}/verified-queries/actions", {"action": "approve", "ids": [proposed.pk]})
    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    proposed.refresh_from_db()
    assert proposed.status == VerifiedStatus.PROPOSED


def test_action_ids_over_200_422(superuser: User) -> None:
    ids = list(range(1, 202))
    response = _post(_client(superuser), f"{REVIEW}/verified-queries/actions", {"action": "approve", "ids": ids})
    assert response.status_code == 422
    assert response.json()["form_errors"] == [TOO_MANY]


def test_action_empty_ids_422(superuser: User) -> None:
    response = _post(_client(superuser), f"{REVIEW}/verified-queries/actions", {"action": "approve", "ids": []})
    assert response.status_code == 422


def test_action_answers_done_skipped_refused(superuser: User) -> None:
    response = _post(_client(superuser), f"{REVIEW}/verified-queries/actions", {"action": "reject", "ids": [999999]})
    assert response.status_code == 200
    body = response.json()
    assert {"done", "skipped", "refused"} <= set(body)
    assert body["done"] == 0


def test_export_content_disposition(superuser: User) -> None:
    row = HelpExample.objects.create(question="Тест асуулт", entry="", kind="example", active=True)
    response = _post(_client(superuser), f"{REVIEW}/help-examples/export", {"ids": [row.pk]})
    assert response.status_code == 200
    assert response["Content-Disposition"].startswith('attachment; filename="assistant_export_')
    assert response["Content-Disposition"].endswith('.json"')
    assert response["Cache-Control"] == "no-store"


def test_token_list_shows_prefix_only(superuser: User) -> None:
    owner = _user("review_api_owner", roles.HR)
    row, raw = issue_token(owner, "Тест токен")
    body = _client(superuser).get(f"{REVIEW}/mcp-tokens").json()
    assert [item["id"] for item in body["rows"]] == [row.pk]
    assert raw not in json.dumps(body)
    assert row.prefix in json.dumps(body)


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("get", f"{REVIEW}/verified-queries", None),
        ("post", f"{REVIEW}/verified-queries/actions", {"action": "approve", "ids": [1]}),
        ("post", f"{REVIEW}/verified-queries/export", {"ids": [1]}),
    ],
)
def test_anonymous_401_on_every_review_route(method: str, path: str, body: dict[str, Any] | None) -> None:
    client = Client()  # the closed-by-default guard skips path parameters; these three are checked here
    response = client.get(path) if method == "get" else _post(client, path, body or {})
    assert response.status_code == 401
    assert response.json() == NOT_LOGGED_IN
