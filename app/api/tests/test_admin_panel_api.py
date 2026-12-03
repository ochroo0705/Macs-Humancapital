"""GET /api/v1/admin-panel, GET /api/v1/admin-panel/{slug}, GET /api/v1/admin-panel/{slug}/form and the writes (POST
add, POST edit, POST delete) as the React admin shell reads them. The rules come from adminpanel.service and
adminpanel.home; these tests pin the shapes, the rights (403 "forbidden", 404 for hidden models) and the refused writes
(200, ok false). The demo-request checks run only when the welcome app is installed (PUBLIC_WELCOME=true)."""

from datetime import date
from typing import Any

import pytest
from accounts import roles
from accounts.models import User
from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.test import Client
from leave.models import AnnualLeaveRule
from recruitment.models import RecruitmentSettings

WELCOME_ON = "welcome" in settings.INSTALLED_APPS
if WELCOME_ON:
    from welcome.models import DemoRequest

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
HOME = "/api/v1/admin-panel"
NOT_LOGGED_IN = {"field_errors": {}, "form_errors": ["Нэвтрэх шаардлагатай."], "code": "not_authenticated"}
FORBIDDEN = {"field_errors": {}, "form_errors": ["Хандах эрх байхгүй."], "code": "forbidden"}
NOT_FOUND = {"field_errors": {}, "form_errors": ["Хуудас олдсонгүй"]}
RECRUITMENT_LABEL = "Ажилд авах тохиргоо"
needs_welcome = pytest.mark.skipif(not WELCOME_ON, reason="welcome app not installed (PUBLIC_WELCOME is off)")


def _user(name: str, group: str | None = None, superuser: bool = False, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=staff)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def admin() -> User:
    return _user("admin_panel_api_admin", roles.ADMIN)


@pytest.fixture
def hr() -> User:
    return _user("admin_panel_api_hr", roles.HR)


def _rule(**overrides: Any) -> AnnualLeaveRule:
    values: dict[str, Any] = {
        "effective_from": date(2026, 1, 1),
        "base_days": 15,
        "base_days_minor_or_disabled": 21,
        "brackets": [],
        "min_continuous_part": 10,
        "eligibility_months": 6,
    }
    values.update(overrides)
    return AnnualLeaveRule.objects.create(**values)


def test_non_staff_admin_home_is_403_and_list_is_404() -> None:
    client = _client(_user("admin_panel_api_outsider", roles.ADMIN, staff=False))
    home = client.get(HOME)
    assert home.status_code == 403
    assert home.json() == FORBIDDEN
    listed = client.get(f"{HOME}/recruitment-settings")
    assert listed.status_code == 404
    assert listed.json() == NOT_FOUND


def _tiles(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {tile["label"]: tile for group in body["groups"] for tile in group["tiles"]}


def test_anonymous_is_401() -> None:
    response = Client().get(HOME)
    assert response.status_code == 401
    assert response.json() == NOT_LOGGED_IN


def test_home_for_admin_has_covered_tiles(admin: User) -> None:
    body = _client(admin).get(HOME).json()

    assert set(body) == {"groups", "recent"}
    tiles = _tiles(body)
    assert RECRUITMENT_LABEL in tiles
    assert tiles[RECRUITMENT_LABEL]["count"] == 0
    assert tiles[RECRUITMENT_LABEL]["url"] == "/admin-app/recruitment-settings/"
    assert tiles[RECRUITMENT_LABEL]["external"] is False


def test_home_hr_has_no_recruitment_settings_tile(hr: User) -> None:
    tiles = _tiles(_client(hr).get(HOME).json())
    assert RECRUITMENT_LABEL not in tiles


def test_list_unknown_slug_404(admin: User) -> None:
    response = _client(admin).get(f"{HOME}/no-such-model")
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_list_forbidden_slug_for_hr_404(hr: User) -> None:
    # HR may not view recruitment-settings: the module is hidden, so the answer is 404, not 403.
    response = _client(hr).get(f"{HOME}/recruitment-settings")
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_list_shape_for_leave_rule(admin: User) -> None:
    _rule()
    total = AnnualLeaveRule.objects.count()  # the migration seeds one law row, so count, do not assume 1
    body = _client(admin).get(f"{HOME}/annual-leave-rule", {"q": "", "page": "1"}).json()

    assert body["slug"] == "annual-leave-rule"
    assert body["page"] == 1
    assert body["pages"] == 1
    assert body["total"] == total
    assert len(body["rows"]) == total
    assert body["q"] == ""
    assert body["can_add"] is True
    assert body["can_change"] is True
    assert body["searchable"] is False
    assert [column["name"] for column in body["columns"]][:2] == ["effective_from", "base_days"]
    assert isinstance(body["rows"][0]["id"], int)


@needs_welcome
def test_list_demo_request_shape() -> None:
    # The Admin role has no welcome right, so the demo-request model is hidden from it (404): a superuser sees it.
    superuser = _user("admin_panel_api_super", superuser=True)
    DemoRequest.objects.create(name="Тест нэр", email="test@example.com", organisation="Тест байгууллага")
    body = _client(superuser).get(f"{HOME}/demo-request").json()

    assert body["searchable"] is True
    assert body["can_add"] is False
    assert body["can_change"] is False
    assert body["pages"] == 1
    assert body["total"] == 1
    assert len(body["rows"]) == 1


def test_form_for_singleton_without_row_is_add(admin: User) -> None:
    body = _client(admin).get(f"{HOME}/recruitment-settings/form").json()

    assert body["id"] is None
    assert body["is_new"] is True
    assert body["can_delete"] is False
    assert body["fields"][0]["name"] == "retention_months"
    assert set(body["fields"][0]) == {"name", "label", "kind", "required", "help", "choices", "value", "readonly"}


@needs_welcome
def test_choice_field_lists_value_label_objects() -> None:
    # size_band is a model choice field: the API sends each choice as {value, label}, never as a pair.
    superuser = _user("admin_panel_api_choice_super", superuser=True)
    row = DemoRequest.objects.create(name="Тест нэр", email="test@example.com", organisation="Тест байгууллага")
    body = _client(superuser).get(f"{HOME}/demo-request/form", {"pk": str(row.pk)}).json()

    size_band = next(field for field in body["fields"] if field["name"] == "size_band")
    assert size_band["kind"] == "choice"
    assert len(size_band["choices"]) > 1
    for choice in size_band["choices"]:
        assert set(choice) == {"value", "label"}
    assert all(isinstance(choice, dict) for choice in size_band["choices"])


def test_view_only_user_post_is_403() -> None:
    if not WELCOME_ON:
        pytest.skip("needs a model with a view-only right: the demo-request model (PUBLIC_WELCOME)")
    viewer = _user("admin_panel_api_viewer")
    viewer.user_permissions.add(Permission.objects.get(codename="view_demorequest"))
    viewer = User.objects.get(pk=viewer.pk)
    response = _client(viewer).post(f"{HOME}/demo-request", {"values": {}}, content_type="application/json")
    assert response.status_code == 403
    assert response.json() == FORBIDDEN


def test_save_singleton_creates_row(admin: User) -> None:
    response = _client(admin).post(
        f"{HOME}/recruitment-settings",
        {"values": {"retention_months": "12"}},
        content_type="application/json",
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["id"] == 1
    assert body["form_errors"] == []
    assert body["field_errors"] == {}
    assert RecruitmentSettings.objects.count() == 1


def test_second_singleton_add_is_refused_403(admin: User) -> None:
    RecruitmentSettings.objects.create(pk=1, retention_months=12)
    response = _client(admin).post(
        f"{HOME}/recruitment-settings",
        {"values": {"retention_months": "6"}},
        content_type="application/json",
    )
    assert response.status_code == 403
    assert response.json() == FORBIDDEN


def test_save_invalid_json_is_ok_false_with_field_error(admin: User) -> None:
    before = AnnualLeaveRule.objects.count()  # the migration seeds one law row
    response = _client(admin).post(
        f"{HOME}/annual-leave-rule",
        {"values": {"brackets": "{bad json"}},
        content_type="application/json",
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert "brackets" in body["field_errors"]
    assert AnnualLeaveRule.objects.count() == before


def test_edit_saves_the_row(admin: User) -> None:
    rule = _rule()
    values = {
        "effective_from": "2026-01-01",
        "base_days": "16",
        "base_days_minor_or_disabled": "21",
        "brackets": '[{"from_month": 61, "extra_days": 3}]',
        "min_continuous_part": "10",
        "eligibility_months": "6",
    }
    response = _client(admin).post(
        f"{HOME}/annual-leave-rule/{rule.pk}",
        {"values": values},
        content_type="application/json",
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True, "id": rule.pk, "form_errors": [], "field_errors": {}}
    rule.refresh_from_db()
    assert rule.base_days == 16


def test_edit_unknown_pk_404(admin: User) -> None:
    response = _client(admin).post(f"{HOME}/annual-leave-rule/999999", {"values": {}}, content_type="application/json")
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_delete_not_allowed_403(admin: User) -> None:
    rule = _rule()
    response = _client(admin).post(f"{HOME}/annual-leave-rule/{rule.pk}/delete", content_type="application/json")
    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    assert AnnualLeaveRule.objects.filter(pk=rule.pk).exists()
