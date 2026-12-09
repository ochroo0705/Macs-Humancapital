"""The optional modules (accounts/modules.py): admin switches, permission switch-off, the old page address, data kept."""

import json

import pytest
from django.contrib.auth.models import Group
from django.test import Client
from employees.models import CompanySettings

from accounts import modules
from accounts.models import User
from accounts.roles import ADMIN, HR

pytestmark = pytest.mark.django_db


def _user(name: str, role: str, **extra: object) -> User:
    user = User.objects.create_user(name, password="x", is_active=True, **extra)
    user.groups.add(Group.objects.get_or_create(name=role)[0])
    return user


def _login(role: str, name: str) -> tuple[Client, User]:
    client = Client()
    user = _user(name, role)
    client.force_login(user)
    return client, user


def test_every_module_is_on_by_default() -> None:
    assert modules.state() == {"slots": True, "recruitment": True}
    assert modules.enabled("slots") and modules.enabled("anything-unknown")


def test_set_state_keeps_the_other_modules_and_ignores_unknown_keys() -> None:
    modules.set_state({"slots": False, "nonsense": False})
    assert modules.state() == {"slots": False, "recruitment": True}
    assert json.loads(CompanySettings.get().modules) == {"slots": False}
    modules.set_state({"recruitment": False})
    assert modules.state() == {"slots": False, "recruitment": False}


def test_a_bad_stored_text_reads_as_everything_on() -> None:
    CompanySettings.objects.update_or_create(pk=1, defaults={"modules": "not json"})
    modules.clear_cache()
    assert modules.state() == {"slots": True, "recruitment": True}


def test_off_modules_withdraw_their_rights_even_from_a_superuser() -> None:
    boss = _user("mod_super", ADMIN, is_superuser=True)
    assert boss.has_perm("employees.manage_position_slots") and boss.has_perm("recruitment.manage_recruitment")
    modules.set_state({"slots": False, "recruitment": False})
    for perm in (
        "employees.manage_position_slots",
        "employees.override_position_slots",
        "recruitment.manage_recruitment",
    ):
        assert not User.objects.get(pk=boss.pk).has_perm(perm), perm
    assert User.objects.get(pk=boss.pk).has_perm("macs.view_employees")  # an unrelated right is untouched
    assert not boss.has_module_perms("recruitment")


def test_engineers_report_follows_the_slots_module() -> None:
    client, _ = _login(HR, "mod_hr")
    assert client.get("/api/v1/reports/engineers").status_code == 200
    modules.set_state({"slots": False})
    assert client.get("/api/v1/reports/engineers").status_code == 403


def test_old_modules_address_is_gone() -> None:
    client, _ = _login(ADMIN, "mod_old")
    assert client.get("/modules/").status_code == 404


def _settings_form(row: CompanySettings, **extra: str) -> dict[str, object]:
    return {
        "name": row.name,
        "director_name": row.director_name,
        "selfform_base_url": row.selfform_base_url,
        "selfform_notice": row.selfform_notice,
        "selfform_retention_days": row.selfform_retention_days,
        "selfform_default_hours": row.selfform_default_hours,
        **extra,
    }
