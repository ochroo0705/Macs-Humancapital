"""The save half of the company settings service: save_company. Rights, the first save, the bounds, the module switches,
the audit lines and the rollback. The logo rules are in test_company_logo.py."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from accounts import audit_context, modules
from accounts.models import SystemLogEntry, User
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied
from django.http import Http404
from employees.company_form import ELIGIBLE
from employees.models import CompanySettings

from adminpanel import audit
from adminpanel.company import save_company
from adminpanel.models import ADDITION, CHANGE, AdminAction

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
SOON_DAYS_MESSAGE = "«Дөхсөн» гэж тооцох хоног 1-365 хоногийн хооронд байх ёстой."
RETENTION_MESSAGE = "Хадгалах хугацаа 1-3650 хоногийн хооронд байх ёстой."
HOURS_MESSAGE = "Холбоосын хугацаа 1-8760 цагийн хооронд байх ёстой."
LINES_MESSAGE = "Хаяг, утасны текст 8 мөрөөс хэтрэхгүй байх ёстой."
LINE_LENGTH_MESSAGE = "Хаяг, утасны мөр 120 тэмдэгтээс хэтрэхгүй байх ёстой."
ORDER_LINE = {"field": "Ажилд орсон", "old": "Тийм", "new": "Үгүй"}


@pytest.fixture(autouse=True)
def _clean_context() -> Iterator[None]:
    audit_context.clear_context()
    yield
    audit_context.clear_context()


def _user(name: str, perms: tuple[str, ...] = (), superuser: bool = False, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=staff)
    for codename in perms:
        user.user_permissions.add(Permission.objects.get(content_type__app_label="employees", codename=codename))
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture
def actor() -> User:
    """A superuser whose changes are audited (the audit signals need a current user)."""
    user = _user("company_save_actor", superuser=True)
    audit_context.set_context(user, None)
    return user


def _values(**changes: Any) -> dict[str, Any]:
    """A complete, valid set of values for every field the page sends (the logo travels apart)."""
    values: dict[str, Any] = {
        "name": "Тест ХХК",
        "director_name": "Бат",
        "letterhead_lines": "",
        "letterhead_logo_place": "left",
        "letterhead_text_align": "left",
        "letterhead_logo_size": "medium",
        "letterhead_rule": True,
        "letterhead_every_page": False,
        "soon_days": "30",
        "selfform_base_url": "",
        "selfform_notice": "",
        "selfform_retention_days": "30",
        "selfform_default_hours": "72",
        "self_edit_approval_fields": [],
        "enforce_position_slots": True,
        "governed_sql_enabled": True,
        "report_corrections": True,
        "module_slots": True,
        "module_recruitment": True,
    }
    values.update({flag: True for flag in CompanySettings.ORDER_FLAGS.values()})
    values.update(changes)
    return values


def _entries(action: str) -> list[SystemLogEntry]:
    return list(SystemLogEntry.objects.filter(action=action).order_by("id"))


def _boom(*args: object, **kwargs: object) -> None:
    raise RuntimeError("log is down")


def _company_log(pk: int = 1) -> list[AdminAction]:
    return list(
        AdminAction.objects.filter(
            content_type__app_label="employees", content_type__model="companysettings", object_id=str(pk)
        ).order_by("pk")
    )


def test_save_changes_fields_and_returns_ok(actor: User) -> None:
    result = save_company(actor, _values(name="Инфо Систем ХХК", soon_days="45"), None, False)

    assert result == {"ok": True, "id": 1, "form_errors": [], "field_errors": {}}
    row = CompanySettings.objects.get(pk=1)
    assert row.name == "Инфо Систем ХХК"
    assert row.soon_days == 45


def test_first_save_creates_pk_1_once(actor: User) -> None:
    assert CompanySettings.objects.count() == 0

    first = save_company(actor, _values(), None, False)
    second = save_company(actor, _values(name="Дахин хадгалсан"), None, False)

    assert first["ok"] is True and second["ok"] is True
    assert list(CompanySettings.objects.values_list("pk", flat=True)) == [1]
    assert [entry.action_flag for entry in _company_log()] == [ADDITION, CHANGE]


@pytest.mark.parametrize("days", ["0", "366"])
def test_soon_days_out_of_range_refused(actor: User, days: str) -> None:
    save_company(actor, _values(), None, False)

    result = save_company(actor, _values(soon_days=days, name="Өөрчлөгдөх ёсгүй"), None, False)

    assert result["ok"] is False
    assert result["field_errors"] == {"soon_days": [SOON_DAYS_MESSAGE]}
    row = CompanySettings.objects.get(pk=1)
    assert row.soon_days == 30
    assert row.name == "Тест ХХК"


@pytest.mark.parametrize("days", ["1", "365"])
def test_soon_days_edges_saved(actor: User, days: str) -> None:
    result = save_company(actor, _values(soon_days=days), None, False)

    assert result["ok"] is True
    assert CompanySettings.objects.get(pk=1).soon_days == int(days)


def test_retention_and_hours_bounds(actor: User) -> None:
    save_company(actor, _values(), None, False)

    for retention in ("0", "3651"):
        result = save_company(actor, _values(selfform_retention_days=retention), None, False)
        assert result["ok"] is False
        assert result["field_errors"] == {"selfform_retention_days": [RETENTION_MESSAGE]}
    for hours in ("0", "8761"):
        result = save_company(actor, _values(selfform_default_hours=hours), None, False)
        assert result["ok"] is False
        assert result["field_errors"] == {"selfform_default_hours": [HOURS_MESSAGE]}

    row = CompanySettings.objects.get(pk=1)
    assert row.selfform_retention_days == 30
    assert row.selfform_default_hours == 72


def test_text_in_number_box_refused_with_django_message(actor: User) -> None:
    result = save_company(actor, _values(soon_days="много"), None, False)

    assert result["ok"] is False
    assert list(result["field_errors"]) == ["soon_days"]
    assert result["field_errors"]["soon_days"]  # Django's own "Enter a whole number." text


@pytest.mark.parametrize("url", ["ftp://x", "https://" + "a" * 193])
def test_base_url_refusals(actor: User, url: str) -> None:
    result = save_company(actor, _values(selfform_base_url=url), None, False)

    assert result["ok"] is False
    assert list(result["field_errors"]) == ["selfform_base_url"]
    assert CompanySettings.objects.count() == 0


def test_base_url_without_scheme_is_stored_with_http_like_django_admin(actor: User) -> None:
    result = save_company(actor, _values(selfform_base_url="hr.example.mn"), None, False)

    assert result == {"ok": True, "id": 1, "form_errors": [], "field_errors": {}}
    assert CompanySettings.objects.get(pk=1).selfform_base_url == "http://hr.example.mn"


def test_base_url_http_and_https_saved(actor: User) -> None:
    result = save_company(actor, _values(selfform_base_url="https://hr.example.mn"), None, False)

    assert result["ok"] is True
    assert CompanySettings.objects.get(pk=1).selfform_base_url == "https://hr.example.mn"


def test_letterhead_lines_limits(actor: User) -> None:
    eight = "\n\n".join(f"Мөр {n}" for n in range(8))  # blank lines between do not count
    assert save_company(actor, _values(letterhead_lines=eight), None, False)["ok"] is True

    nine = "\n".join(f"Мөр {n}" for n in range(9))
    result = save_company(actor, _values(letterhead_lines=nine), None, False)
    assert result["ok"] is False
    assert result["field_errors"] == {"letterhead_lines": [LINES_MESSAGE]}

    long_line = "я" * 121
    result = save_company(actor, _values(letterhead_lines=long_line), None, False)
    assert result["ok"] is False
    assert result["field_errors"] == {"letterhead_lines": [LINE_LENGTH_MESSAGE]}


def test_unknown_approval_name_refused_known_saved_sorted(actor: User) -> None:
    known = sorted(ELIGIBLE)[:2]

    refused = save_company(actor, _values(self_edit_approval_fields=["no_such_field"]), None, False)
    assert refused["ok"] is False
    assert "self_edit_approval_fields" in refused["field_errors"]

    saved = save_company(actor, _values(self_edit_approval_fields=list(reversed(known))), None, False)
    assert saved["ok"] is True
    assert CompanySettings.objects.get(pk=1).self_edit_approval_fields == sorted(known)


def _module_lines() -> list[SystemLogEntry]:
    return _entries("module_switched")


def test_module_switch_saved_and_audited_once(actor: User) -> None:
    # Only the module_switched line is checked here. The setting_changed line of the modules text is written too;
    # it is the strict audit (see test_audit_failure_rolls_back_everything), and the admin page writes it the same way.
    result = save_company(actor, _values(module_recruitment=False), None, False)

    assert result["ok"] is True
    assert modules.state()["recruitment"] is False
    [entry] = _module_lines()
    assert entry.message == "Ажилд авах: унтраасан"
    assert entry.target_type == "module"
    assert entry.target_label == "Ажилд авах"
    assert entry.actor == actor

    again = save_company(actor, _values(module_recruitment=False), None, False)

    assert again["ok"] is True
    assert len(_module_lines()) == 1


def test_unknown_module_key_ignored(actor: User) -> None:
    result = save_company(actor, _values(module_nonsense=False), None, False)

    assert result["ok"] is True
    assert modules.state() == {"slots": True, "recruitment": True}
    assert "nonsense" not in CompanySettings.objects.get(pk=1).modules


def test_module_missing_from_values_keeps_its_state(actor: User) -> None:
    save_company(actor, _values(module_slots=False), None, False)
    values = _values()
    del values["module_slots"]

    result = save_company(actor, values, None, False)

    assert result["ok"] is True
    assert modules.state()["slots"] is False


def test_refused_save_writes_nothing(actor: User) -> None:
    save_company(actor, _values(), None, False)
    row_before = CompanySettings.objects.get(pk=1)
    modules_before = row_before.modules
    system_before = SystemLogEntry.objects.count()
    log_before = AdminAction.objects.count()

    result = save_company(actor, _values(soon_days="0", module_recruitment=False, name="Нэр"), None, False)

    assert result["ok"] is False
    row = CompanySettings.objects.get(pk=1)
    assert row.soon_days == 30
    assert row.name == "Тест ХХК"
    assert row.modules == modules_before
    assert modules.state()["recruitment"] is True
    assert SystemLogEntry.objects.count() == system_before
    assert AdminAction.objects.count() == log_before


def _fail_on_modules_line(original: Any) -> Any:
    """A SystemLogEntry.create that fails only for the setting_changed line of the modules text, which set_state's
    row.save writes. The row's own line (soon_days) is written first and succeeds."""

    def create(*args: Any, **kwargs: Any) -> Any:
        if any(change.get("field") == "Модулиуд" for change in kwargs.get("changes") or []):
            raise RuntimeError("log is down")
        return original(*args, **kwargs)

    return create


def test_audit_failure_rolls_back_everything(actor: User, monkeypatch: pytest.MonkeyPatch) -> None:
    save_company(actor, _values(), None, False)
    modules_before = CompanySettings.objects.get(pk=1).modules
    module_lines_before = len(_module_lines())

    monkeypatch.setattr(SystemLogEntry.objects, "create", _fail_on_modules_line(SystemLogEntry.objects.create))
    with pytest.raises(RuntimeError):
        save_company(actor, _values(soon_days="45", module_recruitment=False), None, False)
    monkeypatch.undo()

    modules.clear_cache()
    row = CompanySettings.objects.get(pk=1)
    assert row.soon_days == 30
    assert row.modules == modules_before
    assert modules.state()["recruitment"] is True
    assert len(_module_lines()) == module_lines_before


def test_rolled_back_log_entry_leaves_module_cache_correct(actor: User, monkeypatch: pytest.MonkeyPatch) -> None:
    save_company(actor, _values(), None, False)

    monkeypatch.setattr(audit, "log_action", _boom)
    with pytest.raises(RuntimeError):
        save_company(actor, _values(module_recruitment=False), None, False)
    monkeypatch.undo()

    # No manual clear here: the save must not leave the uncommitted switch in the process cache.
    assert modules.state()["recruitment"] is True
    assert CompanySettings.objects.get(pk=1).modules == json.dumps({"recruitment": True, "slots": True}, sort_keys=True)


def test_non_superuser_with_change_right_can_create_row(actor: User) -> None:
    changer = _user("company_save_changer", perms=("change_companysettings",))
    assert CompanySettings.objects.count() == 0

    result = save_company(changer, _values(name="Анхны хадгалалт"), None, False)

    assert result == {"ok": True, "id": 1, "form_errors": [], "field_errors": {}}
    assert CompanySettings.objects.get(pk=1).name == "Анхны хадгалалт"
    assert [entry.action_flag for entry in _company_log()] == [ADDITION]


def test_view_only_user_save_403(actor: User) -> None:
    save_company(actor, _values(), None, False)
    viewer = _user("company_save_viewer", perms=("view_companysettings",))

    with pytest.raises(PermissionDenied):
        save_company(viewer, _values(name="Өөр нэр"), None, False)

    assert CompanySettings.objects.get(pk=1).name == "Тест ХХК"


def test_user_without_view_right_404(actor: User) -> None:
    save_company(actor, _values(), None, False)
    outsider = _user("company_save_outsider")

    with pytest.raises(Http404):
        save_company(outsider, _values(name="Өөр нэр"), None, False)

    assert CompanySettings.objects.get(pk=1).name == "Тест ХХК"


def test_setting_changed_line_for_field_change(actor: User) -> None:
    save_company(actor, _values(), None, False)
    before = len(_entries("setting_changed"))

    result = save_company(actor, _values(order_hired=False), None, False)

    assert result["ok"] is True
    [entry] = _entries("setting_changed")[before:]
    assert entry.changes == [ORDER_LINE]
    assert entry.category == "settings"
    assert json.loads(json.dumps(entry.changes, ensure_ascii=False)) == [ORDER_LINE]
