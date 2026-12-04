"""adminpanel.home: the admin home lists the models the user may see (counts only for covered models), and the
user's own recent admin actions, grouped by local day, without the assistant-settings noise. The demo-request
checks run only when the welcome app is installed (PUBLIC_WELCOME)."""

from datetime import datetime

import pytest
from accounts import roles
from accounts.models import User
from assistant.models import AssistantSettings
from checklists.models import ChecklistKind, ChecklistTemplate
from django.conf import settings
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth.models import Group, Permission
from django.urls import reverse
from django.utils import timezone
from django.utils.text import capfirst
from employees.models import ActivityEntry, CompanySettings, Department, OrderTemplate, OrderType, Position
from employees.services import macs_writes
from leave.models import AnnualLeaveRule
from recruitment.models import RecruitmentSettings

from adminpanel import home
from adminpanel.home import home_page

WELCOME_ON = "welcome" in settings.INSTALLED_APPS
if WELCOME_ON:
    from welcome.models import DemoRequest

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
needs_welcome = pytest.mark.skipif(not WELCOME_ON, reason="welcome app not installed (PUBLIC_WELCOME is off)")
RECRUITMENT_LABEL = "Ажилд авах тохиргоо"


def _user(name: str, group: str | None = None, superuser: bool = False, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=staff)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture
def superuser() -> User:
    return _user("home_super", superuser=True)


@pytest.fixture
def hr_user() -> User:
    return _user("home_hr", roles.HR)


def _tiles(out: dict) -> dict[str, dict]:  # type: ignore[type-arg]
    return {tile["label"]: tile for group in out["groups"] for tile in group["tiles"]}


def _log_at(user: User, obj: object, when: datetime, flag: int = CHANGE) -> None:
    """Write one admin LogEntry for `obj`, then move its action_time to `when` (an aware datetime)."""
    LogEntry.objects.log_actions(user.pk, [obj], flag, "test", single_object=True)
    latest = LogEntry.objects.order_by("-pk").first()
    assert latest is not None
    LogEntry.objects.filter(pk=latest.pk).update(action_time=when)


def _local(year: int, month: int, day: int, hour: int) -> datetime:
    return timezone.make_aware(datetime(year, month, day, hour, 0))


@needs_welcome
def test_covered_model_tile_has_count_and_react_url(superuser: User) -> None:
    for name in ("Anna", "Bat", "Cen"):
        DemoRequest.objects.create(name=name, email=f"{name.lower()}@example.com", organisation="Org")
    tile = _tiles(home_page(superuser))["Демо хүсэлтүүд"]
    assert tile["count"] == 3
    assert tile["url"] == "/admin-app/demo-request/"
    assert tile["external"] is False


def test_uncovered_model_links_to_django_admin(superuser: User) -> None:
    meta = ActivityEntry._meta  # not covered by the panel: departments and positions are bespoke screens now
    tile = _tiles(home_page(superuser))[capfirst(meta.verbose_name_plural)]
    assert tile["external"] is True
    assert tile["count"] is None
    assert tile["url"] == reverse(f"admin:{meta.app_label}_{meta.model_name}_changelist")
    assert tile["url"].startswith("/admin/")


def test_hidden_model_not_listed(hr_user: User) -> None:
    assert RECRUITMENT_LABEL not in _tiles(home_page(hr_user))


def test_covered_singleton_shown_to_admin_role_without_count() -> None:
    admin_user = _user("home_admin", roles.ADMIN)
    RecruitmentSettings.get()
    tile = _tiles(home_page(admin_user))[RECRUITMENT_LABEL]
    assert tile["count"] is None  # a one-row settings screen has nothing to count
    assert tile["url"] == "/admin-app/recruitment-settings/"
    assert tile["external"] is False


def test_recent_excludes_assistant_settings_and_groups_by_day(superuser: User) -> None:
    recruitment = RecruitmentSettings.get()
    assistant, _ = AssistantSettings.objects.get_or_create(pk=1)
    _log_at(superuser, assistant, _local(2026, 11, 30, 9))
    _log_at(superuser, recruitment, _local(2026, 11, 30, 10))
    _log_at(superuser, assistant, _local(2026, 12, 1, 9))
    _log_at(superuser, recruitment, _local(2026, 12, 1, 15))
    recent = home_page(superuser)["recent"]
    assert [day["day"] for day in recent] == ["2026-12-01", "2026-11-30"]
    for day in recent:
        assert len(day["items"]) == 1
        item = day["items"][0]
        assert item["action"] == "change"
        assert item["url"] == f"/admin-app/recruitment-settings/{recruitment.pk}/"
        assert item["time"].endswith(("+08:00", "+0800"))
    assert recent[0]["items"][0]["time"].startswith("2026-12-01T15:00")


def test_recent_capped_at_30(superuser: User) -> None:
    recruitment = RecruitmentSettings.get()
    LogEntry.objects.log_actions(superuser.pk, [recruitment] * 35, CHANGE, "test")
    total = sum(len(day["items"]) for day in home_page(superuser)["recent"])
    assert total == 30


def test_user_sees_only_own_actions(superuser: User) -> None:
    other = _user("home_other", roles.ADMIN)
    recruitment = RecruitmentSettings.get()
    _log_at(other, recruitment, _local(2026, 12, 1, 10))
    assert home_page(superuser)["recent"] == []
    assert home_page(other)["recent"][0]["items"][0]["action"] == "change"


def test_recent_url_is_none_when_object_deleted(superuser: User) -> None:
    rule = AnnualLeaveRule.objects.create(
        effective_from=datetime(2026, 1, 1).date(),
        base_days=18,
        base_days_minor_or_disabled=24,
        brackets=[],
        min_continuous_part=10,
        eligibility_months=6,
    )
    _log_at(superuser, rule, _local(2026, 12, 1, 10))
    rule.delete()
    item = home_page(superuser)["recent"][0]["items"][0]
    assert item["url"] is None


def test_recent_skips_models_user_cannot_view_and_cap_fills_from_visible(monkeypatch: pytest.MonkeyPatch) -> None:
    """The user loses view on AnnualLeaveRule. Its newer rows are gone, and the 30-row cap still fills from the rows
    the user may see (the cap applies after the view filter)."""
    admin_user = _user("home_capfill", roles.ADMIN)
    recruitment = RecruitmentSettings.get()
    LogEntry.objects.log_actions(admin_user.pk, [recruitment] * 35, CHANGE, "test")
    real_can = home.can

    def without_leave_view(user: User, model: type, action: str, obj: object = None) -> bool:
        if model is AnnualLeaveRule and action == "view":
            return False
        return real_can(user, model, action, obj)  # type: ignore[arg-type]

    monkeypatch.setattr(home, "can", without_leave_view)
    for effective in range(5):
        rule = AnnualLeaveRule.objects.create(
            effective_from=datetime(2026, 1 + effective, 1).date(),
            base_days=18,
            base_days_minor_or_disabled=24,
            brackets=[],
        )
        LogEntry.objects.log_actions(admin_user.pk, [rule], CHANGE, "test", single_object=True)

    items = [item for day in home_page(admin_user)["recent"] for item in day["items"]]
    assert len(items) == 30
    recruitment_url = f"/admin-app/recruitment-settings/{recruitment.pk}/"
    assert all(item["url"] == recruitment_url for item in items)


def test_non_staff_user_gets_an_empty_home() -> None:
    outsider = _user("home_outsider", roles.ADMIN, staff=False)
    body = home_page(outsider)
    assert body["groups"] == []
    assert body["recent"] == []


def test_home_has_no_recent_without_actions(superuser: User) -> None:
    out = home_page(superuser)
    assert out["recent"] == []
    assert isinstance(out["groups"], list)


USERS_LABEL = "Хэрэглэгчид"
ROLES_LABEL = "Эрхийн бүлгүүд"


def test_users_and_roles_tiles_are_covered(superuser: User) -> None:
    tiles = _tiles(home_page(superuser))
    users = tiles[USERS_LABEL]
    assert users["count"] == User.objects.count()
    assert users["url"] == "/admin-app/users/"
    assert users["external"] is False
    roles_tile = tiles[ROLES_LABEL]
    assert roles_tile["count"] == Group.objects.count()
    assert roles_tile["url"] == "/admin-app/roles/"
    assert roles_tile["external"] is False


def test_no_duplicate_django_tile_for_users(superuser: User) -> None:
    """Django's own user and group changelists must not appear as tiles: the covered screens replace them."""
    urls = [tile["url"] for group in home_page(superuser)["groups"] for tile in group["tiles"]]
    assert not any(url.startswith(("/admin/accounts/user/", "/admin/auth/group/")) for url in urls)


def test_user_tile_shown_with_view_user_right() -> None:
    """Positive control for the hidden-tile test: a staff user holding accounts.view_user sees the covered tile."""
    viewer = _user("home_user_viewer")
    viewer.user_permissions.add(Permission.objects.get(content_type__app_label="accounts", codename="view_user"))
    viewer = User.objects.get(pk=viewer.pk)  # fresh permission cache
    tile = _tiles(home_page(viewer))[USERS_LABEL]
    assert tile["url"] == "/admin-app/users/"
    assert tile["external"] is False


def test_user_tile_hidden_without_view_right() -> None:
    leave_only = _user("home_leave_only")
    leave_only.user_permissions.add(Permission.objects.get(content_type__app_label="leave", codename="view_leave"))
    leave_only = User.objects.get(pk=leave_only.pk)  # fresh permission cache
    tiles = _tiles(home_page(leave_only))
    assert USERS_LABEL not in tiles
    assert ROLES_LABEL not in tiles


def test_recent_action_on_user_links_to_react_screen(superuser: User) -> None:
    target = _user("home_target")
    _log_at(superuser, target, _local(2026, 12, 1, 10))
    item = home_page(superuser)["recent"][0]["items"][0]
    assert item["url"] == f"/admin-app/users/{target.pk}/"
    target.delete()
    item = home_page(superuser)["recent"][0]["items"][0]
    assert item["url"] is None


COMPANY_LABEL = "Байгууллагын тохиргоо"


def test_company_tile_is_covered_without_count(superuser: User) -> None:
    tile = _tiles(home_page(superuser))[COMPANY_LABEL]
    assert tile["count"] is None
    assert tile["url"] == "/admin-app/company/"
    assert tile["external"] is False


def test_no_duplicate_django_tile_for_company(superuser: User) -> None:
    """Django's own company-settings changelist must not appear as a tile: the covered screen replaces it."""
    meta = CompanySettings._meta
    urls = [tile["url"] for group in home_page(superuser)["groups"] for tile in group["tiles"]]
    assert f"/admin/{meta.app_label}/{meta.model_name}/" not in urls
    assert not any(url.startswith(f"/admin/{meta.app_label}/{meta.model_name}/") for url in urls)


def test_company_tile_hidden_without_view_right() -> None:
    leave_only = _user("home_company_leave_only")
    leave_only.user_permissions.add(Permission.objects.get(content_type__app_label="leave", codename="view_leave"))
    leave_only = User.objects.get(pk=leave_only.pk)  # fresh permission cache
    assert COMPANY_LABEL not in _tiles(home_page(leave_only))


def test_recent_action_on_company_links_to_react_screen(superuser: User) -> None:
    row = CompanySettings.objects.create(pk=1)
    _log_at(superuser, row, _local(2026, 12, 1, 10))
    item = home_page(superuser)["recent"][0]["items"][0]
    assert item["url"] == "/admin-app/company/"
    row.delete()
    item = home_page(superuser)["recent"][0]["items"][0]
    assert item["url"] is None


NEW_TILES = {
    "Туслахын асуултууд": "/admin-app/help-questions/",
    "Туслахын сургалтын жишээ": "/admin-app/help-examples/",
    "Баталгаажуулсан асуултууд": "/admin-app/verified-queries/",
    "Хадгалсан хүснэгтүүд": "/admin-app/saved-tables/",
    "MCP токенууд": "/admin-app/mcp-tokens/",
    "MCP дуудлагын түүх": "/admin-app/mcp-calls/",
    "Туслахын тохиргоо": "/admin-app/assistant-settings/",
}


def test_home_has_seven_new_tiles_for_superuser_and_none_of_mcp_for_staff(superuser: User) -> None:
    """The seven review and assistant screens each get one tile (help-examples is both a review list and a bespoke
    screen, and is listed once). A staff user without the MCP rights gets none of the two MCP tiles."""
    all_tiles = [tile for group in home_page(superuser)["groups"] for tile in group["tiles"]]
    for label, url in NEW_TILES.items():
        matches = [tile for tile in all_tiles if tile["label"] == label]
        assert len(matches) == 1, label
        assert matches[0]["url"] == url
        assert matches[0]["external"] is False
    plain_staff = _user("home_staff_plain")
    labels = set(_tiles(home_page(plain_staff)))
    assert "MCP токенууд" not in labels
    assert "MCP дуудлагын түүх" not in labels


TEMPLATES_LABEL = str(ChecklistTemplate._meta.verbose_name_plural)
DEPARTMENTS_LABEL = str(Department._meta.verbose_name_plural)
POSITIONS_LABEL = str(Position._meta.verbose_name_plural)
THREE_TILES = {
    TEMPLATES_LABEL: "/admin-app/checklist-templates/",
    DEPARTMENTS_LABEL: "/admin-app/departments/",
    POSITIONS_LABEL: "/admin-app/positions/",
}


def test_three_tiles_covered_not_duplicated_with_django(superuser: User) -> None:
    """The checklist templates, departments and positions tiles open their React screens, count their rows, and are not
    repeated as Django admin tiles."""
    out = home_page(superuser)
    tiles = _tiles(out)
    counts = {
        TEMPLATES_LABEL: ChecklistTemplate.objects.count(),
        DEPARTMENTS_LABEL: Department.objects.count(),
        POSITIONS_LABEL: Position.objects.count(),
    }
    for label, url in THREE_TILES.items():
        assert tiles[label]["url"] == url
        assert tiles[label]["count"] == counts[label]
        assert tiles[label]["external"] is False
    django_urls = {
        reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist")
        for model in (ChecklistTemplate, Department, Position)
    }
    all_urls = {tile["url"] for group in out["groups"] for tile in group["tiles"]}
    assert not django_urls & all_urls


def test_tiles_hidden_without_view_right() -> None:
    leave_only = _user("home_three_leave_only")
    leave_only.user_permissions.add(Permission.objects.get(content_type__app_label="leave", codename="view_leave"))
    leave_only = User.objects.get(pk=leave_only.pk)  # fresh permission cache
    labels = _tiles(home_page(leave_only))
    assert not set(THREE_TILES) & set(labels)

    dept_viewer = _user("home_three_dept_viewer")
    dept_viewer.user_permissions.add(
        Permission.objects.get(content_type__app_label=Department._meta.app_label, codename="view_department")
    )
    dept_viewer = User.objects.get(pk=dept_viewer.pk)  # fresh permission cache
    labels = _tiles(home_page(dept_viewer))
    assert DEPARTMENTS_LABEL in labels
    assert POSITIONS_LABEL not in labels
    assert TEMPLATES_LABEL not in labels


def test_recent_actions_link_to_react(superuser: User) -> None:
    """A template's recent action opens its row screen. The reference lists have no row screen, so their recent actions
    open the React list."""
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Сүүлийн загвар")
    department = macs_writes.save_department("Сүүлийн хэлтэс")
    position = macs_writes.save_position("Сүүлийн албан тушаал")
    _log_at(superuser, template, _local(2026, 12, 1, 9))
    _log_at(superuser, department, _local(2026, 12, 1, 10))
    _log_at(superuser, position, _local(2026, 12, 1, 11))
    urls = {item["url"] for day in home_page(superuser)["recent"] for item in day["items"]}
    assert f"/admin-app/checklist-templates/{template.pk}/" in urls
    assert "/admin-app/departments/" in urls
    assert "/admin-app/positions/" in urls
    assert f"/admin-app/departments/{department.pk}/" not in urls
    assert f"/admin-app/positions/{position.pk}/" not in urls


ORDER_TEMPLATES_LABEL = str(OrderTemplate._meta.verbose_name_plural)


def test_order_templates_tile_covered_not_duplicated_with_django(superuser: User) -> None:
    """The order templates tile opens its React screen, counts the six rows, and is not repeated as a Django tile."""
    OrderTemplate.ensure_all()
    out = home_page(superuser)
    tile = _tiles(out)[ORDER_TEMPLATES_LABEL]
    assert tile["url"] == "/admin-app/order-templates/"
    assert tile["count"] == 6
    assert tile["external"] is False
    django_url = reverse(f"admin:{OrderTemplate._meta.app_label}_{OrderTemplate._meta.model_name}_changelist")
    all_urls = {tile["url"] for group in out["groups"] for tile in group["tiles"]}
    assert django_url not in all_urls


def test_order_templates_tile_hidden_without_view_right() -> None:
    leave_only = _user("home_order_tpl_leave_only")
    leave_only.user_permissions.add(Permission.objects.get(content_type__app_label="leave", codename="view_leave"))
    leave_only = User.objects.get(pk=leave_only.pk)  # fresh permission cache
    assert ORDER_TEMPLATES_LABEL not in _tiles(home_page(leave_only))


def test_order_templates_recent_actions_link_to_react(superuser: User) -> None:
    OrderTemplate.ensure_all()
    row = OrderTemplate.objects.get(order_type=OrderType.FIRED.value)
    _log_at(superuser, row, _local(2026, 12, 1, 10))
    item = home_page(superuser)["recent"][0]["items"][0]
    assert item["url"] == f"/admin-app/order-templates/{row.pk}/"
