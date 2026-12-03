"""adminpanel.rights: the admin panel asks the registered ModelAdmin for every right (never copies one), refuses unknown
slugs and hidden modules with 404, and refuses a visible-but-forbidden action with 403. The specs come from
adminpanel.registry. The demo-request checks run only when the welcome app is installed (PUBLIC_WELCOME)."""

import pytest
from accounts import roles
from accounts.models import User
from django.conf import settings
from django.contrib import admin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.http import Http404
from leave.models import AnnualLeaveRule
from recruitment.models import RecruitmentSettings

from adminpanel import registry, rights

WELCOME_ON = "welcome" in settings.INSTALLED_APPS
if WELCOME_ON:
    from welcome.models import DemoRequest

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
needs_welcome = pytest.mark.skipif(not WELCOME_ON, reason="welcome app not installed (PUBLIC_WELCOME is off)")


def _user(name: str, group: str | None = None, superuser: bool = False, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=staff)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture
def admin_user() -> User:
    return _user("adminpanel_admin", roles.ADMIN)


@pytest.fixture
def hr_user() -> User:
    return _user("adminpanel_hr", roles.HR)


@pytest.fixture
def superuser() -> User:
    return _user("adminpanel_super", superuser=True)


def test_admin_role_can_change_recruitment_settings(admin_user: User) -> None:
    assert rights.can(admin_user, RecruitmentSettings, "change") is True
    assert rights.can(admin_user, RecruitmentSettings, "delete") is False


def test_hr_cannot_view_recruitment_settings(hr_user: User) -> None:
    assert rights.can(hr_user, RecruitmentSettings, "view") is False
    with pytest.raises(Http404):
        rights.spec_for(hr_user, "recruitment-settings", "view")


def test_add_refused_when_singleton_exists(admin_user: User) -> None:
    assert rights.can(admin_user, RecruitmentSettings, "add") is True
    RecruitmentSettings.get()
    assert rights.can(admin_user, RecruitmentSettings, "add") is False


@needs_welcome
def test_demo_request_read_only(superuser: User) -> None:
    assert rights.can(superuser, DemoRequest, "view") is True
    assert rights.can(superuser, DemoRequest, "add") is False
    assert rights.can(superuser, DemoRequest, "change") is False


def test_non_staff_user_is_refused_everything() -> None:
    outsider = _user("adminpanel_outsider", roles.ADMIN, staff=False)
    root_but_not_staff = _user("adminpanel_root_not_staff", superuser=True, staff=False)
    for user in (outsider, root_but_not_staff):
        assert rights.can(user, RecruitmentSettings, "view") is False
        with pytest.raises(Http404):
            rights.spec_for(user, "recruitment-settings", "view")


def test_unknown_slug_404(superuser: User) -> None:
    with pytest.raises(Http404):
        rights.spec_for(superuser, "nope", "view")


@needs_welcome
def test_view_but_not_change_is_permission_denied(superuser: User) -> None:
    with pytest.raises(PermissionDenied):
        rights.spec_for(superuser, "demo-request", "change")


def test_specs_cover_registered_admins() -> None:
    expected = {"recruitment-settings", "annual-leave-rule"} | ({"demo-request"} if WELCOME_ON else set())
    assert set(registry.SPECS) == expected
    for slug, spec in registry.SPECS.items():
        assert spec.model in admin.site._registry, slug
    assert registry.SPECS["annual-leave-rule"].model is AnnualLeaveRule
