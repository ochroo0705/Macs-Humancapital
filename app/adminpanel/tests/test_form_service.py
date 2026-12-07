"""Form service for the admin panel: load_form and save_form. Rights come from each model's ModelAdmin
(adminpanel.rights). The demo-request tests run only when the welcome app
is installed (PUBLIC_WELCOME), like test_rights.py."""

import datetime

import pytest
from accounts import roles
from accounts.models import User
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.forms import modelform_factory
from django.http import Http404
from leave.models import AnnualLeaveRule
from recruitment.models import RecruitmentSettings

from adminpanel import rights
from adminpanel import service as service_module
from adminpanel.fields import _choice_list
from adminpanel.models import ADDITION, CHANGE, DELETION, AdminAction
from adminpanel.registry import AdminSpec
from adminpanel.service import _bound_data, delete_row, load_form, save_form

WELCOME_ON = "welcome" in settings.INSTALLED_APPS
if WELCOME_ON:
    from welcome.models import DemoRequest

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
needs_welcome = pytest.mark.skipif(not WELCOME_ON, reason="welcome app not installed (PUBLIC_WELCOME is off)")

RULE_VALUES = {
    "effective_from": "2025-01-01",
    "base_days": "15",
    "base_days_minor_or_disabled": "20",
    "brackets": '[{"from_month": 61, "extra_days": 3}]',
    "min_continuous_part": "10",
    "eligibility_months": "6",
}


def _user(name: str, group: str | None = None, superuser: bool = False, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=staff)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _rule(**overrides: object) -> AnnualLeaveRule:
    values: dict[str, object] = {
        "effective_from": datetime.date(2030, 1, 1),  # 2025-01-01 is the migration's seeded row
        "base_days": 15,
        "base_days_minor_or_disabled": 20,
        "brackets": [],
        "min_continuous_part": 10,
        "eligibility_months": 6,
    }
    values.update(overrides)
    return AnnualLeaveRule.objects.create(**values)


@pytest.fixture
def admin_user() -> User:
    return _user("adminpanel_form_admin", roles.ADMIN)


@pytest.fixture
def superuser() -> User:
    return _user("adminpanel_form_super", superuser=True)


def test_form_kinds_for_annual_leave_rule(superuser: User) -> None:
    out = load_form(superuser, "annual-leave-rule", None)
    assert [f["name"] for f in out["fields"]] == [
        "effective_from",
        "base_days",
        "base_days_minor_or_disabled",
        "brackets",
        "min_continuous_part",
        "eligibility_months",
    ]
    by_name = {f["name"]: f for f in out["fields"]}
    assert by_name["effective_from"]["kind"] == "date"
    assert by_name["brackets"]["kind"] == "json"
    assert by_name["base_days"]["kind"] == "number"
    assert by_name["base_days"]["required"] is True
    assert out["is_new"] is True


def test_singleton_first_save_creates_pk_1(admin_user: User) -> None:
    assert load_form(admin_user, "recruitment-settings", None)["is_new"] is True
    result = save_form(admin_user, "recruitment-settings", None, {"retention_months": "18"})
    assert result["ok"] is True
    assert RecruitmentSettings.objects.get(pk=1).retention_months == 18
    assert load_form(admin_user, "recruitment-settings", None)["is_new"] is False


def test_second_add_refused(admin_user: User) -> None:
    RecruitmentSettings.get()
    with pytest.raises(PermissionDenied):
        save_form(admin_user, "recruitment-settings", None, {"retention_months": "18"})


def test_invalid_json_is_field_error(superuser: User) -> None:
    before = AnnualLeaveRule.objects.count()  # the migration seeds one row
    result = save_form(superuser, "annual-leave-rule", None, {**RULE_VALUES, "brackets": "{not json"})
    assert result["ok"] is False
    assert "brackets" in result["field_errors"]
    assert AnnualLeaveRule.objects.count() == before


def test_out_of_range_retention_refused(admin_user: User) -> None:
    result = save_form(admin_user, "recruitment-settings", None, {"retention_months": "0"})
    assert result["ok"] is False
    assert result["field_errors"]["retention_months"]
    assert RecruitmentSettings.objects.count() == 0


def test_edit_saves_and_returns_id(superuser: User) -> None:
    rule = _rule()
    values = {**RULE_VALUES, "effective_from": "2030-01-01", "base_days": "18"}
    result = save_form(superuser, "annual-leave-rule", rule.pk, values)
    assert result["ok"] is True
    assert result["id"] == rule.pk
    rule.refresh_from_db()
    assert rule.base_days == 18


def test_form_out_has_id(admin_user: User, superuser: User) -> None:
    assert load_form(superuser, "annual-leave-rule", None)["id"] is None
    assert load_form(admin_user, "recruitment-settings", None)["id"] is None
    RecruitmentSettings.get()
    assert load_form(admin_user, "recruitment-settings", None)["id"] == 1
    rule = _rule()
    assert load_form(superuser, "annual-leave-rule", rule.pk)["id"] == rule.pk


def test_unknown_pk_404(superuser: User) -> None:
    with pytest.raises(Http404):
        load_form(superuser, "annual-leave-rule", 9999)
    with pytest.raises(Http404):
        save_form(superuser, "annual-leave-rule", 9999, RULE_VALUES)


def test_save_writes_log_entry(admin_user: User) -> None:
    before = AdminAction.objects.count()
    result = save_form(admin_user, "recruitment-settings", None, {"retention_months": "18"})
    assert result["ok"] is True
    assert AdminAction.objects.count() == before + 1
    added = AdminAction.objects.order_by("-pk").first()
    assert added is not None
    assert added.action_flag == ADDITION
    assert added.user_id == admin_user.pk

    result = save_form(admin_user, "recruitment-settings", 1, {"retention_months": "24"})
    assert result["ok"] is True
    assert AdminAction.objects.count() == before + 2
    changed = AdminAction.objects.order_by("-pk").first()
    assert changed is not None
    assert changed.action_flag == CHANGE
    assert changed.user_id == admin_user.pk


def test_delete_writes_deletion_log_entry(superuser: User, monkeypatch: pytest.MonkeyPatch) -> None:
    # No admin model allows delete yet, so the rights check is widened here to reach the delete itself.
    allow_all = lambda *args, **kwargs: True  # noqa: E731
    monkeypatch.setattr(rights, "can", allow_all)
    monkeypatch.setattr(service_module, "can", allow_all)
    rule = AnnualLeaveRule.objects.create(
        effective_from=datetime.date(2030, 1, 1), base_days=15, base_days_minor_or_disabled=20, brackets=[]
    )
    pk = rule.pk
    delete_row(superuser, "annual-leave-rule", pk)
    assert not AnnualLeaveRule.objects.filter(pk=pk).exists()
    entry = AdminAction.objects.get(content_type=ContentType.objects.get_for_model(AnnualLeaveRule), object_id=str(pk))
    assert entry.action_flag == DELETION
    assert entry.user_id == superuser.pk


@needs_welcome
def test_demo_request_form_readonly_and_save_403(superuser: User) -> None:
    row = DemoRequest.objects.create(name="Тест нэр", email="test@example.com", organisation="Тест байгууллага")
    out = load_form(superuser, "demo-request", row.pk)
    names = [f["name"] for f in out["fields"]]
    assert "created_at" in names
    assert all(f["readonly"] for f in out["fields"])
    labels = {f["name"]: f["label"] for f in out["fields"]}
    assert labels["ip"] == "IP хаяг"  # capfirst keeps the rest of the label; capitalize() would give "Ip хаяг"
    assert out["can_change"] is False
    with pytest.raises(PermissionDenied):
        save_form(superuser, "demo-request", row.pk, {})


def test_checkbox_true_and_false_bind_to_bool() -> None:
    model = get_user_model()
    form_class = modelform_factory(model, fields=("is_active",))
    spec = AdminSpec(slug="x", model=model, label="x", group="x", fields=("is_active",), columns=("is_active",))
    for raw, expected in (("true", True), ("false", False)):
        form = form_class(data=_bound_data(form_class, spec, {"is_active": raw}), instance=model())
        assert form.is_valid(), form.errors
        assert form.cleaned_data["is_active"] is expected


def test_blank_choice_first_only_when_not_required() -> None:
    pairs = [("a", "A"), ("b", "B")]
    assert _choice_list(pairs, required=False) == [("", "—"), ("a", "A"), ("b", "B")]
    assert _choice_list(pairs, required=True) == [("a", "A"), ("b", "B")]
